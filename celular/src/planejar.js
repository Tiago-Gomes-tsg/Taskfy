// Como vai o mês, e o lançamento escrito em uma linha. As mesmas regras estão em money_service.py e quick_entry.py.
import { fold } from './adicionar.js'
import * as dados from './dados.js'
import { parseCents } from './extrato.js'
import { APART, bills, entries, goals, moneyText, monthTotals, nextDue, saveEntry, today } from './financas.js'

const MONTHS = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro']
const CLOSE = 80 // A partir desta parte de um limite, o mês avisa.
const sum = (values) => values.reduce((total, value) => total + value, 0)
const thisMonth = () => today().slice(0, 7)
const monthBefore = (month) => new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5)) - 2)).toISOString().slice(0, 7)

/** O que as contas pedem até o fim deste mês, com as atrasadas, e quantas não têm valor. */
export function toPay() {
  const month = thisMonth()
  let [cents, unknown] = [0, 0]
  for (const bill of bills()) {
    let { due, times } = bill
    while (due && due.slice(0, 7) <= month && bill.category !== APART) {
      cents += bill.cents
      if (!bill.cents) unknown += 1
      due = times === 1 ? '' : nextDue(due, bill.repeats, bill.month_day)
      times = Math.max(0, times - 1)
    }
  }
  return { cents, unknown }
}

/** Quanto ainda dá para gastar neste mês. Nada, sem um limite do mês e sem dinheiro que entrou. */
export function plan() {
  const month = thisMonth()
  const now = monthTotals(month)
  const { cents: due, unknown } = toPay()
  const limit = dados.list('money_goal').find((goal) => goal.kind === 'limit' && !goal.category)?.cents ?? 0
  if (!limit && !now.entered) return null
  const put = sum(dados.list('money_saving').filter((item) => item.day.startsWith(month) && !item.counted && dados.has(item.goal_id)).map((item) => item.cents))
  const saved = limit ? 0 : Math.max(0, put)
  const [year, number, day] = today().split('-').map(Number)
  return { left: (limit || now.entered) - now.spent - due - saved, days: new Date(Date.UTC(year, number, 0)).getUTCDate() - day + 1, limited: Boolean(limit), toPay: due, saved, unknown }
}

/** Um título, o valor, e como se chegou a ele. */
export function planText(found) {
  if (!found) return ['', '', 'Lance o que entrou neste mês, ou crie em Metas um limite para tudo o que você gasta, para ver quanto ainda dá para gastar por dia.']
  const { left, days, limited, toPay: due, saved, unknown } = found
  const title = left >= 0 ? 'Ainda dá para gastar neste mês' : limited ? 'Passou do limite do mês' : 'Falta para fechar o mês'
  const taken = [due && `${moneyText(due)} de contas a pagar`, saved && `${moneyText(saved)} guardados em metas`].filter(Boolean)
  const facts = [
    left > 0 && (days > 1 ? `São ${moneyText(Math.floor(left / days))} por dia, nos ${days} dias que restam.` : 'Hoje é o último dia.'),
    taken.length && `Já descontei ${taken.join(' e ')}.`,
    unknown && (unknown === 1 ? 'Falta contar 1 conta sem valor.' : `Falta contar ${unknown} contas sem valor.`),
  ]
  return [title, moneyText(Math.abs(left)), facts.filter(Boolean).join(' ')]
}

function spentUntil(month, last) {
  const spent = new Map()
  for (const item of entries(month)) {
    if (item.cents < 0 && item.category !== APART && item.day.slice(8) <= last) spent.set(item.category, (spent.get(item.category) ?? 0) - item.cents)
  }
  return spent
}

/** Contra o mês anterior. Enquanto o mês não acaba, os dois vão até o dia de hoje. */
export function compared(month) {
  const current = month === thisMonth()
  const earlier = monthBefore(month)
  const last = current ? today().slice(8) : '31'
  const [now, before] = [spentUntil(month, last), spentUntil(earlier, last)]
  if (month > thisMonth() || !before.size) return ''
  const change = sum([...now.values()]) - sum([...before.values()])
  const name = MONTHS[Number(earlier.slice(5)) - 1]
  const start = current ? `Até o dia ${Number(last)}, você gastou` : 'Você gastou'
  if (!change) return `${start} o mesmo que em ${name}.`
  const [sign, word] = change > 0 ? [1, 'a mais'] : [-1, 'a menos']
  const [[most, cents]] = [...new Set([...now.keys(), ...before.keys()])].map((key) => [key, ((now.get(key) ?? 0) - (before.get(key) ?? 0)) * sign])
    .sort((a, b) => b[1] - a[1] || (fold(a[0]) < fold(b[0]) ? -1 : 1))
  return `${start} ${moneyText(Math.abs(change))} ${word} que em ${name}. A maior diferença foi em ${most}, com ${moneyText(cents)} ${word}.`
}

/** O que foi gasto em cada um dos últimos meses, a partir do primeiro que tem algo. */
export function history(month, most = 6) {
  const found = []
  for (let step = 0; step < most; step += 1) {
    found.push([month, monthTotals(month).spent])
    month = monthBefore(month)
  }
  while (found.length && !found.at(-1)[1]) found.pop()
  return found.reverse()
}

const share = (goal) => Math.round((goal.now * 100) / goal.cents)
export const limitWarnings = () => goals().filter((goal) => goal.kind === 'limit' && share(goal) >= CLOSE)
  .map((goal) => `${goal.name}: ${goal.now > goal.cents ? `passou ${moneyText(goal.now - goal.cents)}` : `já foram ${share(goal)}%`}.`)

// Uma linha, como: almoço 25,90 ontem

const HOW = 'Escreva o que foi e quanto. Ex.: almoço 25,90 ontem'
const NUMBER = /^[+-]?(r\$)?[0-9][0-9.,]*$/
const DAY = /^([0-9]{1,2})\/([0-9]{1,2})(?:\/([0-9]{4}|[0-9]{2}))?$/
const SPENT = new Set(['gastei', 'paguei', 'comprei'])
const GOT = new Set(['recebi', 'ganhei', 'entrou'])
const REAIS = new Set(['reais', 'real', 'conto', 'contos'])
const SMALL = new Set('a o as os um uma de do da dos das no na nos nas em com por pro pra para'.split(' '))
const AGO = { hoje: 0, ontem: 1, anteontem: 2 }
const daysBefore = (day, days) => new Date(Date.parse(`${day}T00:00Z`) - days * 86400000).toISOString().slice(0, 10)

function writtenDay([, number, month, year], now) {
  const make = (value) => {
    const text = `${String(value).padStart(4, '0')}-${month.padStart(2, '0')}-${number.padStart(2, '0')}`
    const date = new Date(`${text}T00:00Z`)
    if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== text) throw new Error('Esta data não existe. Escreva como 24/12.')
    return text
  }
  if (year) return make(Number(year) + (year.length === 2 ? 2000 : 0))
  const day = make(now.slice(0, 4))
  return day <= now ? day : make(Number(now.slice(0, 4)) - 1)
}

function takeDay(words, now) {
  for (const [index, { plain }] of words.entries()) {
    let last = index + 1
    let day
    const match = DAY.exec(plain)
    if (Object.hasOwn(AGO, plain)) day = daysBefore(now, AGO[plain])
    else if (match) day = writtenDay(match, now)
    else if (plain === 'dia' && /^(0?[1-9]|[12][0-9]|3[01])$/.test(words[last]?.plain ?? '')) {
      day = now
      while (Number(day.slice(8)) !== Number(words[last].plain)) day = daysBefore(day, 1)
      last += 1
    } else continue
    const first = index && ['em', 'no', 'de', 'do'].includes(words[index - 1].plain) ? index - 1 : index
    return [day, [...words.slice(0, first), ...words.slice(last)]]
  }
  return [now, words]
}

/** O número escrito como dinheiro. Sem um assim, o último: 2 pizzas 60 custa 60. */
function takeAmount(words) {
  let best = null
  for (const [index, { plain }] of words.entries()) {
    if (!NUMBER.test(plain)) continue
    const first = index && words[index - 1].plain === 'r$' ? index - 1 : index
    const last = REAIS.has(words[index + 1]?.plain) ? index + 2 : index + 1
    const sure = plain.includes('r$') || first < index || last > index + 1 ? 2 : Number(/[.,][0-9]{2}$/.test(plain))
    if (!best || sure >= best.sure) best = { sure, first, last, plain }
  }
  if (!best) throw new Error(HOW)
  const cents = Math.abs(parseCents(best.plain.replace(/^[+-]+/, '')))
  if (!cents) throw new Error('O valor não pode ser zero.')
  return [best.plain[0] === '+' ? cents : -cents, [...words.slice(0, best.first), ...words.slice(best.last)]]
}

/** Um gasto tem centavos negativos. */
export function parseEntry(text, now = today()) {
  let day
  let cents
  let words = text.split(/\s+/).filter(Boolean).map((word) => ({ word, plain: fold(word).replace(/[.,;:!]+$/, '') }))
  ;[day, words] = takeDay(words, now)
  ;[cents, words] = takeAmount(words)
  const entered = cents > 0 || GOT.has(words[0]?.plain) || words.some(({ plain }) => plain === 'salario')
  while (words.length && [SPENT, GOT, SMALL].some((set) => set.has(words[0].plain))) words.shift()
  while (words.length && SMALL.has(words.at(-1).plain)) words.pop()
  const [first, ...rest] = words.map(({ word }) => word).join(' ').replace(/^[ .,;:!]+|[ .,;:!]+$/g, '')
  if (!first) throw new Error(HOW)
  return { title: first.toUpperCase() + rest.join(''), cents: entered ? Math.abs(cents) : -Math.abs(cents), day }
}

export const saveTyped = async (text) => dados.find(await saveEntry(parseEntry(text)))
