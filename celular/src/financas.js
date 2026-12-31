// As regras do dinheiro, iguais às de taskfy/core/services/money_service.py. Nenhum banco é consultado.
import ready from '../../taskfy/resources/financas.json' with { type: 'json' }
import { fold } from './adicionar.js'
import * as dados from './dados.js'
import { LONGEST_TITLE, MOST_CENTS } from './extrato.js'
import { checkPlace, nextMoment, one, pastDay, saveMove } from './patrimonio.js'
import { dayKey } from './tempo.js'

const [ENTRY, BILL, GOAL, SAVING, MOVE] = ['money_entry', 'money_bill', 'money_goal', 'money_saving', 'money_move']
export const CATEGORIES = ready.categories
export const APART = 'Entre minhas contas' // Só muda de lugar: não é gasto nem entrada.
export const REPEATS = [['', 'Não repete'], ['week', 'Toda semana'], ['month', 'Todo mês'], ['year', 'Todo ano']]
export const GOALS = [['save', 'Juntar dinheiro'], ['limit', 'Gastar no máximo, por mês']]
const NEAR = 3
const MOST_TIMES = 480

const numberOf = (day) => Date.parse(`${day}T00:00Z`) / 86400000
const distance = (one, other) => Math.abs(numberOf(one) - numberOf(other))
export const today = () => dayKey(new Date())

function cleanTitle(value) {
  const text = value.trim().split(/\s+/).join(' ')
  if (!text || [...text].length > LONGEST_TITLE) throw new Error(`Escreva uma descrição de até ${LONGEST_TITLE} letras.`)
  return text
}

export function nameOf(value, most = 60, empty = false) {
  const text = value.trim().split(/\s+/).join(' ')
  if (!(text || empty) || [...text].length > most) throw new Error(`Escreva um nome de até ${most} letras.`)
  return text
}

export function noteOf(value) {
  const text = value.trim().split(/\s+/).join(' ')
  if ([...text].length > LONGEST_TITLE) throw new Error(`Escreva uma descrição de até ${LONGEST_TITLE} letras.`)
  return text
}

export function amountOf(cents, empty = false) {
  if (!cents && !empty) throw new Error('O valor não pode ser zero.')
  if (Math.abs(cents) > MOST_CENTS) throw new Error('Este valor é grande demais.')
  return Math.trunc(cents)
}

export function dayOf(text) {
  if (!text) return today()
  const date = /^\d{4}-\d\d-\d\d$/.test(text) ? new Date(`${text}T00:00Z`) : null
  if (!date || Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== text) throw new Error('Esta data não existe. Escreva como 2026-12-24.')
  if (date.getUTCFullYear() < 1990 || date.getUTCFullYear() > 2100) throw new Error('Confira o ano da data.')
  return text
}

function categoryOf(name) {
  const found = CATEGORIES.find((item) => fold(item) === fold(name.trim()))
  if (!found) throw new Error(`Categorias: ${CATEGORIES.join(', ')}.`)
  return found
}

// Lançamentos

const byAge = (a, b) => a.day.localeCompare(b.day) || a.created_at.localeCompare(b.created_at) || a.uid.localeCompare(b.uid)
const everyEntry = () => dados.list(ENTRY).sort(byAge)
const visible = () => everyEntry().filter((item) => !item.hidden_at)

/** De um mês, como 2026-12, ou todos. Do mais novo para o mais antigo. */
export function entries(month = '', search = '') {
  const words = fold(search).split(/\s+/).filter(Boolean)
  return visible().filter((item) => item.day.startsWith(month) && words.every((word) => fold(`${item.title} ${item.category}`).includes(word))).reverse()
}

export function guess(title, before = chosen()) {
  const known = before.get(fold(title))
  if (known) return known
  const text = ` ${fold(title).replace(/[^a-z0-9]/g, ' ').split(/\s+/).filter(Boolean).join(' ')} `
  return ready.words.find(([, words]) => words.some((word) => text.includes(` ${word}`)))?.[0] ?? 'Outros'
}
const chosen = () => new Map(everyEntry().map((item) => [fold(item.title), item.category]))

/** Um gasto tem centavos negativos. Sem categoria, ela é adivinhada pelo nome. */
export async function saveEntry({ title, cents, day = '', category = '' }, uid = null) {
  const values = { title: cleanTitle(title), cents: amountOf(cents), day: dayOf(day) }
  values.category = category ? categoryOf(category) : guess(values.title)
  if (uid) return dados.save(uid, ENTRY, values)
  const mark = dados.hex(16)
  return dados.save(await dados.uidOf(ENTRY, '', mark), ENTRY, { ...NEW_ENTRY, mark, ...values })
}
const NEW_ENTRY = { bank: '', bill: '', hidden_at: null }

/** O que veio do extrato só se esconde, para não voltar na próxima importação. */
export const removeEntry = (uid) => (dados.find(uid)?.bank ? dados.save(uid, ENTRY, { hidden_at: dados.utcNow() }) : dados.erase(uid))

export async function importLines(lines, invert = false) {
  const mine = everyEntry()
  const known = new Set(mine.map((item) => item.bank).filter(Boolean))
  const waiting = mine.filter((item) => !item.bank && !item.hidden_at)
  const before = chosen()
  const changes = []
  let added = 0
  let matched = 0
  for (const line of lines) {
    if (known.has(line.mark)) continue
    known.add(line.mark)
    const cents = invert ? -line.cents : line.cents
    const [near] = waiting.map((item, index) => [distance(item.day, line.day), index, item.cents]).filter(([days, , value]) => value === cents && days <= NEAR)
      .sort((a, b) => a[0] - b[0] || a[1] - b[1])
    if (near) {
      changes.push([waiting.splice(near[1], 1)[0].uid, ENTRY, { bank: line.mark }])
      matched += 1
      continue
    }
    changes.push([await dados.uidOf(ENTRY, '', line.mark), ENTRY,
      { ...NEW_ENTRY, mark: line.mark, bank: line.mark, title: line.title, cents, day: line.day, category: guess(line.title, before) }])
    added += 1
  }
  if (changes.length) await dados.saveAll(changes)
  return { added, matched, known: lines.length - added - matched }
}

export function monthTotals(month) {
  let entered = 0
  const spent = new Map()
  for (const item of entries(month)) {
    if (item.category === APART) continue
    if (item.cents > 0) entered += item.cents
    else spent.set(item.category, (spent.get(item.category) ?? 0) - item.cents)
  }
  const categories = [...spent].sort((a, b) => b[1] - a[1] || (fold(a[0]) < fold(b[0]) ? -1 : 1))
  return { entered, spent: categories.reduce((sum, [, cents]) => sum + cents, 0), categories }
}

// Contas

export const bills = () => dados.list(BILL).filter((item) => !item.closed_at).sort((a, b) => a.due.localeCompare(b.due) || a.created_at.localeCompare(b.created_at))

function bill(uid) {
  const found = bills().find((item) => item.uid === uid)
  if (!found) throw new Error('Esta conta não existe mais.')
  return found
}

/** cents é 0 quando o valor muda sempre, e times é 0 quando a conta não tem fim. */
export async function saveBill({ title, cents, due, repeats = '', times = 0, category = '' }, uid = null) {
  if (!REPEATS.some(([key]) => key === repeats)) throw new Error('Escolha de quanto em quanto tempo a conta se repete.')
  if (!(times >= 0 && times <= MOST_TIMES)) throw new Error(`Use de 0 a ${MOST_TIMES} vezes.`)
  const values = { title: cleanTitle(title), cents: amountOf(cents, true), due: dayOf(due), repeats, times: repeats ? Math.trunc(times) : 0 }
  values.category = category ? categoryOf(category) : guess(values.title)
  if (!uid || bill(uid).due !== values.due) values.month_day = Number(values.due.slice(8))
  if (uid) return dados.save(uid, BILL, values)
  const mark = dados.hex(16)
  return dados.save(await dados.uidOf(BILL, '', mark), BILL, { mark, closed_at: null, ...values })
}

export const removeBill = (uid) => dados.erase(uid)

/** Só anota o que já foi pago. Verdadeiro quando o extrato já tinha trazido o pagamento. */
export async function payBill(uid, cents = 0, day = '') {
  const paid = bill(uid)
  cents = amountOf(cents || paid.cents, true)
  day = dayOf(day)
  if (!cents) throw new Error('Escreva quanto você pagou.')
  const name = `${paid.mark}-${paid.due}`
  const mine = visible()
  const [near] = mine.filter((item) => item.bank && !item.bill && item.cents === -cents && distance(item.day, day) <= NEAR)
    .sort((a, b) => distance(a.day, day) - distance(b.day, day))
  const changes = []
  // Outro aparelho pode ter pago a mesma conta antes de os dois conversarem.
  if (!mine.some((item) => item.bill === name)) {
    changes.push(near ? [near.uid, ENTRY, { bill: name }]
      : [await dados.uidOf(ENTRY, '', name), ENTRY, { ...NEW_ENTRY, mark: name, bill: name, title: paid.title, cents: -cents, day, category: paid.category }])
  }
  const following = nextDue(paid.due, paid.repeats, paid.month_day)
  changes.push([uid, BILL, !following || paid.times === 1 ? { closed_at: dados.utcNow() } : { due: following, times: Math.max(0, paid.times - 1) }])
  await dados.saveAll(changes)
  return Boolean(near)
}

export function nextDue(due, repeats, monthDay) {
  const [year, month, day] = due.split('-').map(Number)
  const text = (date) => date.toISOString().slice(0, 10)
  if (repeats === 'week') return text(new Date(Date.UTC(year, month - 1, day + 7)))
  if (repeats !== 'month' && repeats !== 'year') return ''
  const months = month - 1 + (repeats === 'month' ? 1 : 12)
  const last = new Date(Date.UTC(year, months + 1, 0)).getUTCDate()
  return text(new Date(Date.UTC(year, months, Math.min(monthDay, last))))
}

// Metas

/** Cada meta com cents (o valor dela) e now (o que foi guardado, ou gasto neste mês). */
export function goals() {
  const saved = new Map()
  for (const item of dados.list(SAVING)) saved.set(item.goal_id, (saved.get(item.goal_id) ?? 0) + item.cents)
  const month = monthTotals(today().slice(0, 7))
  const spent = new Map(month.categories)
  return dados.list(GOAL).sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'))
    .map((goal) => ({ ...goal, now: goal.kind === 'save' ? saved.get(goal.uid) ?? 0 : goal.category ? spent.get(goal.category) ?? 0 : month.spent }))
}

export async function saveGoal({ kind, cents, name = '', category = '', due = '' }, uid = null) {
  if (!GOALS.some(([key]) => key === kind)) throw new Error('Escolha o tipo da meta.')
  if (kind === 'limit') {
    category = category ? categoryOf(category) : ''
    name = category ? `Limite de ${category}` : 'Limite do mês'
  } else category = ''
  name = nameOf(name)
  due = due && kind === 'save' ? dayOf(due) : ''
  if (due && due !== (uid ? dados.find(uid)?.due : '') && due <= today()) throw new Error('O prazo da meta precisa ser um dia depois de hoje.')
  if (dados.list(GOAL).some((item) => item.uid !== uid && fold(item.name) === fold(name))) throw new Error('Já existe uma meta com esse nome.')
  if (!uid) {
    // Nomes iguais têm o mesmo identificador nos dois aparelhos, a menos que uma meta renomeada já o use.
    uid = await dados.uidOf(GOAL, '', fold(name))
    if (dados.find(uid)) uid = null
  }
  return dados.save(uid, GOAL, { name, kind, cents: Math.abs(amountOf(cents)), category, due })
}

/** O que a meta tinha em um lugar continua lá: só o plano acaba, não o dinheiro. */
export async function removeGoal(uid) {
  const mine = dados.list(SAVING).filter((item) => item.goal_id === uid)
  const stays = mine.filter((item) => dados.has(item.place_id))
  if (stays.length) {
    await dados.saveAll(stays.map(({ place_id, cents, day, note = '', created_at }) => [null, MOVE, { place_id, kind: 'move', cents, day, note, created_at }]))
  }
  await dados.erase(...mine.map((item) => item.uid), uid)
}

/** O que entrou em uma meta e saiu dela, do mais novo para o mais antigo. Um lugar apagado não conta. */
export const savings = (goal) => dados.list(SAVING).filter((item) => item.goal_id === goal).sort(byAge).reverse()
  .map((item) => ({ ...item, note: item.note ?? '', place_id: dados.has(item.place_id) ? item.place_id : null }))

/**
 * Negativo tira da meta, e aí o motivo é obrigatório. Devolve quanto ficou.
 * Com place, o dinheiro também entra naquele lugar, ou sai dele. counted diz que algum lugar já o inclui.
 */
export async function putInGoal(goalUid, cents, { note = '', day = '', place = null, counted = false } = {}, uid = null) {
  const goal = goals().find((item) => item.uid === goalUid && item.kind === 'save')
  if (!goal) throw new Error('Esta meta não existe mais.')
  const before = uid && savings(goalUid).find((item) => item.uid === uid)
  if (uid && !before) throw new Error('Este lançamento não existe mais.')
  cents = amountOf(cents)
  const values = { cents, note: noteOf(note), day: pastDay(day), place_id: place || null, counted: counted && !place ? 1 : 0 }
  if (cents < 0 && !values.note && !(before?.cents < 0)) throw new Error('Escreva o motivo da retirada.') // Versões antigas não pediam.
  const total = goal.now + cents - (before ? before.cents : 0)
  if (total < 0) throw new Error('Não dá para tirar mais do que foi guardado.')
  const near = place ? checkPlace(place, cents, before) : []
  if (!before) values.created_at = nextMoment([...near, ...savings(goalUid)], values.day)
  await dados.save(uid, SAVING, { goal_id: goalUid, ...values })
  return total
}

export async function removeSaving(uid) {
  const item = dados.find(uid)
  if (!item) throw new Error('Este lançamento não existe mais.')
  if (savings(item.goal_id).reduce((sum, { cents }) => sum + cents, 0) - item.cents < 0) throw new Error('Apague antes as retiradas que usaram este valor.')
  await dados.erase(uid)
}

/** Diz onde está o que a meta tinha sem lugar. Sem place, algum lugar já inclui esse dinheiro. */
export async function placeGoal(goalUid, place) {
  const waiting = savings(goalUid).filter((item) => !item.place_id && !item.counted)
  const added = waiting.reduce((sum, { cents }) => sum + cents, 0)
  if (place) checkPlace(place, added)
  const before = place && one(place).now
  if (waiting.length) await dados.saveAll(waiting.map((item) => [item.uid, SAVING, { place_id: place || null, counted: place ? 0 : 1 }]))
  // Um valor anotado no lugar depois desses dias os esconderia, então hoje recebe o novo.
  if (place && one(place).now !== before + added) await saveMove(place, { kind: 'value', cents: before + added })
}

// Textos

export function moneyText(cents, plus = false) {
  const value = Math.abs(cents)
  const whole = String(Math.floor(value / 100)).replace(/\B(?=(\d{3})+$)/g, '.')
  return `${cents < 0 ? '-' : plus && cents ? '+' : ''}R$ ${whole},${String(value % 100).padStart(2, '0')}`
}

/** Quanto guardar por mês para ter tudo no dia. */
function pace(due, left) {
  if (!due) return ''
  const now = today()
  const text = due.split('-').reverse().join('/')
  if (due < now) return ` O prazo era ${text}.`
  const months = Math.max(1, (Number(due.slice(0, 4)) - Number(now.slice(0, 4))) * 12 + Number(due.slice(5, 7)) - Number(now.slice(5, 7)))
  return ` Para ter tudo até ${text}, guarde ${moneyText(Math.ceil(left / months))}${months === 1 ? '' : ' por mês'}.`
}

export function goalText({ kind, cents, now, due = '' }) {
  const text = `${moneyText(now)} de ${moneyText(cents)}, ${Math.round((now * 100) / cents)}%`
  const left = cents - now
  if (kind === 'save') return `${text}. ${left > 0 ? `Faltam ${moneyText(left)}.${pace(due, left)}` : 'Você chegou lá.'}`
  return `${text} neste mês. ${left >= 0 ? `Ainda cabem ${moneyText(left)}.` : `Passou ${moneyText(-left)}.`}`
}
