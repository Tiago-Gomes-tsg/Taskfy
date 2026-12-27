// Lê o extrato que o banco deixa baixar, em OFX ou CSV. As regras são as de taskfy/core/statement.py.
import { fold } from './adicionar.js'

const LARGEST_FILE = 5_000_000
const MOST_LINES = 20_000
export const MOST_CENTS = 100_000_000_000
export const LONGEST_TITLE = 120
const HOW_TO_WRITE = 'Escreva o valor em números, como 25,90.'
const DATES = ['data', 'date', 'dt']
const AMOUNTS = ['valor', 'amount', 'value', 'quantia']
const [INS, OUTS] = [['credito', 'entrada'], ['debito', 'saida']]
const TITLES = ['descricao', 'description', 'title', 'titulo', 'estabelecimento', 'lancamento', 'historico', 'memo', 'detalhe']
const NAMED = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' }

/** Com exact, o último separador sempre começa os centavos. */
export function parseCents(value, exact = false) {
  const text = String(value).trim()
  const digits = text.replace(/[^\d.,]/g, '')
  if (!/\d/.test(digits) || /\d\s*[a-ce-z]\s*\d/i.test(text)) throw new Error(HOW_TO_WRITE)
  const negative = /[-−(]/.test(text) || /\d\s*d$/i.test(text)
  let place = Math.max(digits.lastIndexOf(','), digits.lastIndexOf('.'))
  if (place >= 0 && !exact && new Set(digits.replace(/\d/g, '')).size === 1
    && (digits.split(digits[place]).length > 2 || digits.length - place - 1 === 3)) place = -1 // 1.234 passa de mil.
  const whole = (place >= 0 ? digits.slice(0, place) : digits).replace(/\D/g, '')
  const part = (place >= 0 ? digits.slice(place + 1).replace(/\D/g, '') : '').padEnd(3, '0')
  const cents = Number(whole || 0) * 100 + Number(part.slice(0, 2)) + (part[2] >= '5' ? 1 : 0)
  if (cents > MOST_CENTS) throw new Error('Este valor é grande demais.')
  return negative && cents ? -cents : cents
}

/** Como um valor aparece enquanto é digitado. É o typed_amount de taskfy/core/statement.py. Devolve o texto e o lugar do cursor. */
export function typedAmount(text, cursor, before = '') {
  if (text.length - before.length > 1 || !text.startsWith(REAIS)) {
    try {
      const cents = Math.abs(parseCents(text))
      const shown = REAIS + dotted(String(Math.floor(cents / 100))) + (cents % 100 ? `,${String(cents % 100).padStart(2, '0')}` : '')
      return [shown, shown.length]
    } catch { /* Ainda não é um valor. */ }
  } else if (cursor && text[cursor - 1] === '.' && text.slice(0, cursor - 1) + text.slice(cursor) === before) {
    text = `${text.slice(0, cursor - 1)},${text.slice(cursor)}`
  }
  let kept = ''
  let left = 0 // Quanto fica antes do cursor.
  for (const [place, char] of [...text].entries()) {
    if (!/[0-9]/.test(char) && !(char === ',' && !kept.includes(','))) continue
    if (char === '0' && !kept && /^\.*[0-9]/.test(text.slice(place + 1))) continue
    if (char === ',' && !kept) {
      kept = '0'
      if (place < cursor) left += 1
    }
    kept += char
    if (place < cursor) left += 1
  }
  if (!kept) return ['', 0]
  const [whole, part] = kept.split(',')
  const shown = REAIS + dotted(String(Number(whole.slice(0, 9)))) + (part === undefined ? '' : `,${part.slice(0, 2)}`)
  let place = REAIS.length
  for (; left && place < shown.length; place += 1) if (shown[place] !== '.') left -= 1
  return [shown, place]
}
const REAIS = 'R$ '
const dotted = (digits) => digits.replace(/\B(?=(\d{3})+$)/g, '.')

export function parseDay(value) {
  const text = value.trim()
  let found = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)/.exec(text)
  let parts = found?.slice(1).map(Number)
  if (!parts && (found = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)/.exec(text))) {
    const [day, month, year] = found.slice(1).map(Number)
    parts = [year < 100 ? year + 2000 : year, month, day]
  }
  parts ??= /^(\d{4})(\d{2})(\d{2})/.exec(text)?.slice(1).map(Number)
  if (!parts || parts[0] < 1990 || parts[0] > 2100) return ''
  const date = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]))
  return date.getUTCMonth() === parts[1] - 1 && date.getUTCDate() === parts[2] ? date.toISOString().slice(0, 10) : ''
}

const unescape = (text) => text.replace(/&(?:#(\d{1,6})|#x([0-9a-f]{1,5})|(\w+));/gi, (all, number, hex, name) =>
  (name ? NAMED[name.toLowerCase()] ?? all : String.fromCodePoint(Math.min(0x10ffff, number ? Number(number) : parseInt(hex, 16)))))
const cleanTitle = (text) => [...unescape(text).trim().split(/\s+/).join(' ')].slice(0, LONGEST_TITLE).join('').trim()

function decode(bytes) {
  if (bytes.length > LARGEST_FILE) throw new Error('Este arquivo é grande demais para um extrato.')
  try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes) } catch { return new TextDecoder('windows-1252').decode(bytes) }
}

export async function readStatement(bytes) {
  const text = decode(bytes)
  let read
  if (/<STMTTRN>/i.test(text)) {
    read = ofx(text)
    read.inverted = read.card && read.found.reduce((sum, [, , cents]) => sum + (cents > 0 ? 1 : -1), 0) > 0
  } else if (/<OFX>/i.test(text)) throw new Error('Este extrato não tem nenhum lançamento.')
  else {
    read = table(text)
    read.inverted = read.card
  }
  if (!read.found.length) throw new Error('Não reconheci este arquivo. Baixe o extrato do banco em OFX ou em CSV.')
  if (read.found.length > MOST_LINES) throw new Error('Este extrato tem lançamentos demais. Baixe um período menor.')
  const seen = new Map()
  const lines = await Promise.all(read.found.map(async ([day, title, cents]) => {
    const key = `${read.account}|${day}|${cents}|${fold(title)}`
    seen.set(key, (seen.get(key) ?? 0) + 1) // Duas compras iguais no mesmo dia são duas linhas.
    return { mark: await digest(`${key}|${seen.get(key)}`), day, title, cents }
  }))
  return { lines, card: read.card, inverted: read.inverted }
}

async function digest(text) {
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-1', new TextEncoder().encode(text)))
  return [...bytes.slice(0, 16)].map((byte) => byte.toString(16).padStart(2, '0')).join('')
}

function ofx(text) {
  const tag = (name, part) => new RegExp(`<${name}>([^<\\r\\n]*)`, 'i').exec(part)?.[1].trim() ?? ''
  const found = []
  for (const piece of text.split(/<STMTTRN>/i).slice(1)) {
    const [part] = piece.split(/<\/STMTTRN>|<\/BANKTRANLIST>/i)
    const [day, amount] = [parseDay(tag('DTPOSTED', part)), tag('TRNAMT', part)]
    if (!day || !amount) continue
    const cents = parseCents(amount, true)
    if (cents) found.push([day, cleanTitle(tag('MEMO', part)) || cleanTitle(tag('NAME', part)) || 'Sem descrição', cents])
  }
  return { found, account: tag('ACCTID', text), card: /<CREDITCARDMSGSRSV1>/i.test(text) }
}

function cellsOf(line, mark) {
  const cells = ['']
  let quoted = false
  for (let index = 0; index < line.length; index += 1) {
    const char = line[index]
    if (quoted) {
      if (char !== '"') cells[cells.length - 1] += char
      else if (line[index + 1] === '"') cells[cells.length - 1] += line[index += 1]
      else quoted = false
    } else if (char === mark) cells.push('')
    else if (char === '"' && !cells.at(-1)) quoted = true
    else cells[cells.length - 1] += char
  }
  return cells.map((cell) => cell.trim())
}

/** A primeira coluna que é, ou começa com, uma das palavras. */
function column(names, words) {
  for (const word of words) {
    const place = names.findIndex((name) => name === word || name.startsWith(`${word} `) || name.startsWith(`${word}(`))
    if (place >= 0) return place
  }
  return -1
}

function table(text) {
  const first = text.slice(0, 20_000)
  const [mark] = [';', ',', '\t'].map((char) => [char, first.split(char).length]).reduce((best, item) => (item[1] > best[1] ? item : best))
  const rows = text.split(/\r\n|\r|\n/).map((line) => cellsOf(line, mark))
  for (const [index, row] of rows.slice(0, 40).entries()) {
    const names = row.map(fold)
    const day = column(names, DATES)
    const [amount, enters, leaves] = [AMOUNTS, INS, OUTS].map((words) => column(names, words))
    const titles = TITLES.map((word) => column(names, [word])).filter((place) => place >= 0 && place !== day)
    if (day < 0 || !titles.length || (amount < 0 && enters < 0 && leaves < 0)) continue
    const found = []
    for (const cells of rows.slice(index + 1)) {
      const cell = (place) => cells[place] ?? ''
      const when = parseDay(cell(day))
      const title = cleanTitle(titles.map(cell).find(Boolean) ?? '') || 'Sem descrição'
      if (!when || fold(title).startsWith('saldo')) continue
      let cents = 0
      try {
        if (amount >= 0) cents = parseCents(cell(amount))
        else if (cell(enters)) cents = Math.abs(parseCents(cell(enters)))
        if (amount < 0 && !cents && cell(leaves)) cents = -Math.abs(parseCents(cell(leaves)))
      } catch { continue }
      if (cents) found.push([when, title, cents])
    }
    // O cartão do Nubank vem com estes nomes, e com as compras em valor positivo.
    return { found, account: '', card: names.includes('title') && names.includes('amount') }
  }
  return { found: [], account: '', card: false }
}
