// A Estante, com as mesmas pastas, coleções e ordem da página do PC (taskfy/ui/pages/bookshelf_page.py).
import { fold } from '../adicionar.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as estante from '../estante.js'
import { newest } from '../ordem.js'
import { button, empty, field, formatSize, h, icon, input, longList, row, select, sheet, toast } from '../tela.js'
import { details } from './arquivos.js'

export const tab = 'arquivos'
/** O endereço diz a pasta: estante/comic/Nome da coleção. */
export const title = (category, ...collection) => collection.join('/') || estante.CATEGORIES[category] || 'Estante'
export const parent = (category, ...collection) => (collection.length ? `estante/${category}` : category ? 'estante' : 'arquivos')
let search = ''

const go = (...parts) => () => { location.hash = `#/${['estante', ...parts.map(encodeURIComponent)].join('/')}` }
const amount = (books) => {
  const read = books.filter((book) => book.progress === 100).length
  return `${books.length} ${books.length === 1 ? 'item' : 'itens'}${read ? ` · ${read} ${read === 1 ? 'lido' : 'lidos'}` : ''}`
}
const folder = (name, books, open) => row({ name: 'folder', title: name, detail: books.length ? amount(books) : 'Vazia', end: icon('right', 20), onclick: open })

/** As três pastas, também mostradas no alto de Arquivos. */
export const folders = (books) => h('div', { class: 'lista mb-3' }, Object.entries(estante.CATEGORIES).map(([key, name]) => folder(name, books.filter((book) => book.category === key), go(key))))

/** `name`: em uma coleção, sem o ano e o grupo do fim, como no PC. `where`: a pasta, quando a lista mistura várias. */
function bookRow(book, items, { name = book.title, where } = {}) {
  const place = book.uid ? 'Leitura online' : `${conexao.places(book).join(' e ')} · ${formatSize(book.size)}`
  const detail = [where && estante.placeOf(book), book.progress ? `${book.progress}% lido` : '', !where && place].filter(Boolean).join(' · ')
  return row({ name: 'book', title: name, detail, onclick: () => (book.uid ? online(book) : details(book, items)) })
}

function online(book) {
  const panel = sheet(book.title, h('p', { class: 'text-secondary' }, 'Leitura online, direto do repositório.'),
    h('div', { class: 'acoes' }, button('Ler', () => { panel.close(); location.hash = `#/leitor/web-${book.uid}` }, { kind: 'primary', icon: 'play' }),
      button('Mudar de pasta', () => { panel.close(); move(book) }, { icon: 'folder' })))
}

export async function render(place, category, ...rest) {
  const items = await conexao.library()
  const books = estante.shelf(items)
  if (!Object.hasOwn(estante.CATEGORIES, category ?? '')) return void home(place, books, items)
  const collection = rest.join('/')
  const inside = estante.collections(books.filter((book) => book.category === category))
  const names = collection ? [] : [...inside.keys()].filter(Boolean)
  if (names.length) place.append(h('div', { class: 'lista mb-3' }, names.map((name) => folder(name, inside.get(name), go(category, name)))))
  const loose = inside.get(collection) ?? []
  if (loose.length) place.append(longList(loose, (book) => bookRow(book, items, { name: collection && estante.shortTitle(book.title) || book.title })))
  if (!names.length && !loose.length) place.append(empty('book', 'Nada aqui ainda', 'Toque em qualquer livro e use Mudar de pasta para trazer ele para cá.'))
}

function home(place, books, items) {
  const list = h('div', {})
  const draw = () => {
    const words = fold(search).split(/\s+/).filter(Boolean)
    if (words.length) {
      const found = estante.inShelfOrder(books.filter((book) => words.every((word) => fold(`${book.title} ${book.collection}`).includes(word))))
      return void list.replaceChildren(found.length ? longList(found, (book) => bookRow(book, items, { where: true })) : empty('search', 'Nenhum livro encontrado', 'Tente outras palavras.'))
    }
    const reading = books.filter((book) => book.progress > 0 && book.progress < 100).sort((a, b) => newest(a.at, b.at)).slice(0, 3)
    list.replaceChildren(folders(books), ...(reading.length ? [h('h2', { class: 'secao' }, 'Continuar lendo'), h('div', { class: 'lista mb-3' }, reading.map((book) => bookRow(book, items, { where: true })))] : []),
      h('div', { class: 'lista' }, row({ name: 'globe', title: 'Repositórios', detail: dados.list('repository').length ? 'Procurar e ler mais títulos' : 'Sites e servidores de livros, mangás e quadrinhos', end: icon('right', 20), onclick: () => { location.hash = '#/ler' } })))
  }
  if (books.length) place.append(h('div', { class: 'mb-3' }, input({ type: 'search', placeholder: 'Procurar título ou coleção', 'aria-label': 'Procurar na Estante', value: search, oninput: (event) => { search = event.target.value; draw() } })))
  place.append(list)
  draw()
}

/** Escolhe a pasta de um livro, e a coleção dentro dela. */
export function move(book) {
  const [now] = book.uid ? [book] : estante.placed([book])
  const category = select(Object.entries(estante.CATEGORIES), now.category)
  const collection = input({ value: now.collection, maxlength: estante.MAX_COLLECTION, placeholder: 'Nenhuma' })
  const save = async () => {
    await estante.place(book, { category: category.value, collection: collection.value })
    panel.close()
    toast(`Agora em ${estante.CATEGORIES[category.value]}.`)
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  }
  const panel = sheet('Mudar de pasta', h('p', {}, book.title), field('Pasta', category), field('Coleção', collection, 'Uma pasta dentro dela, como o nome de uma série.'),
    button('Salvar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
}
