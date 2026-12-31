// Em que pasta da Estante cada livro fica. Segue taskfy/core/shelf.py: mude nos dois.
import { fold } from './adicionar.js'
import * as dados from './dados.js'

export const CATEGORIES = { book: 'Livros', manga: 'Mangás', comic: 'Quadrinhos' }
export const MAX_COLLECTION = 80
const MANGA = /\b(mangas?|manhwas?|manhuas?|webtoons?)\b/
const COMIC = /\b(hqs?|quadrinhos?|gibis?|comics?|graphic novels?)\b/
const PAGES = ['cbz', 'cbr', 'online']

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
  return items.filter((item) => item.kind === 'book').map((item) => {
    const record = known.get(item.sha256)
    const collection = clean(record?.collection)
    return { ...item, collection, progress: record?.progress_percent ?? 0, category: Object.hasOwn(CATEGORIES, record?.category ?? '') ? record.category : guess(kindOf(item), item.title, collection) }
  })
}

/** Muda a pasta, a coleção ou as duas. Vale em todos os aparelhos. */
export async function place(item, { category, collection }) {
  if (category !== undefined && !Object.hasOwn(CATEGORIES, category)) throw new Error('Escolha Livros, Mangás ou Quadrinhos.')
  const uid = await dados.uidOf('reading', item.sha256)
  const empty = { sha256: item.sha256, title: item.title, author: '', favorite: 0, kind: kindOf(item), progress_percent: 0, page_index: 0, page_count: 0 }
  await dados.save(uid, 'reading', { ...empty, ...dados.find(uid), ...(category !== undefined && { category }), ...(collection !== undefined && { collection: clean(collection) }) })
}
