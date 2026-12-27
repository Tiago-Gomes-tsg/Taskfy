// Onde está o dinheiro, os bens e quanto tudo soma. As regras são as de taskfy/core/services/worth_service.py.
// Nenhum banco é consultado: os valores são os que a pessoa escreveu.
import ready from '../../taskfy/resources/financas.json' with { type: 'json' }
import { fold } from './adicionar.js'
import * as dados from './dados.js'
import { amountOf, dayOf, goals, moneyText, nameOf, noteOf, savings, today } from './financas.js'

const [PLACE, MOVE, SAVING] = ['money_place', 'money_move', 'money_saving']
export const KINDS = ready.places
export const LOOSE = 'Metas, sem dizer onde'
const NO_BANK = 'Sem banco informado'
const UNKNOWN = { key: '', name: 'Outro', group: 'invested' } // Um tipo de uma versão mais nova do Taskfy.
const MONTHS_SHOWN = 12

const kindOf = (key) => KINDS.find((item) => item.key === key) ?? UNKNOWN
export const isGood = (item) => item.kind.group === 'goods'
const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0)
const byName = (a, b) => compare(fold(a), fold(b))
const inOrder = (a, b) => compare(a.day, b.day) || compare(a.created_at, b.created_at)
const byResult = (a, b) => inOrder(a, b) || (a.kind === 'value') - (b.kind === 'value') || a.cents - b.cents

/** Quanto havia no fim de um dia, e quanto tinha sido posto. No mesmo instante, o valor conta depois. */
export function amounts(steps, day = '9999') {
  let now = 0
  let put = null
  for (const step of [...steps].sort(byResult)) {
    if (step.day > day) break
    if (step.kind === 'value') now = step.cents
    else {
      now += step.cents
      put = (put ?? 0) + step.cents
    }
  }
  return { now, put }
}

const goalStep = (item, goal) => ({ day: item.day, kind: 'move', cents: item.cents, note: item.note ?? '', created_at: item.created_at, move: null, goal })

/** Cada lugar e cada bem, do maior para o menor: { uid, name, bank, detail, kind, steps, now, put }. */
export function held() {
  const steps = new Map(dados.list(PLACE).map((place) => [place.uid, []]))
  for (const { uid, day, kind, cents, note, created_at, place_id } of dados.list(MOVE)) {
    steps.get(place_id)?.push({ day, kind, cents, note: note ?? '', created_at, move: uid, goal: '' })
  }
  for (const item of dados.list(SAVING)) {
    const goal = dados.find(item.goal_id)
    if (goal) steps.get(item.place_id)?.push(goalStep(item, goal.name))
  }
  return dados.list(PLACE).map((place) => {
    const mine = steps.get(place.uid).sort(inOrder)
    return { uid: place.uid, name: place.name, bank: place.bank ?? '', detail: place.detail ?? '', kind: kindOf(place.kind), steps: mine, ...amounts(mine) }
  }).sort((a, b) => b.now - a.now || byName(a.name, b.name))
}

export function one(uid) {
  const found = held().find((item) => item.uid === uid)
  if (!found) throw new Error('Este item não existe mais.')
  return found
}

/** O que foi guardado em metas sem dizer onde o dinheiro está. */
export function loose() {
  return goals().filter((goal) => goal.kind === 'save').map((goal) => {
    const steps = savings(goal.uid).filter((item) => !item.place_id && !item.counted).map((item) => goalStep(item, goal.name))
    return { uid: goal.uid, name: goal.name, steps, now: amounts(steps).now }
  }).filter((item) => item.now)
}

export function worth() {
  const found = { held: held(), loose: loose(), kept: 0, invested: 0, goods: 0 }
  const [kinds, banks] = [new Map(), new Map()]
  const add = (map, key, name, cents) => map.set(key, [map.get(key)?.[0] ?? name, (map.get(key)?.[1] ?? 0) + cents])
  for (const item of found.held) {
    found[item.kind.group] += item.now
    if (isGood(item) || !item.now) continue
    const bank = item.bank || NO_BANK
    add(kinds, item.kind.name, item.kind.name, item.now)
    add(banks, fold(bank), bank, item.now)
  }
  const spare = found.loose.reduce((sum, item) => sum + item.now, 0)
  if (spare) {
    found.kept += spare
    for (const map of [kinds, banks]) add(map, LOOSE, LOOSE, spare)
  }
  const largest = (map) => [...map.values()].filter(([, cents]) => cents).sort((a, b) => b[1] - a[1] || byName(a[0], b[0]))
  const history = historyOf([...found.held, ...found.loose].map((item) => item.steps))
  const change = history.length > 1 ? history.at(-1)[1] - history.at(-2)[1] : null
  return { ...found, kinds: largest(kinds), banks: largest(banks), history, change, total: found.kept + found.invested + found.goods }
}

/** O fim de cada um dos últimos meses, e hoje. */
function historyOf(all) {
  const first = all.flat().map((step) => step.day).sort()[0]
  if (!first) return []
  const [year, month] = today().split('-').map(Number)
  const found = []
  for (let back = MONTHS_SHOWN - 1; back >= 0; back -= 1) {
    const end = new Date(Date.UTC(year, month - back, 0)).toISOString().slice(0, 10)
    if (end.slice(0, 7) < first.slice(0, 7)) continue
    found.push([end.slice(0, 7), all.reduce((sum, steps) => sum + amounts(steps, back ? end : '9999').now, 0)])
  }
  return found
}

function placeValues({ name, kind, bank = '', detail = '' }, uid = null) {
  if (!KINDS.some((item) => item.key === kind)) throw new Error('Escolha o tipo.')
  const values = { name: nameOf(name), kind, detail: noteOf(detail), bank: kindOf(kind).group === 'goods' ? '' : nameOf(bank, 40, true) }
  if (dados.list(PLACE).some((item) => item.uid !== uid && fold(item.name) === fold(values.name))) throw new Error('Já existe um item com esse nome.')
  return values
}

export function savePlace(values, uid) {
  one(uid)
  return dados.save(uid, PLACE, placeValues(values, uid))
}

/** put é o que foi pago ou posto no dia. now é quanto vale hoje, quando é diferente. */
export async function add({ put = 0, day = '', now = null, ...values }) {
  put = amountOf(Math.abs(put), true)
  day = pastDay(day)
  if (now !== null) now = amountOf(Math.abs(now), true)
  else if (!put) throw new Error('Escreva quanto você pôs, ou quanto vale hoje.')
  const place = placeValues(values)
  const mark = dados.hex(16)
  const uid = await dados.uidOf(PLACE, '', mark)
  const changes = [[uid, PLACE, { mark, created_at: dados.utcNow(), ...place }]]
  if (put) changes.push([null, MOVE, { place_id: uid, kind: 'move', cents: put, day, note: '' }])
  if (now !== null && (now !== put || !put)) changes.push([null, MOVE, { place_id: uid, kind: 'value', cents: now, day: today(), note: '' }])
  await dados.saveAll(changes)
  return uid
}

/** Dinheiro que entrou, ou saiu quando negativo, ou quanto há naquele dia. Devolve quanto há agora. */
export async function saveMove(place, { kind, cents, note = '', day = '' }, uid = null) {
  const item = one(place)
  if (!['move', 'value'].includes(kind)) throw new Error('Diga se pôs, tirou, ou se é o valor de hoje.')
  cents = amountOf(kind === 'value' ? Math.abs(cents) : cents, kind === 'value')
  note = noteOf(note)
  day = pastDay(day)
  const before = uid && item.steps.find((step) => step.move === uid)
  if (uid && !before) throw new Error('Este lançamento não existe mais.')
  const others = item.steps.filter((step) => step !== before)
  const values = { kind, cents, note, day, created_at: before ? before.created_at : nextMoment(others, day) }
  const { now } = amounts([...others, values])
  if (now < 0) throw new Error(tooMuch(item))
  await dados.save(uid, MOVE, { place_id: place, ...values })
  return now
}

export const removeMove = (uid) => dados.erase(uid)

/** O que uma meta tinha ali volta a não dizer onde está. */
export async function removePlace(uid) {
  const linked = dados.list(SAVING).filter((item) => item.place_id === uid)
  if (linked.length) await dados.saveAll(linked.map((item) => [item.uid, SAVING, { place_id: null }]))
  await dados.erase(...dados.list(MOVE).filter((item) => item.place_id === uid).map((item) => item.uid), uid)
}

/** Recusa o que não cabe no lugar. Devolve o que ele já tem. */
export function checkPlace(uid, cents, before = null) {
  const item = one(uid)
  if (isGood(item)) throw new Error('Escolha um lugar que guarda dinheiro.')
  const mine = before?.place_id === uid ? before.cents : 0
  if (cents < 0 && item.now + cents - mine < 0) throw new Error(tooMuch(item))
  return item.steps
}

/** Dois lançamentos do mesmo dia nunca dividem o segundo, porque a ordem deles muda o resultado. */
export function nextMoment(steps, day) {
  const last = steps.filter((step) => step.day === day).map((step) => step.created_at).sort().at(-1) ?? ''
  const now = dados.utcNow()
  return now > last ? now : new Date(Date.parse(last) + 1000).toISOString().slice(0, 19) + '+00:00'
}

export function pastDay(text) {
  const day = dayOf(text)
  if (day > today()) throw new Error('Use um dia até hoje.')
  return day
}

const tooMuch = (item) => `Há só ${moneyText(item.now)} em ${item.name}. Se o valor mudou, atualize-o antes.`

/** O tipo e o banco, e quanto rendeu desde que foi posto. */
export function heldText({ kind, bank, detail, now, put }) {
  const parts = [[kind.name, bank].filter(Boolean).join(', ')]
  if (put > 0) {
    if (kind.group === 'goods') parts.push(`Custou ${moneyText(put)}`)
    else if (now !== put && !['account', 'cash'].includes(kind.key)) parts.push(`Coloquei ${moneyText(put)}, ${now > put ? 'rendeu' : 'perdeu'} ${moneyText(Math.abs(now - put))}`)
  }
  return [...parts, detail].filter(Boolean).join('. ')
}
