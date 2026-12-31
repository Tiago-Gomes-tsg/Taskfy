import { pageUrl } from '../catalogo.js'
import { openBook, openOnline } from '../livro.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as extensoes from '../extensoes.js'
import { ponte } from '../ponte.js'
import { button, h, iconButton, toast, warn } from '../tela.js'
import { keepOnline, loginOf } from './ler.js'

export const [full, still] = [true, true]
// Um título lido direto do site é um registro, para continuar da mesma página no computador.
const online = (key) => (key.startsWith('web-') ? dados.find(key.slice(4)) : null)
// Volta para a tela de onde o livro foi aberto.
let origin = 'arquivos'
window.addEventListener('hashchange', ({ oldURL }) => {
  const from = oldURL?.split('#/')[1] ?? ''
  if (/^(ler|arquivos|estante)(\/|$)/.test(from)) origin = from
})
export const parent = () => origin
export const tab = 'arquivos'
const BIG = 60_000_000
const MOST = 400_000_000 // Um livro que não é PDF vai inteiro para a memória.
let current = null
const fileOf = (sha256) => {
  if (current?.sha256 === sha256) return current
  for (const files of Object.values(dados.get('files', {}))) {
    const found = files.find((file) => file.sha256 === sha256)
    if (found) return found
  }
  return null
}
export const title = (sha256) => (online(sha256) ?? fileOf(sha256))?.title ?? 'Leitura'
const zoom = (by) => {
  const size = Math.min(1.8, Math.max(0.8, dados.get('letters', 1) + by))
  dados.set('letters', size)
  document.querySelector('.texto')?.style.setProperty('--letra', size)
}
export const actions = (sha256) => !online(sha256) && !/\.(pdf|cbz|cbr)$/i.test(fileOf(sha256)?.name) && [iconButton('Letra menor', 'zoom_out', () => zoom(-0.1)), iconButton('Letra maior', 'zoom_in', () => zoom(0.1))].map((control, index) => {
  control.replaceChildren(h('span', { class: index ? 'fs-4' : 'fs-6', 'aria-hidden': 'true' }, 'A'))
  return control
})

export async function render(place, sha256) {
  const web = online(sha256)
  const item = web ?? (await conexao.library()).find((file) => file.sha256 === sha256)
  if (!item) throw new Error('Este arquivo não está mais em nenhum aparelho.')
  current = web ? null : item
  const book = await (web ? fromSite(web) : fromFile(item))
  const uid = web ? web.uid : await dados.uidOf('reading', sha256)
  const saved = dados.find(uid)
  const app = document.getElementById('app')
  const here = dados.get('places', {})[sha256]
  let index = saved?.page_count === book.count && book.pages ? saved.page_index : (here?.index ?? Math.floor(((saved?.progress_percent ?? 0) * book.count) / 100))
  index = Math.min(book.count - 1, Math.max(0, index))
  let closed = false
  let saving
  let written = ''

  const content = h('article', { class: book.pages ? 'pagina' : 'texto', style: `--letra:${dados.get('letters', 1)}` })
  const where = h('span', { 'aria-live': 'polite' })
  // Tocar na página aproxima. Sem aproximar, passar o dedo para o lado vira a página.
  if (book.pages) {
    let start = null
    content.addEventListener('click', () => content.classList.toggle('perto'))
    content.addEventListener('touchstart', ({ touches }) => { start = touches.length === 1 ? [touches[0].clientX, touches[0].clientY] : null }, { passive: true })
    content.addEventListener('touchend', ({ changedTouches: [touch] }) => {
      if (!start || content.classList.contains('perto')) return
      const [x, y] = [touch.clientX - start[0], touch.clientY - start[1]]
      if (Math.abs(x) > 60 && Math.abs(x) > Math.abs(y) * 2) go(index + (x < 0 ? 1 : -1)).catch((error) => warn(error.message))
    }, { passive: true })
  }
  const back = button('Anterior', () => go(index - 1))
  const next = button('Próxima', () => go(index + 1), { kind: 'primary' })
  const chapter = web && extensoes.isOurs(web.pages) && button('Próximo capítulo', async () => {
    const following = await extensoes.following(web.pages)
    if (!following) return void toast('Este é o último capítulo.')
    location.hash = `#/leitor/${await keepOnline(web.repository, following)}`
  }, { kind: 'primary' })
  place.append(h('div', { class: 'leitor' }, content, h('div', { class: 'passar' }, back, where, next, chapter)))

  // Quanto da parte aberta já passou. Uma página pronta ou que cabe inteira na tela conta como lida.
  const scrolled = () => {
    const hidden = app.scrollHeight - app.clientHeight
    return book.pages || hidden <= 0 ? 1 : Math.min(1, app.scrollTop / hidden)
  }

  async function keep() {
    const at = scrolled()
    const last = !book.pages && index === book.count - 1 && at > 0.98
    const progress = last ? 100 : Math.min(100, Math.round(((index + at) * 100) / book.count))
    const mark = `${index}-${progress}-${at.toFixed(3)}`
    if (mark === written) return
    written = mark
    await dados.set('places', { ...dados.get('places', {}), [sha256]: { index, at } })
    const before = dados.find(uid)
    if (web && !before) return
    const page = book.pages ? { page_index: index, page_count: book.count } : { page_index: 0, page_count: 0 }
    if (before?.progress_percent === progress && before.page_index === page.page_index) return
    if (web) return void (await dados.save(uid, 'online', { ...page, progress_percent: progress }))
    await dados.save(uid, 'reading', { sha256, title: item.title, author: '', favorite: 0, kind: item.name.split('.').pop().toLowerCase(), ...before, ...page, progress_percent: progress })
  }

  async function go(target, at = 0) {
    if (target < 0 || target >= book.count) return
    index = target
    const wanted = index
    back.disabled = index === 0
    next.disabled = index === book.count - 1
    if (chapter) [next.hidden, chapter.hidden] = [next.disabled, !next.disabled]
    where.textContent = `${index + 1} de ${book.count}`
    const shown = await book.show(index, Math.min(720, app.clientWidth - 32))
    if (closed || wanted !== index) return
    content.classList.remove('perto')
    content.replaceChildren(shown)
    requestAnimationFrame(() => {
      app.scrollTop = at * (app.scrollHeight - app.clientHeight)
      keep()
    })
  }
  const later = () => { clearTimeout(saving); saving = setTimeout(keep, 800) }
  const keys = (event) => {
    if (event.key === 'ArrowRight') go(index + 1).catch(() => {})
    if (event.key === 'ArrowLeft') go(index - 1).catch(() => {})
  }
  app.addEventListener('scroll', later, { passive: true })
  document.addEventListener('keydown', keys)
  await go(index, here?.index === index ? here.at : 0)
  return () => {
    closed = true
    clearTimeout(saving)
    app.removeEventListener('scroll', later)
    document.removeEventListener('keydown', keys)
    book.close()
  }
}

async function fromFile(item) {
  const url = await conexao.urlOf(item)
  if (/\.cbz$/i.test(item.name)) {
    const book = await openBook(item.name, url, item.size).catch(() => null)
    if (book) return book // Senão, tenta com o arquivo inteiro, como um que tem o nome trocado.
  }
  if (item.size > BIG && /\.pdf$/i.test(item.name)) return openBook(item.name, url)
  if (item.size > MOST) throw new Error('Este arquivo é grande demais para abrir no celular. Abra no computador.')
  const response = await fetch(url)
  if (!response.ok) throw new Error('Não consegui abrir o arquivo. Veja se ele ainda está no computador e se o disco dele está ligado.')
  return openBook(item.name, await response.arrayBuffer())
}

const fromSite = async ({ pages, page_count: count, repository }) => {
  if (extensoes.isOurs(pages)) return openOnline(await extensoes.count(pages), (index) => extensoes.pictureUrl(pageUrl(pages, index)))
  const from = dados.list('repository').find((item) => item.url === repository)
  const login = loginOf(from)
  return openOnline(count, (index) => ponte.webUrl({ url: pageUrl(pages, index), login, home: from?.url }))
}
