// Em que pasta da Estante cada livro fica. Segue taskfy/core/shelf.py: mude nos dois.
import { fold } from './adicionar.js'
import * as dados from './dados.js'

export const CATEGORIES = { book: 'Livros', manga: 'Mangás', comic: 'Quadrinhos' }
export const MAX_COLLECTION = 80
const MANGA = /\b(mangas?|manhwas?|manhuas?|webtoons?)\b/
const COMIC = /\b(hqs?|quadrinhos?|gibis?|comics?|graphic novels?)\b/
const PAGES = ['cbz', 'cbr', 'cb7', 'online']

/** A pasta de um livro em que ninguém escolheu uma. */
export function guess(kind, ...names) {
  const text = fold(names.join(' '))
  if (kind === 'epub') return 'book'
  if (MANGA.test(text)) return 'manga'
  return PAGES.includes(kind) || COMIC.test(text) ? 'comic' : 'book'
}

const kindOf = (item) => item.name.split('.').pop().toLowerCase()
const clean = (name) => String(name ?? '').trim().split(/\s+/).join(' ').slice(0, MAX_COLLECTION)

/** Os livros da lista de arquivos, cada um com a pasta e a coleção dele. */
export function placed(items) {
  const known = new Map(dados.list('reading').map((record) => [record.sha256, record]))
  return items.filter((item) => item.kind === 'book').map((item) => ({ ...item, ...where(known.get(item.sha256), kindOf(item), item.title) }))
}

function where(record, kind, title) {
  const collection = clean(record?.collection)
  const category = Object.hasOwn(CATEGORIES, record?.category ?? '') ? record.category : guess(kind, title, collection)
  return { collection, category, progress: record?.progress_percent ?? 0, at: record?.updated_at ?? '' }
}

/** Tudo o que a Estante do PC mostra: os livros dos arquivos e os títulos lidos direto dos repositórios. */
export const shelf = (items) => [...placed(items), ...dados.list('online').map((record) => ({ uid: record.uid, title: record.title, ...where(record, 'online', record.title) }))]

/** O número 2 antes do 10. É a conta de natural_order, do PC. */
const parts = (name) => fold(name).split(/(\d+)/).filter(Boolean).map((part) => (/^\d/.test(part) ? [0, Number(part), ''] : [1, 0, part]))
function compare(a, b) {
  for (let at = 0; at < Math.min(a.length, b.length); at += 1) {
    for (let side = 0; side < 3; side += 1) if (a[at][side] !== b[at][side]) return a[at][side] < b[at][side] ? -1 : 1
  }
  return a.length - b.length
}
const sorted = (list, name) => list.map((item) => [parts(name(item)), item]).sort(([a], [b]) => compare(a, b)).map(([, item]) => item)
export const inOrder = (books) => sorted(books, (book) => book.title)

/** Os livros de cada coleção, tudo em ordem. Os que não têm uma ficam no nome vazio. */
export function collections(books) {
  const found = Map.groupBy(inOrder(books), (book) => book.collection)
  return new Map([...sorted([...found].filter(([name]) => name), ([name]) => name), ...(found.has('') ? [['', found.get('')]] : [])])
}

/** Uma lista só, na ordem em que as pastas e as coleções mostrariam. */
export const inShelfOrder = (books) => Object.keys(CATEGORIES).flatMap((key) => [...collections(books.filter((book) => book.category === key)).values()].flat())
export const placeOf = (book) => [CATEGORIES[book.category], book.collection].filter(Boolean).join(' › ')

/** Em uma série, o que muda é o número. O ano e o grupo, no fim, só atrapalham. */
export const shortTitle = (title) => title.replace(/(\s*\([^()]*\))+$/, '')

/** Muda a pasta, a coleção ou as duas. Vale em todos os aparelhos. */
export async function place(item, { category, collection }) {
  if (category !== undefined && !Object.hasOwn(CATEGORIES, category)) throw new Error('Escolha Livros, Mangás ou Quadrinhos.')
  const changes = { ...(category !== undefined && { category }), ...(collection !== undefined && { collection: clean(collection) }) }
  if (item.uid) return void (await dados.save(item.uid, 'online', { ...dados.find(item.uid), ...changes }))
  const uid = await dados.uidOf('reading', item.sha256)
  const empty = { sha256: item.sha256, title: item.title, author: '', favorite: 0, kind: kindOf(item), progress_percent: 0, page_index: 0, page_count: 0 }
  await dados.save(uid, 'reading', { ...empty, ...dados.find(uid), ...changes })
}
