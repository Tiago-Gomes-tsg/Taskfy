import * as catalogo from '../catalogo.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as estante from '../estante.js'
import * as extensoes from '../extensoes.js'
import { completeUrl, secret, setSecret } from '../internet.js'
import { byName } from '../ordem.js'
import { ponte } from '../ponte.js'
import ready from '../sugestoes.json'
import { button, confirm, count, cover, empty, field, formatSize, h, icon, iconButton, input, row, sheet, toast } from '../tela.js'

export const [tab, still] = ['mais', true]
// As páginas abertas de cada repositório. O endereço da tela leva só o número delas.
const opened = []
export const title = (uid, index) => opened[index]?.title ?? dados.find(uid)?.name ?? 'Repositórios de leitura'
export const parent = (uid, index) => {
  if (!uid) return 'mais'
  const from = opened[index]?.from
  return from === undefined ? 'ler' : from === null ? `ler/${uid}` : `ler/${uid}/${from}`
}
export const actions = (uid) => {
  const repository = dados.find(uid)
  return repository ? iconButton('Opções do repositório', 'more', () => options(repository)) : iconButton('Adicionar repositório', 'plus', () => addRepository())
}

const openPage = (repository, page, from) => {
  opened.push({ ...page, from })
  location.hash = `#/ler/${repository.uid}/${opened.length - 1}`
}

export async function render(place, uid, index) {
  const repository = dados.find(uid)
  if (!repository) return renderHome(place)
  await renderFeed(place, repository, index === undefined ? null : Number(index))
}

async function renderHome(place) {
  const files = new Map((await conexao.library()).map((item) => [item.sha256, item]))
  const shelf = dados.list('online').filter((item) => item.progress_percent < 100)
    .map((item) => ({ key: `web-${item.uid}`, title: item.title, detail: item.page_count ? `Página ${item.page_index + 1} de ${item.page_count}` : 'Ainda não começou', at: item.updated_at }))
  const books = dados.list('reading').filter((item) => files.has(item.sha256) && item.progress_percent > 0 && item.progress_percent < 100)
    .map((item) => ({ key: item.sha256, title: files.get(item.sha256).title, detail: `${item.progress_percent}% lido`, at: item.updated_at }))
  const going = [...shelf, ...books].sort((a, b) => String(b.at).localeCompare(String(a.at))).slice(0, 12)
  if (going.length) {
    place.append(h('h2', { class: 'secao' }, 'Continuar lendo'), h('div', { class: 'lista' }, going.map((item) =>
      row({ name: 'book', title: item.title, detail: item.detail, onclick: () => { location.hash = `#/leitor/${item.key}` } }))))
  }
  const mine = estante.shelf([...files.values()]).length
  if (mine) place.append(h('div', { class: 'lista' }, row({ name: 'book', title: 'Estante', detail: count(mine, 'item', 'itens'), end: icon('right', 20), onclick: () => { location.hash = '#/estante' } })))
  const all = dados.list('repository').sort((a, b) => byName(a.name, b.name))
  const present = new Set(all.map((item) => item.url))
  if (all.length) {
    place.append(h('h2', { class: 'secao' }, 'Repositórios'), h('div', { class: 'lista' }, all.map((item) =>
      row({ name: 'folder', title: item.name, detail: extensoes.isOurs(item.url) ? 'Pelo computador, que precisa estar ligado' : new URL(item.url).host, onclick: () => { location.hash = `#/ler/${item.uid}` } }))))
  } else place.append(empty('book', 'Nenhum repositório', 'Um repositório é um site ou servidor com livros, mangás e quadrinhos para ler ou baixar.', button('Adicionar pelo endereço', () => addRepository(), { kind: 'primary', icon: 'plus' })))
  const missing = ready.catalogs.filter(([, url]) => !present.has(url))
  if (missing.length) {
    place.append(h('h2', { class: 'secao' }, 'Sugestões livres e gratuitas'), h('div', { class: 'lista' }, missing.map(([name, url, about]) =>
      row({ name: 'plus', title: name, detail: about, onclick: async () => { await keep(name, url, ''); location.hash = `#/ler/${await uidOf(url)}` } }))))
  }
}

const uidOf = (url) => dados.uidOf('repository', '', url)
const keep = async (name, url, username) => dados.save(await uidOf(url), 'repository', { name: name.slice(0, 80), url, username })

export function addRepository() {
  const address = input({ inputmode: 'url', autocapitalize: 'none', autocomplete: 'off', placeholder: 'https://', required: true })
  const name = input({ maxlength: 80 })
  const username = input({ autocapitalize: 'none', autocomplete: 'off' })
  const password = input({ type: 'password', autocomplete: 'off' })
  const save = async () => {
    if (extensoes.isLink(address.value)) return addExtensions(address.value, panel)
    const url = completeUrl(address.value)
    if (dados.list('repository').some((item) => item.url === url)) throw new Error('Este repositório já foi adicionado.')
    const user = username.value.trim()
    let feed
    try { feed = await catalogo.openFeed(url, user ? { url, username: user, password: password.value } : undefined) } catch (error) {
      if (error instanceof extensoes.RepositoryLink) return addExtensions(url, panel)
      throw error
    }
    if (user) await setSecret(`repository:${url}`, password.value)
    await keep(name.value.trim() || feed.title || new URL(url).host, url, user)
    panel.close()
    location.hash = `#/ler/${await uidOf(url)}`
  }
  const panel = sheet('Adicionar repositório', field('Endereço', address, 'O link OPDS de um site ou do seu servidor, ou o link de um repositório do Mihon, com o computador ligado.'),
    field('Nome (opcional)', name), field('Usuário (se o servidor pedir)', username), field('Senha', password, 'A senha fica no cofre deste celular.'),
    button('Adicionar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
}

const RISK = 'Uma extensão é um programa feito por outra pessoa e tem o mesmo acesso que os outros programas do computador. O Taskfy não confere o que ela faz nem se as obras têm licença. Use só repositórios em que você confia.'

/** As extensões rodam no computador, então é ele que guarda o link. */
async function addExtensions(link, panel) {
  if (!link.includes('://') && !link.trim().split('/')[0].includes('.')) throw new Error('Este link está incompleto. Cole o link inteiro, começando com https://.')
  const all = await extensoes.computers()
  const computer = all.length === 1 ? all[0] : await pick(all)
  if (!computer) return
  if (!computer.allowed) throw new Error(`Falta liberar em ${computer.name}: no Taskfy de lá, abra Aparelhos e ligue o controle pelos seus aparelhos. Uma extensão é um programa que roda nele.`)
  const program = computer.ready ? '' : ` O computador também vai baixar o Suwayomi, um programa gratuito e de código aberto que roda as extensões (${formatSize(computer.size)}, em ${computer.folder}).`
  if (!(await confirm('Adicionar repositório do Mihon?', `O link ${link.trim()} vai ficar em ${computer.name}. ${RISK}${program}`, computer.ready ? 'Adicionar' : 'Baixar e adicionar'))) return
  const status = h('p', { class: 'dica', role: 'status' }, 'O computador está lendo o repositório. Na primeira vez leva alguns segundos…')
  panel.dialog.querySelector('.painel-corpo').append(status)
  try {
    const added = await extensoes.work(computer.id, 'add', link, { download: !computer.ready, tell: (percent) => {
      status.textContent = percent === null ? 'O computador está lendo o repositório. Na primeira vez leva alguns segundos…' : `O computador está baixando o leitor de extensões: ${percent}%`
    } })
    const uid = await uidOf(added.url)
    if (!dados.find(uid)) await keep(added.title, added.url, '')
    toast(`Repositório adicionado: ${added.name}`)
    if (panel.dialog.open) { panel.close(); location.hash = `#/extensoes/${uid}` }
  } finally { status.remove() }
}

const pick = (all) => new Promise((resolve) => {
  const { dialog, close } = sheet('Em qual computador?', h('div', { class: 'lista' }, all.map((item) => row({ name: 'folder', title: item.name, onclick: () => { resolve(item); close() } }))))
  dialog.addEventListener('close', () => resolve(null))
})

function options(repository) {
  const remove = async () => {
    if (!(await confirm('Remover repositório?', 'Ele sai da lista em todos os aparelhos. Os livros já baixados continuam.', 'Remover'))) return
    await setSecret(`repository:${repository.url}`, null)
    await dados.erase(repository.uid)
    panel.close()
    location.hash = '#/ler'
  }
  const panel = sheet(repository.name, h('p', { class: 'text-break text-secondary' }, repository.url),
    h('div', { class: 'acoes' }, extensoes.isOurs(repository.url) && button('Extensões', () => { panel.close(); location.hash = `#/extensoes/${repository.uid}` }, { icon: 'settings' }),
      repository.username && button('Trocar a senha', () => { panel.close(); askPassword(repository) }),
      button('Remover', remove, { kind: 'danger', icon: 'delete' })))
}

function askPassword(repository) {
  const password = input({ type: 'password', autocomplete: 'off' })
  const panel = sheet('Senha do repositório', field(`Senha de ${repository.username}`, password, `Ela fica no cofre deste celular e só vai para ${repository.url}`),
    button('Guardar', async () => {
      await setSecret(`repository:${repository.url}`, password.value)
      panel.close()
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    }, { kind: 'primary', class: 'btn btn-primary w-100' }))
}

export function loginOf(repository) {
  if (!repository?.username) return undefined
  return { url: repository.url, username: repository.username, password: secret(`repository:${repository.url}`) ?? '' }
}

async function renderFeed(place, repository, index) {
  if (repository.username && secret(`repository:${repository.url}`) === undefined) {
    return void place.append(empty('shield', 'Falta a senha', 'Receba as contas do computador em Mais, na sua conta, ou digite a senha deste repositório aqui.', button('Digitar a senha', () => askPassword(repository), { kind: 'primary' })))
  }
  const login = loginOf(repository)
  const page = opened[index] ?? { url: repository.url }
  const list = h('div', { class: 'lista' })
  const more = h('div', {})
  const wait = h('p', { class: 'dica', role: 'status' }, 'Abrindo…')
  place.append(wait, list, more)
  // A tela aparece logo, e o site responde depois.
  const load = async () => {
    try {
      page.feed ??= page.search ? await catalogo.search(page.search, page.text, login, repository.url) : await catalogo.openFeed(page.url, login, repository.url)
      wait.remove()
      const { feed } = page
      if (feed.search) list.before(searchBox(feed))
      const choose = repository.url === page.url && extensoes.isOurs(page.url) && button('Escolher extensões', () => { location.hash = `#/extensoes/${repository.uid}` }, { icon: 'settings', class: 'btn btn-secondary w-100 mt-3' })
      if (!feed.entries.length) list.replaceWith(choose ? empty('book', 'Nenhuma fonte ainda', 'Instale uma extensão para ler por ela.', choose) : empty('search', 'Nada por aqui', 'Este repositório não devolveu nenhum título.'))
      else if (choose) more.after(choose)
      show(feed)
    } catch (error) {
      wait.replaceWith(empty('notification', 'Não consegui abrir', error.message, button('Tentar de novo', () => window.dispatchEvent(new HashChangeEvent('hashchange')))))
    }
  }
  const searchBox = (feed) => {
    const box = input({ type: 'search', placeholder: 'Procurar neste repositório', 'aria-label': 'Procurar neste repositório', enterkeyhint: 'search', value: page.text ?? '' })
    return h('form', { class: 'mb-3', onsubmit: (event) => {
      event.preventDefault()
      if (box.value.trim()) openPage(repository, { search: feed.search, text: box.value, title: box.value.trim() }, index)
    } }, box)
  }
  const show = (feed) => {
    list.append(...feed.entries.map((item) => row({
      picture: cover(item.cover, login, 'book', repository.url), title: item.title, detail: item.author || (!item.downloads.length && !item.pages ? item.summary : ''),
      onclick: () => (item.feed && !item.downloads.length && !item.pages ? openPage(repository, { url: item.feed, title: item.title }, index) : details(repository, item, index)) })))
    more.replaceChildren(feed.next ? button('Mostrar mais', async () => {
      const following = await catalogo.openFeed(feed.next, login, repository.url)
      feed.entries.push(...following.entries)
      feed.next = following.next === feed.next ? '' : following.next
      list.replaceChildren()
      show(feed)
    }, { class: 'btn btn-secondary w-100' }) : '')
  }
  load()
}

/** Guarda um título lido direto do site, para continuar depois, e devolve o endereço dele no leitor. */
export async function keepOnline(from, item) {
  const uid = await dados.uidOf('online', from, item.id)
  if (!dados.find(uid)) {
    const name = item.series ? `${item.series}: ${item.title}` : item.title
    await dados.save(uid, 'online', { title: name.slice(0, 200), author: item.author, favorite: 0, progress_percent: 0, pages: item.pages, repository: from, entry_id: item.id, page_index: 0, page_count: item.count, ...(item.series && { category: 'manga', collection: item.series.slice(0, 80) }) })
  }
  return `web-${uid}`
}

const NAMES = { epub: 'EPUB', pdf: 'PDF', cbz: 'quadrinho' }

async function details(repository, item, index) {
  const login = loginOf(repository)
  const mark = (kind) => `${repository.url}|${item.id}|${kind}`
  const files = new Set((await conexao.library()).map((file) => file.sha256))
  const status = h('p', { class: 'dica', role: 'status' })
  const read = (key) => { panel.close(); location.hash = `#/leitor/${key}` }
  const readOnline = async () => {
    read(await keepOnline(repository.url, item))
  }
  const download = async ({ kind, url }) => {
    status.textContent = 'Baixando…'
    const id = dados.hex(8)
    const listening = await ponte.onProgress((step) => { if (step.id === id) status.textContent = step.percent < 0 ? 'Baixando…' : `Baixando, ${step.percent}%` })
    try {
      const name = `${item.title.replace(/[\\/:*?"<>|]+/g, ' ').trim().slice(0, 120) || 'livro'}.${kind}`
      const sha256 = await ponte.webDownload({ url, login, home: repository.url, id, name, kind: 'book', title: item.title })
      await dados.set('saved', { ...dados.get('saved', {}), [mark(kind)]: sha256 })
      conexao.filesChanged()
      if (panel.dialog.open) read(sha256)
      else toast(`${item.title} foi baixado.`)
    } finally {
      status.textContent = ''
      listening?.remove()
    }
  }
  const saved = (kind) => { const sha256 = dados.get('saved', {})[mark(kind)]; return files.has(sha256) ? sha256 : null }
  const panel = sheet(item.title, item.author && h('p', { class: 'mb-1' }, item.author), item.summary && h('p', { class: 'text-secondary' }, item.summary), status,
    h('div', { class: 'acoes mt-0' },
      item.pages && button('Ler agora', readOnline, { kind: 'primary', icon: 'play' }),
      item.downloads.map((file) => (saved(file.kind)
        ? button(`Abrir ${NAMES[file.kind]}`, () => read(saved(file.kind)), { kind: 'primary', icon: 'book' })
        : button(`Baixar ${NAMES[file.kind]}`, () => download(file), { icon: 'download' }))),
      item.feed && button('Ver o que há dentro', () => { panel.close(); openPage(repository, { url: item.feed, title: item.title }, index) })),
    !item.pages && !item.downloads.length && !item.feed && h('p', {}, 'O Taskfy não abre o formato deste título.'))
}
