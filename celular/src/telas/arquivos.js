import { fold } from '../adicionar.js'
import * as conexao from '../conexao.js'
import * as estante from '../estante.js'
import * as guardar from '../guardar.js'
import { byNumber } from '../ordem.js'
import { ponte } from '../ponte.js'
import { store } from '../receber.js'
import { button, chips, confirm, empty, field, formatSize, h, icon, iconButton, input, longList, row, select, sheet, toast, warn } from '../tela.js'
import { play } from './musica.js'

/** Dentro da Estante, o endereço diz a pasta: arquivos/comic/Nome da coleção. */
const inShelf = (category) => Object.hasOwn(estante.CATEGORIES, category ?? '')
export const title = (category, ...collection) => (inShelf(category) ? collection.join('/') || estante.CATEGORIES[category] : 'Arquivos')
export const parent = (category, ...collection) => inShelf(category) && (collection.length ? `arquivos/${category}` : 'arquivos')
export const actions = (category) => !inShelf(category) && [
  conexao.peers().length > 0 && iconButton('Atualizar', 'restore', () => conexao.sync()),
  conexao.peers().length > 0 && iconButton('Guardar no celular', 'download', keep),
  iconButton('Adicionar arquivos deste celular', 'plus', add),
]
const KINDS = { book: ['Livros', 'book'], music: ['Músicas', 'music'], video: ['Vídeos', 'play'], image: ['Imagens', 'image'], document: ['Documentos', 'copy'], other: ['Outros', 'folder'] }
let kind = 'all'
let device = ''
let order = 'name'
let search = ''
const ORDERS = { name: 'Nome', large: 'Maior primeiro', small: 'Menor primeiro' }
/** Abre a lista já em um tipo, como os livros a partir de Leitura. */
export function show(wanted) {
  kind = wanted
  location.hash = '#/arquivos'
}

/** Escolhe o que fica sempre copiado aqui, para abrir com os outros aparelhos desligados. */
function keep() {
  const now = guardar.settings()
  const boxes = Object.entries(KINDS).map(([key, [name]]) => {
    const box = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked: now.kinds.includes(key), 'aria-label': name })
    return [key, box, h('label', { class: 'linha' }, h('span', { class: 'linha-texto' }, name), h('span', { class: 'form-switch p-0' }, box))]
  })
  const limit = select(guardar.LIMITS.map((value) => [value, `${value} GB`]), now.limit)
  const save = async () => {
    const kinds = boxes.filter(([, box]) => box.checked).map(([key]) => key)
    await guardar.configure({ kinds, limit: Number(limit.value) })
    panel.close()
    if (!kinds.length) return toast('Nada novo será copiado. O que já está aqui continua.')
    toast('Copiando enquanto o Taskfy estiver aberto na mesma rede.')
    guardar.run()
  }
  const panel = sheet('Guardar no celular',
    h('p', {}, 'O Taskfy copia sozinho o que você marcar, e tudo abre mesmo com o computador desligado.'),
    h('div', { class: 'lista' }, boxes.map(([, , label]) => label)),
    field('Usar no máximo', limit, 'Conta tudo que o Taskfy já tem neste celular. Os arquivos menores vêm primeiro.'),
    button('Salvar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
}

/** Copia para o Taskfy arquivos escolhidos na memória do celular. Os originais ficam onde estão. */
function add() {
  const chosen = h('input', { type: 'file', multiple: true })
  chosen.addEventListener('change', async () => {
    const files = [...chosen.files]
    if (!files.length) return
    const status = h('p', { role: 'status' })
    const panel = sheet('Adicionar arquivos', status)
    let done = 0
    try {
      for (const file of files) {
        const tell = (percent) => { status.textContent = `${file.name}, ${percent}%` }
        tell(0)
        await store(file, file.name, tell)
        done += 1
      }
      toast(done === 1 ? 'Arquivo adicionado.' : `${done} arquivos adicionados.`)
    } catch (error) { warn(error.message) }
    panel.close()
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  })
  chosen.click()
}

/** Os livros de uma pasta: primeiro as coleções dela, depois os livros soltos. */
function shelf(place, items, category, collection) {
  const books = estante.placed(items).filter((item) => item.category === category)
  const groups = Map.groupBy(books, (item) => item.collection)
  const open = (name) => () => { location.hash = `#/arquivos/${category}/${encodeURIComponent(name)}` }
  const names = collection ? [] : [...groups.keys()].filter(Boolean).sort(byNumber)
  const inside = (groups.get(collection) ?? []).sort((a, b) => byNumber(a.title, b.title))
  if (names.length) place.append(h('div', { class: 'lista mb-3' }, names.map((name) => row({ name: 'folder', title: name, detail: amount(groups.get(name).length), end: icon('right', 20), onclick: open(name) }))))
  if (inside.length) place.append(longList(inside, (item) => bookRow(item, items)))
  if (!names.length && !inside.length) place.append(empty('book', 'Nada aqui ainda', 'Toque em qualquer livro e use Mudar de pasta para trazer ele para cá.'))
}

const amount = (count) => `${count} ${count === 1 ? 'item' : 'itens'}`
const bookRow = (item, items) => row({ name: 'book', title: item.title, detail: `${item.progress ? `${item.progress}% lido · ` : ''}${conexao.places(item).join(' e ')} · ${formatSize(item.size)}`, onclick: () => details(item, items) })

/** Escolhe a pasta de um livro, e a coleção dentro dela. */
function move(item) {
  const [now] = estante.placed([item])
  const category = select(Object.entries(estante.CATEGORIES), now.category)
  const collection = input({ value: now.collection, maxlength: estante.MAX_COLLECTION, placeholder: 'Nenhuma' })
  const save = async () => {
    await estante.place(item, { category: category.value, collection: collection.value })
    panel.close()
    toast(`Agora em ${estante.CATEGORIES[category.value]}.`)
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  }
  const panel = sheet('Mudar de pasta', h('p', {}, item.title), field('Pasta', category), field('Coleção', collection, 'Uma pasta dentro dela, como o nome de uma série.'),
    button('Salvar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
}

export async function render(place, category, ...collection) {
  const items = await conexao.library()
  if (inShelf(category)) return void shelf(place, items, category, collection.join('/'))
  if (!items.length) {
    const linked = conexao.peers().length > 0
    return void place.append(empty('folder', 'Nenhum arquivo ainda',
      linked ? 'No computador, abra Arquivos e escolha as pastas que quer ver aqui.' : 'Adicione arquivos deste celular, ou conecte o computador para ver os dele também.',
      h('div', { class: 'acoes' }, !linked && button('Conectar o computador', () => { location.hash = '#/aparelhos' }, { icon: 'devices' }), button('Adicionar', add, { kind: 'primary', icon: 'plus' }))))
  }
  const list = h('div', {})
  const draw = () => {
    const words = fold(search).split(/\s+/).filter(Boolean)
    const found = items.filter((item) => (kind === 'all' || item.kind === kind) && (!device || item.copies.some((copy) => copy.device === device)) && words.every((word) => fold(item.title).includes(word)))
    if (order !== 'name') found.sort((a, b) => (order === 'large' ? b.size - a.size : a.size - b.size))
    // Sem busca, os livros aparecem em pastas.
    if (kind === 'book' && !words.length && !device && found.length) {
      const books = estante.placed(found)
      return void list.replaceChildren(h('div', { class: 'lista' }, Object.entries(estante.CATEGORIES).map(([key, name]) =>
        row({ name: 'folder', title: name, detail: amount(books.filter((item) => item.category === key).length), end: icon('right', 20), onclick: () => { location.hash = `#/arquivos/${key}` } }))))
    }
    list.replaceChildren(found.length
      ? longList(found, (item) => row({
        name: KINDS[item.kind]?.[1] ?? 'folder', title: item.title, detail: `${conexao.places(item).join(' e ')} · ${formatSize(item.size)}`, onclick: () => details(item, items) }))
      : empty('search', 'Nada encontrado', 'Tente outras palavras ou outro tipo de arquivo.'))
  }
  const present = new Set(items.map((item) => item.kind))
  if (kind !== 'all' && !present.has(kind)) kind = 'all'
  const choices = [['all', 'Todos'], ...Object.entries(KINDS).filter(([key]) => present.has(key)).map(([key, [name]]) => [key, name])]
  const pick = (key) => {
    kind = key
    const next = chips('Tipo de arquivo', choices, kind, pick)
    bar.replaceWith(next)
    bar = next
    draw()
  }
  let bar = chips('Tipo de arquivo', choices, kind, pick)
  const where = [['', 'Todos os aparelhos'], ['here', 'Neste celular'], ...conexao.peers().map((peer) => [peer.id, peer.name])]
  if (!where.some(([key]) => key === device)) device = ''
  const places = select(where, device)
  const orders = select(Object.entries(ORDERS), order)
  places.setAttribute('aria-label', 'Aparelho')
  orders.setAttribute('aria-label', 'Ordem')
  places.addEventListener('change', () => { device = places.value; draw() })
  orders.addEventListener('change', () => { order = orders.value; draw() })
  place.append(h('div', { class: 'mb-2' }, input({ type: 'search', placeholder: 'Procurar arquivo', 'aria-label': 'Procurar arquivo', value: search, oninput: (event) => { search = event.target.value; draw() } })), bar,
    h('div', { class: 'd-flex gap-2 mb-3' }, places, orders), list)
  draw()
}

const READABLE = /\.(epub|pdf|cbz|cbr|txt|md)$/i
const VIEWABLE = /\.(mp4|webm|m4v|jpe?g|png|webp|gif|bmp)$/i

export function details(item, items, changed = () => {}) {
  const here = conexao.isHere(item)
  const available = conexao.reachable(item)
  const opens = item.kind === 'music' || READABLE.test(item.name) || VIEWABLE.test(item.name)
  const open = async () => {
    if (item.kind === 'music') await play(items.filter((other) => other.kind === 'music'), item)
    else if (READABLE.test(item.name)) location.hash = `#/leitor/${item.sha256}`
    else await view(item)
    panel.close()
  }
  /** Faz uma cópia entre aparelhos contando quanto já foi. Fechar o painel não a interrompe. */
  const copy = async (doing, run, done) => {
    status.textContent = `${doing}…`
    const listening = await ponte.onProgress((step) => { if (step.id === item.sha256 && step.percent >= 0) status.textContent = `${doing}, ${step.percent}%` })
    try {
      await run()
      panel.close()
      toast(done)
    } catch (error) {
      throw new Error(`${error.message.replace(/\.$/, '')}. O que já passou é aproveitado na próxima tentativa.`, { cause: error })
    } finally {
      status.textContent = ''
      listening?.remove()
    }
  }
  const download = () => copy('Baixando', () => conexao.download(item), 'Arquivo baixado para este celular.')
  const send = (peer) => copy(`Enviando para ${peer.name}`, () => conexao.send(item, peer.id), `Enviado. Está em Arquivos, na pasta Baixados de ${peer.name}.`)
  const remove = async () => {
    if (!elsewhere && !(await confirm('Excluir a única cópia?', 'Nenhum outro aparelho seu tem este arquivo no Taskfy. O que estiver na galeria do celular continua lá.', 'Excluir'))) return
    await guardar.forget(item.sha256)
    await conexao.removeDownload(item)
    changed()
    panel.close()
    toast('Removido deste celular.')
  }
  const elsewhere = item.copies.some((copy) => copy.device !== 'here')
  const computers = conexao.peers().filter((peer) => peer.port && !item.copies.some((copy) => copy.device === peer.id))
  const status = h('p', { class: 'dica', role: 'status' })
  const panel = sheet(item.title,
    h('p', { class: 'mb-1' }, `Está em: ${conexao.places(item).join(' e ')}.`), h('p', { class: 'text-secondary' }, formatSize(item.size)),
    !available && h('p', {}, 'O aparelho que tem este arquivo está desligado ou fora de alcance. Para não depender dele, use Guardar no celular, no alto da tela Arquivos.'),
    !opens && h('p', {}, here ? 'O Taskfy não abre este tipo de arquivo. Use outro aplicativo.' : 'O Taskfy não abre este tipo de arquivo. Baixe para abrir em outro aplicativo.'),
    status,
    h('div', { class: 'acoes mt-0' },
      opens && button(here ? 'Abrir' : 'Usar sem baixar', open, { kind: 'primary', icon: 'play', disabled: !available }),
      item.kind === 'book' && button('Mudar de pasta', () => { panel.close(); move(item) }, { icon: 'folder' }),
      !here && button('Baixar para o celular', download, { icon: 'download', disabled: !available }),
      here && computers.map((peer) => button(`Enviar para ${peer.name}`, () => send(peer), { icon: 'upload' })),
      here && button('Abrir em outro aplicativo', () => ponte.deliver(item.sha256, 'view'), { icon: 'right' }),
      here && button('Compartilhar', () => ponte.deliver(item.sha256, 'share'), { icon: 'devices' }),
      here && button(elsewhere ? 'Remover do celular' : 'Excluir', remove, { kind: 'danger', icon: 'delete' })))
}

async function view(item) {
  const url = await conexao.urlOf(item)
  const media = item.kind === 'video' ? h('video', { src: url, controls: true, autoplay: true, playsinline: true }) : h('img', { src: url, class: 'imagem', alt: item.title })
  media.addEventListener('error', () => toast('Este celular não consegue mostrar este formato.'))
  const { dialog } = sheet(item.title, media)
  dialog.addEventListener('close', () => media.pause?.())
}
