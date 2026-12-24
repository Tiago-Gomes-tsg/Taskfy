// O texto dos cadernos: cortar em trechos e buscar. Segue notebook_text.py e notebook_service.py.
import { fold } from './adicionar.js'
import * as dados from './dados.js'

const PASSAGE = 900
const SHOWN = 6
const COMMON = new Set(('a ao aos as ate com como da das de dela dele do dos e ela ele eles em entre era essa esse esta este eu foi ha isso isto ja la mais mas me ' +
  'mesmo meu minha muito na nas nem no nos nao o os ou para pela pelo por porque qual quais quando que quem sao se sem ser seu sua so sobre tambem tem um uma voce ' +
  'the of and to in is are what how why which who when does do explique explica fale diga defina significa quer dizer').split(' '))

/** Corta uma página em trechos de uns 900 caracteres, no fim de uma frase. */
export function split(text, place = '') {
  text = text.replaceAll('\0', '').replaceAll('\r\n', '\n').replace(/([\p{L}\p{N}_])[-\u00ad]\n(?=[a-zà-ÿ])/gu, '$1')
  const pieces = []
  for (const part of text.split(/\n\s*\n/)) {
    for (let sentence of part.trim().split(/\s+/).join(' ').split(/(?<=[.!?…:;])\s+/)) {
      while (sentence.length > PASSAGE) {
        const space = sentence.lastIndexOf(' ', PASSAGE - 1)
        const cut = space > 0 ? space : PASSAGE
        pieces.push(sentence.slice(0, cut))
        sentence = sentence.slice(cut).trimStart()
      }
      pieces.push(sentence)
    }
  }
  const found = []
  let current = ''
  for (const piece of pieces.filter(Boolean)) {
    if (current && current.length + piece.length >= PASSAGE) {
      found.push([current, place])
      current = piece
    } else current = `${current} ${piece}`.trim()
  }
  if (current) found.push([current, place])
  return found
}

const words = (text) => fold(text).match(/[\p{L}\p{N}]+/gu) ?? []

/** Palavras que importam. As longas perdem o final, para plurais e verbos também servirem. */
export function searchTerms(question) {
  const useful = [...new Set(words(question))].filter((word) => !COMMON.has(word) && (word.length > 1 || /\d/.test(word)))
  return useful.slice(0, 40).map((word) => (word.length > 4 ? { text: word.slice(0, Math.max(4, word.length - 2)), prefix: true } : { text: word }))
}

/** Os trechos que mais combinam com a pergunta, pela mesma conta (BM25) da busca do PC. */
export function search(passages, question, limit = SHOWN) {
  const terms = searchTerms(question)
  if (!terms.length || !passages.length) return []
  const rows = passages.map((item) => {
    const tokens = words(item.text)
    const counts = terms.map((term) => tokens.filter((token) => (term.prefix ? token.startsWith(term.text) : token === term.text)).length)
    return { item, counts, size: tokens.length }
  })
  const average = rows.reduce((sum, row) => sum + row.size, 0) / rows.length || 1
  const weights = terms.map((_, index) => {
    const having = rows.filter((row) => row.counts[index]).length
    return Math.max(1e-6, Math.log((rows.length - having + 0.5) / (having + 0.5)))
  })
  for (const row of rows) {
    row.score = row.counts.reduce((sum, times, index) => sum + (weights[index] * times * 2.2) / (times + 1.2 * (0.25 + (0.75 * row.size) / average)), 0)
  }
  return rows.filter((row) => row.score > 0).sort((a, b) => b.score - a.score).slice(0, limit).map((row) => row.item)
}

export const sources = (uid) => dados.list('source').filter((item) => item.notebook_id === uid).sort((a, b) => a.created_at.localeCompare(b.created_at))
export const entries = (uid) => dados.list('entry').filter((item) => item.notebook_id === uid).sort((a, b) => b.created_at.localeCompare(a.created_at))

const touch = (uid) => [uid, 'notebook', {}]

export async function addSource(notebook, title, kind, passages, minimum = 40) {
  if (passages.reduce((sum, [text]) => sum + text.length, 0) < minimum) {
    throw new Error(`“${title}” não tem texto para ler. Páginas escaneadas são só imagens.`)
  }
  await dados.saveAll([touch(notebook), [null, 'source', { notebook_id: notebook, title, kind, passages }]])
}

export async function ask(notebook, question) {
  question = question.trim().split(/\s+/).join(' ')
  const passages = []
  for (const source of sources(notebook)) {
    for (const [text, place] of await dados.textOf(source.uid)) passages.push({ text, place, title: source.title })
  }
  const citations = search(passages, question)
  const body = citations.length ? '' : 'Nenhum trecho das fontes tem estas palavras.'
  await dados.saveAll([touch(notebook), [null, 'entry', { notebook_id: notebook, kind: 'search', title: question, body, citations }]])
}

export function saveNote(notebook, uid, title, body) {
  const data = { title: title.trim() || body.trim().split('\n')[0].slice(0, 60), body: body.trim() }
  return dados.saveAll([touch(notebook), [uid ?? null, 'entry', uid ? data : { ...data, notebook_id: notebook, kind: 'note', citations: [] }]])
}

/** O trecho com o de antes e o de depois. Continua abrindo quando a fonte saiu do caderno. */
export async function around(notebook, citation) {
  for (const source of sources(notebook).filter((item) => item.title === citation.title)) {
    const passages = await dados.textOf(source.uid)
    const index = passages.findIndex(([text, place]) => text === citation.text && place === citation.place)
    if (index >= 0) return passages.slice(Math.max(0, index - 1), index + 2).map(([text]) => text)
  }
  return [citation.text]
}

export const remove = (uid) => dados.erase(...entries(uid).map((item) => item.uid), ...sources(uid).map((item) => item.uid), uid)
