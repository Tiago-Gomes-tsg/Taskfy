// O cronograma e as sequências, com as mesmas regras de taskfy/core/services/schedule_service.py: mude nos dois.
// Nada aqui usa a IA nem a internet. Os dias são textos como 2026-12-24, e as horas são minutos do dia.
import { changedDays, daysOf as workoutDays, workouts } from './academia.js'
import { fold } from './adicionar.js'
import * as cadernos from './cadernos.js'
import * as dados from './dados.js'
import * as estudos from './estudos.js'
import * as planejador from './planejador.js'
import * as regras from './regras.js'
import { addDays, dayKey, daysBetween, endOfDay, formatDay, formatDuration, localIso, parse } from './tempo.js'

const { DATA, DAY, KINDS, clock, daysOf } = planejador
export { DATA, DAY, KINDS, clock, daysOf }
export const LIMITS = DATA.routine
export const TIMES = DATA.times
export const FOCUS = DATA.focus
export const DAY_NAMES = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
export const EVERY_DAY = '0,1,2,3,4,5,6'
export const COLORS = ['#6FB1FF', '#FF9F6E', '#66D3A0', '#C79BFF', '#F2C879', '#FF8FB1', '#5FD0D8', '#B5CC6A']
const CATEGORY = 'Estudos'
const AUTO = /^a[0-9]{1,9}$/
const FROM_AUTO = /^a[0-9]{1,9}\|/
const MOST_WAY = 240
const MOST_WEEKS = 52
const LEAST_FOCUS = 5 * 60 // Segundos. Menos que isso é um foco começado por engano.
const CARD_SECONDS = 20
const WITH_WORKOUT = 'gym|' // Começa a marca do horário de academia que veio com um treino em outra data.
const LATE_HOURS = 4 // Um estudo de ontem ainda pode ser feito até esta hora.
const LEAST_SLOT = 15
const AHEAD = 6 // Quantos dias um estudo que perdeu o lugar procura outro.
const SHORTEST = 25
const OLDEST = 1100
const [ROUTINE, ITEM, SUBJECT, BLOCK, SESSION, RULE, PAUSE] =
  ['study_routine', 'routine_item', 'study_subject', 'study_block', 'study_session', 'streak_rule', 'study_pause']

// Dias e números

const at = (day) => new Date(`${day}T12:00`)
export const today = (now = new Date()) => dayKey(now)
export const shift = (day, days) => dayKey(addDays(at(day), days))
export const weekdayOf = (day) => (at(day).getDay() + 6) % 7
const minuteOf = (date) => date.getHours() * 60 + date.getMinutes()
const isDay = (text) => /^\d{4}-\d\d-\d\d$/.test(text ?? '') && !Number.isNaN(at(text).getTime()) && dayKey(at(text)) === text
const dates = (day) => [shift(day, -1), day, shift(day, 1)]
const localDay = (moment) => (parse(moment) ? dayKey(parse(moment)) : '')
const clamp = (value, least, most) => Math.max(least, Math.min(most, value))
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0)
export const dayText = (day) => formatDay(at(day))
export const duration = (minutes) => formatDuration(minutes * 60)

/** De 07:30, 7h30, 7h ou dos minutos do dia. */
export function minutesOf(value) {
  if (Number.isInteger(value) && value >= 0 && value < DAY) return value
  const match = typeof value === 'string' && value.match(/^\s*(\d{1,2})\s*(?:[:hH]\s*(\d{2})?)?\s*$/)
  if (match && Number(match[1]) < 24 && Number(match[2] ?? 0) < 60) return Number(match[1]) * 60 + Number(match[2] ?? 0)
  throw new Error('Escreva a hora como 07:30.')
}

function number(value, name, least, most) {
  const found = value === '' || value === null ? NaN : Math.trunc(Number(value))
  if (Number.isNaN(found)) throw new Error(`${name}: escreva um número.`)
  if (found < least || found > most) throw new Error(`${name}: use de ${least} a ${most}.`)
  return found
}

function text(value, what) {
  const clean = String(value ?? '').split(/\s+/).filter(Boolean).join(' ')
  if (!clean || clean.length > 60) throw new Error(`Escreva ${what}, com até 60 letras.`)
  return clean
}

const weekdays = (value) => daysOf(typeof value === 'string' ? value : [...(value ?? [])].join(',')).join(',')

function fits(start, minutes) {
  if (start + minutes > DAY) throw new Error('O estudo precisa acabar antes da meia-noite. Comece mais cedo ou diminua o tempo.')
  return minutes
}

function known(values, now, what) {
  const unknown = Object.keys(values).filter((name) => !(name in now))
  if (unknown.length) throw new Error(`${what} não tem o campo ${unknown.sort().join(', ')}.`)
}

/** Uma mudança de cada vez: cada uma lê e depois grava, e duas juntas fariam a mesma tarefa duas vezes. */
let last = Promise.resolve()
const one = (action) => (...values) => {
  const mine = last.then(() => action(...values))
  last = mine.catch(() => {})
  return mine
}

// Rotina

export function routine() {
  const usual = { rest_days: '', best_time: 'any', make_tasks: 1, answered: '', ...Object.fromEntries(Object.entries(LIMITS).map(([name, item]) => [name, item.default])) }
  const found = { ...usual, ...dados.list(ROUTINE)[0] }
  for (const [name, item] of Object.entries(LIMITS)) found[name] = clamp(found[name], item.min, item.max) // Outro aparelho pode mandar qualquer número.
  return found
}

async function keepRoutine(changes) {
  const { uid: _uid, created_at: _created, updated_at: _updated, ...now } = routine()
  await dados.save(await dados.uidOf(ROUTINE), ROUTINE, { ...now, ...changes })
}

async function _saveRoutine(changes) {
  const clean = {}
  for (const [name, value] of Object.entries(changes)) {
    if (LIMITS[name]) clean[name] = number(value, LIMITS[name].name, LIMITS[name].min, LIMITS[name].max)
    else if (name === 'best_time') {
      if (!TIMES.some(([key]) => key === value)) throw new Error('Escolha manhã, tarde, noite ou tanto faz.')
      clean[name] = value
    } else if (name === 'rest_days') clean[name] = weekdays(value)
    else if (name === 'make_tasks') clean[name] = Number(Boolean(value))
    else throw new Error(`O cronograma não tem o ajuste ${name}.`)
  }
  await keepRoutine(clean)
  return _rebuild()
}

/** O que todo mundo tem e ainda não foi respondido, na ordem da entrevista. */
export function questions() {
  const answered = new Set([...routine().answered.split(','), ...items().map((item) => item.kind)])
  return DATA.kinds.filter((kind) => kind.base && !answered.has(kind.key))
}

async function _answerNo(kind) {
  if (!KINDS[kind]) throw new Error('Esse tipo de compromisso não existe.')
  const answered = new Set([...routine().answered.split(',').filter(Boolean), kind])
  await keepRoutine({ answered: [...answered].sort().join(',') })
}

function allItems() {
  return dados.list(ITEM).sort((a, b) => byText(a.created_at, b.created_at)).map((item) => ({
    ...item, starts: ((item.starts % DAY) + DAY) % DAY, ends: ((item.ends % DAY) + DAY) % DAY,
    ready: clamp(item.ready, 0, MOST_WAY), going: clamp(item.going, 0, MOST_WAY), coming: clamp(item.coming, 0, MOST_WAY), spare: clamp(item.spare ?? 0, 0, MOST_WAY), loose: item.loose ?? 0,
    closes: item.closes ?? 0, usual: item.usual ?? -1, every: clamp(item.every ?? 1, 1, MOST_WEEKS), since: isDay(item.since) ? item.since : '', cancels: item.cancels ?? '',
  }))
}
const weekly = () => allItems().filter((item) => !item.day)

/** O que é de toda semana, na ordem do dia. */
export const items = () => weekly().sort((a, b) => a.starts - b.starts || byText(a.title, b.title))

export function item(uid) {
  const found = allItems().find((one) => one.uid === uid)
  if (!found) throw new Error('Esse compromisso não está mais na rotina.')
  return found
}

const markUid = (kind, mark) => dados.uidOf(kind, '', mark)

function cleanItem(values, before = null) {
  const kind = values.kind || (before?.kind ?? 'other')
  const usual = KINDS[kind]
  if (!usual) throw new Error('Esse tipo de compromisso não existe.')
  const now = before ? { ...before } : {
    mark: dados.hex(16), title: kind === 'other' ? '' : usual.name, weekdays: usual.days,
    starts: usual.starts, ends: usual.ends, ready: 0, going: 0, coming: 0,
    // Os formulários mostram os minutos comuns, e aqui ninguém os veria. Só o sono os tem sem ninguém dizer.
    ...(kind === 'sleep' && { ready: usual.ready, going: usual.going, coming: usual.coming }),
    light: 0, travel_light: 0, spare: 0, loose: 0, day: '', replaces: '',
    closes: 0, usual: -1, every: 1, since: '', cancels: '',
  }
  if (!before && kind === 'sleep' && values.loose) [now.starts, now.ends, now.title] = [...planejador.FREE_NIGHT, 'Noite sem hora']
  known(values, { ...now, kind }, 'A rotina')
  Object.assign(now, Object.fromEntries(Object.entries(values).filter(([, value]) => value !== null && value !== undefined)))
  const clean = {
    mark: now.mark, kind, title: text(now.title, 'um nome para o compromisso'), weekdays: weekdays(now.weekdays),
    starts: minutesOf(now.starts), ends: minutesOf(now.ends), light: Number(Boolean(now.light)), travel_light: Number(Boolean(now.travel_light)),
    loose: Number(Boolean(now.loose)), closes: Number(Boolean(now.closes)), usual: number(now.usual, 'O dia mais comum', -1, 6),
    every: number(now.every, 'A cada quantas semanas', 1, MOST_WEEKS), since: '', cancels: String(now.cancels || ''),
    day: now.day, replaces: now.replaces,
  }
  for (const [name, title] of [['ready', 'Se arrumar'], ['going', 'Ir'], ['coming', 'Voltar'], ['spare', 'Folga depois']]) clean[name] = number(now[name], title, 0, MOST_WAY)
  if (!clean.weekdays && !clean.day) throw new Error('Escolha pelo menos um dia da semana.')
  const days = daysOf(clean.weekdays)
  if (days.length < 2 || kind === 'sleep') clean.usual = -1
  else if (clean.usual >= 0 && !days.includes(clean.usual) && values.usual === undefined) clean.usual = days[0] // Só os dias mudaram.
  if (clean.usual >= 0 && !days.includes(clean.usual)) throw new Error('O dia mais comum precisa ser um dos dias marcados.')
  if (clean.every > 1) {
    clean.since = now.since || today()
    if (!isDay(clean.since)) throw new Error('Diga uma data em que isso acontece.')
  }
  if (clean.cancels && (clean.cancels === clean.mark || !weekly().some((other) => other.mark === clean.cancels))) throw new Error('Escolha da rotina o compromisso que não acontece nesse dia.')
  if (clean.starts === clean.ends && !clean.day && !clean.cancels) throw new Error('O começo e o fim não podem ser iguais.')
  return clean
}

async function _saveItems(list) {
  const clean = list.map((values) => cleanItem(values))
  await dados.saveAll(await Promise.all(clean.map(async (values) => [await markUid(ITEM, values.mark), ITEM, values])))
  return _rebuild()
}

async function _saveItem(values, uid = null) {
  if (!uid) return _saveItems([values])
  await dados.save(uid, ITEM, cleanItem(values, item(uid)))
  return _rebuild()
}

async function _removeItem(uid) {
  const gone = item(uid)
  const off = (other) => other.cancels === gone.mark
  // Também uma folga de algo que não existe mais.
  const orphans = allItems().filter((other) => other.replaces === gone.mark || (off(other) && other.starts === other.ends)).map((other) => other.uid)
  for (const other of allItems()) if (off(other) && !orphans.includes(other.uid)) await dados.save(other.uid, ITEM, { cancels: '' })
  await dados.erase(uid, ...orphans)
  if (!gone.day && !items().some((other) => other.kind === gone.kind)) await _answerNo(gone.kind)
  return _rebuild()
}

// Uma data diferente

/** Muda um compromisso só em uma data. Sem horas, ele não acontece nela. Conta o que mais mudou de lugar. */
async function _changeDate(uid, day, starts = null, ends = null) {
  const asked = item(uid)
  const base = allItems().find((other) => other.mark === asked.replaces) ?? asked
  if (starts === null) starts = ends = base.starts
  else {
    starts = minutesOf(starts)
    const length = (base.ends - base.starts + DAY) % DAY
    ends = ends === null ? (starts + length) % DAY : minutesOf(ends)
    if (starts === ends) throw new Error('O começo e o fim não podem ser iguais.')
  }
  await keepDate(base, day, starts, ends)
  return _refit(day)
}

async function keepDate(base, day, starts, ends) {
  const before = allItems().find((other) => other.day === day && other.replaces === base.mark)
  const { kind, title, ready, going, coming, spare, closes } = base
  const values = { kind, title, ready, going, coming, spare, closes, loose: 0, weekdays: '', starts, ends, day, replaces: base.mark }
  if (before) await dados.save(before.uid, ITEM, values)
  else {
    const mark = `${base.mark}|${day}`
    await dados.save(await markUid(ITEM, mark), ITEM, { mark, light: 0, travel_light: 0, ...values })
  }
}

/** O horário da academia em uma data acompanha o treino dela. Nulo é o de sempre. Conta o que mudou.
 *  O que a pessoa mudou à mão nessa data fica, e também os estudos que ela pôs em um horário. */
async function _followWorkout(day, happens) {
  const gym = items().filter((one) => one.kind === 'gym')
  if (!gym.length || day < today()) return []
  const marks = gym.map((one) => one.mark)
  const dated = allItems().filter((one) => one.day === day && marks.includes(one.replaces))
  const mine = dated.filter((one) => one.mark.startsWith(WITH_WORKOUT))
  const usual = planejador.onDay(weekly(), weekdayOf(day), day).filter((one) => one.kind === 'gym')
  const need = dated.length > mine.length || usual.length > 0 === happens ? null : happens
  if (mine.length && need !== null && mine.every((one) => (one.starts !== one.ends) === need)) return []
  if (mine.length) await dados.erase(...mine.map((one) => one.uid))
  if (need === null) return mine.length ? _refit(day, '', null, null, byHand(day)) : []
  if (!need) {
    for (const one of usual) await addWorkout(one, day, one.starts, one.starts)
    await _refresh()
    return [`${usual[0].title} saiu de ${dayText(day)} no cronograma`]
  }
  const [base, held, now] = [gym[0], byHand(day), new Date()]
  const [before, length] = [base.ready + base.going, (base.ends - base.starts + DAY) % DAY]
  const [wanted, size] = [base.starts - before, before + length + base.coming]
  const after = day === today(now) && !activity().gym[day] ? minuteOf(now) : 0
  const tight = windowsOf(day, false)
  const free = agenda(day).filter((one) => held.has(one.mark)).reduce((left, one) => planejador.subtract(left, one.start, one.start + one.minutes), tight)
  const first = planejador.nearest(free, wanted, size, after) ?? planejador.nearest(tight, wanted, size, after) ?? wanted
  // Os outros estudos abrem espaço, então não atrapalham.
  const inTheWay = (start) => [...crossingItems(day, start, size), ...crossingStudies(day, start, size, held)]
  const [there, instead, starts] = [inTheWay(first), inTheWay(wanted), first + before]
  await addWorkout(base, day, (starts + DAY) % DAY, (starts + length) % DAY)
  const said = `${base.title} entrou no cronograma de ${dayText(day)}, às ${clock((starts + DAY) % DAY)}`
  const why = there.length ? `, no mesmo horário de ${there.join(', ')}. Mude um dos dois no Cronograma`
    : first !== wanted && instead.length ? `, porque às ${clock(base.starts)} tem ${instead.join(', ')}` : ''
  return [said + why, ...await _refit(day, '', null, null, held)]
}

async function addWorkout(base, day, starts, ends) {
  const { kind, title, ready, going, coming, spare, closes } = base
  const mark = `${WITH_WORKOUT}${base.mark}|${day}`
  await dados.save(await markUid(ITEM, mark), ITEM, { mark, light: 0, travel_light: 0, kind, title, ready, going, coming, spare, closes, loose: 0, weekdays: '', starts, ends, day, replaces: base.mark })
}

/** Os estudos de uma data com o horário escolhido pela pessoa. */
function byHand(day) {
  const fixed = new Set(weekBlocks(day).filter((one) => one.fixed).map((one) => one.mark))
  return new Set(agenda(day).filter((one) => isOpen(one) && (one.moved || fixed.has(one.mark.slice(0, one.mark.lastIndexOf('|'))))).map((one) => one.mark))
}

/** O que cai em um dia ou outro na semana de uma data, e o dia em que está. Primeiro, o mais comum. */
export function either(day) {
  const everyone = allItems()
  const changed = new Map(everyone.filter((one) => one.replaces).map((one) => [`${one.replaces} ${one.day}`, one.starts !== one.ends]))
  const monday = mondayOf(day)
  return everyone.filter((one) => !one.day && one.usual >= 0 && planejador.isTurn(one, day)).map((one) => {
    const days = daysOf(one.weekdays).map((step) => shift(monday, step))
    const usual = shift(monday, one.usual)
    const other = days.find((date) => date !== usual && changed.get(`${one.mark} ${date}`))
    return { item: one, days, chosen: other ?? (changed.get(`${one.mark} ${usual}`) ?? true ? usual : null) }
  })
}

/** Na semana de `day`, ele é nesse dia e não nos outros. Sem `happens`, em nenhum. */
async function _choose(uid, day, happens = true) {
  const found = either(day).find((part) => part.item.uid === uid)
  if (!found?.days.includes(day)) throw new Error('Esse compromisso não cai nesse dia.')
  const { item: base, days, chosen } = found
  if (happens && day === chosen) return []
  const changed = new Map(allItems().filter((one) => one.replaces === base.mark).map((one) => [one.day, one]))
  for (const other of days) {
    const [here, usual] = [happens && other === day, weekdayOf(other) === base.usual]
    if (usual && !here) await keepDate(base, other, base.starts, base.starts)
    else if (here && !usual) await keepDate(base, other, base.starts, base.ends)
    else if (changed.has(other)) await dados.erase(changed.get(other).uid)
  }
  const told = []
  const free = days.find((other) => other === chosen && other !== day) ?? null
  for (const other of [day, ...days.filter((one) => one !== day)]) if (other >= today()) told.push(...await _refit(other, '', null, free)) // O estudo vai para o dia que ficou livre.
  return told
}

/** As folgas de uma data, cada uma com o que ela tira. */
export function daysOff(day) {
  const everyone = allItems()
  const names = new Map(everyone.map((one) => [one.mark, one.title]))
  return planejador.onDay(everyone, weekdayOf(day), day).filter((one) => one.starts === one.ends).map((one) => [one.title, names.get(one.cancels) ?? ''])
}

/** Em palavras, o que faz um compromisso não ser em todos os dias dele, e o que ele faz com eles. */
export const rhythm = (one) => [
  one.usual >= 0 && `em um só desses dias, quase sempre ${DAY_NAMES[one.usual].toLowerCase()}`,
  one.every > 1 && one.since && `a cada ${one.every} semanas, contando da semana de ${one.since.split('-').reverse().join('/')}`,
  one.cancels && `no lugar de ${weekly().find((other) => other.mark === one.cancels)?.title ?? ''}`,
  one.closes && 'sem estudo depois',
].filter(Boolean)

/** O que faz a semana de uma data ser diferente da comum. */
export const special = (day) => weekly().filter((one) => one.every > 1 && planejador.isTurn(one, day)).map((one) => one.title)

/** O que já começou hoje e pode ter ido até mais tarde. Primeiro o mais provável: o último trabalho ou aula. */
export function beganToday() {
  const minute = minuteOf(new Date())
  const order = (one) => Number(!planejador.isHeavy(one.kind))
  return dayItems(today()).filter((one) => one.kind !== 'sleep' && one.first >= 0 && one.first <= minute).sort((a, b) => order(a) - order(b) || b.last - a.last)
}

/** Algo de hoje foi até mais tarde. Os estudos no caminho vão para depois dele, ou para outro dia. */
async function _leaveLate(uid, at) {
  const part = beganToday().find((one) => one.item.uid === uid)
  if (!part) throw new Error('Esse compromisso não começou hoje.')
  const base = allItems().find((other) => other.mark === part.item.replaces) ?? part.item
  const [starts, ends, usual] = [part.first % DAY, minutesOf(at), (base.ends - base.starts + DAY) % DAY]
  if ((ends - starts + DAY) % DAY <= usual) throw new Error(`Escolha uma hora depois das ${clock(starts + usual)}.`)
  if (part.item.day && !part.item.replaces) await dados.save(uid, ITEM, { ends })
  else await keepDate(base, today(), starts, ends)
  return _refit(today(), '', part.first)
}

/** Algo que acontece uma vez só, como um dentista. */
async function _addDate(title, day, starts, ends) {
  const clean = cleanItem({ kind: 'other', title, weekdays: '', starts, ends, ready: 0, going: 0, coming: 0, day })
  if (clean.starts === clean.ends) throw new Error('O começo e o fim não podem ser iguais.')
  await dados.save(await markUid(ITEM, clean.mark), ITEM, clean)
  return _refit(day)
}

async function _undoDate(uid) {
  const { day } = item(uid)
  if (!day) throw new Error('Esse compromisso é de toda semana.')
  await dados.erase(uid)
  return _refit(day)
}

/** O que a rotina tem em uma data, em ordem, com o que mudou só nela. */
export function dayItems(day) {
  const everyone = allItems()
  const byMark = new Map(everyone.map((one) => [one.mark, one]))
  return planejador.spans(everyone, planejador.around(weekdayOf(day), dates(day)))
    .filter((part) => byMark.has(part.mark) && part.end > 0 && part.start < DAY)
    .map((part) => {
      const mine = byMark.get(part.mark)
      return { item: mine, title: mine.title, kind: mine.kind, start: part.start, end: part.end, first: part.from, last: part.to, changed: Boolean(mine.day) }
    })
    .sort((a, b) => a.first - b.first || a.last - b.last)
}

export const calledOff = (day) => allItems().filter((one) => one.day === day && one.starts === one.ends)

// Matérias

const everySubject = () => dados.list(SUBJECT)
export const subjects = (archived = false) => everySubject().filter((one) => Boolean(one.archived_at) === archived).map((one) => ({
  ...one, focus: FOCUS.some(([value]) => value === one.focus) ? one.focus : 2,
  weekly_minutes: clamp(one.weekly_minutes, 0, 5000), minutes: one.minutes ? clamp(one.minutes, 10, 240) : 0,
})).sort((a, b) => a.position - b.position || byText(a.created_at, b.created_at))

export function subject(uid) {
  const found = everySubject().find((one) => one.uid === uid)
  if (!found) throw new Error('Essa matéria não existe mais.')
  return found
}

async function keepSubject(values, uid) {
  const everyone = everySubject()
  let before = uid ? subject(uid) : null
  const name = text(values.name ?? before?.name ?? '', 'o nome da matéria')
  const other = everyone.find((one) => fold(one.name) === fold(name) && one.uid !== uid)
  if (other && (before || !other.archived_at)) throw new Error('Já existe uma matéria com esse nome.')
  before ??= other // A que foi guardada volta com o histórico.
  const now = before ? { ...before } : {
    name, color: COLORS[everyone.length % COLORS.length], focus: 2, weekly_minutes: 0, minutes: 0,
    weekdays: EVERY_DAY, notebook_id: null, deck_id: null, position: everyone.length,
  }
  known(values, now, 'A matéria')
  Object.assign(now, values)
  const focus = number(now.focus, 'Foco', 0, 4)
  if (!FOCUS.some(([value]) => value === focus)) throw new Error('O foco é 4 (foco), 2 (normal), 1 (só manter) ou 0 (pausada).')
  if (!/^#[0-9a-f]{6}$/i.test(now.color)) throw new Error('Escolha uma cor.')
  const minutes = number(now.minutes, 'Tempo de cada estudo', 0, 240)
  const clean = {
    name, color: now.color, focus, weekly_minutes: number(now.weekly_minutes, 'Tempo por semana', 0, 5000), minutes: minutes && Math.max(10, minutes),
    weekdays: weekdays(now.weekdays), notebook_id: now.notebook_id || null, deck_id: now.deck_id || null,
    position: number(now.position, 'Posição', 0, 10_000), archived_at: null,
  }
  if (!clean.weekdays) throw new Error('Escolha pelo menos um dia da semana.')
  if (before) return dados.save(before.uid, SUBJECT, clean)
  // O mesmo nome dá a mesma marca em qualquer aparelho, e a sequência da matéria é achada por ela.
  const taken = new Set(everyone.map((one) => one.mark))
  let mark = fold(name)
  for (let next = 2; taken.has(mark); next += 1) mark = `${fold(name)} ${next}`
  const mine = await dados.uidOf(SUBJECT, '', fold(name))
  return dados.save(dados.find(mine) ? null : mine, SUBJECT, { mark, ...clean })
}

async function _saveSubject(values, uid = null) {
  await keepSubject(values, uid)
  return _rebuild()
}

/** Cada uma é nova, ou muda a que tem o mesmo nome. */
async function _saveSubjects(list) {
  for (const values of list) await keepSubject(values, subjects().find((one) => fold(one.name) === fold(String(values.name ?? '').trim()))?.uid ?? null)
  return _rebuild()
}

async function _removeSubject(uid) {
  subject(uid)
  await dados.save(uid, SUBJECT, { archived_at: dados.utcNow() })
  return _rebuild()
}

// A semana

const isBlock = (one) => !one.gone && one.weekday >= 0 && one.weekday <= 6 && one.start >= 0 && one.start < DAY && one.minutes >= 5 && one.minutes <= DAY - one.start
export const blocks = () => dados.list(BLOCK).filter(isBlock).sort((a, b) => a.weekday - b.weekday || a.start - b.start || byText(a.mark, b.mark))

export function block(uid) {
  const found = blocks().find((one) => one.uid === uid)
  if (!found) throw new Error('Esse horário não está mais no cronograma.')
  return found
}

const mondayOf = (day) => shift(day, -weekdayOf(day))
const weekDates = (day) => Array.from({ length: 7 }, (_, step) => shift(mondayOf(day), step))
const weeks = new Map() // As semanas que não são a comum, pelo que as forma.

/** Os estudos da semana de uma data. Uma com algo de tantas em tantas semanas é montada à parte. */
export function weekBlocks(day) {
  const [mine, usual] = [weekly(), blocks()]
  if (mine.every((one) => one.every <= 1)) return usual
  const active = subjects()
  const marks = new Map(active.map((one) => [one.uid, one.mark]))
  const last = Math.max(0, ...dados.list(BLOCK).filter((one) => AUTO.test(one.mark)).map((one) => Number(one.mark.slice(1))))
  const given = [routine(), mine, active, usual.map((one) => ({ ...one, gone: 0, subject: marks.get(one.subject_id) ?? '' })), last, weekDates(day)]
  const key = JSON.stringify(given)
  if (!weeks.has(key)) {
    if (weeks.size > 12) weeks.clear()
    weeks.set(key, planejador.weekOf(...given))
  }
  if (!weeks.get(key)) return usual
  const ids = new Map(active.map((one) => [one.mark, one.uid]))
  const byMark = new Map(usual.map((one) => [one.mark, one]))
  const changed = mine.map((one) => one.updated_at).reduce((a, b) => (a > b ? a : b))
  return weeks.get(key).map(({ mark, weekday, start, minutes, kind, subject: owner }) => {
    const before = byMark.get(mark)
    return {
      uid: null, fixed: 0, gone: 0, ...before, mark, weekday, start, minutes, kind, subject_id: before?.fixed ? before.subject_id : ids.get(owner),
      updated_at: before && before.updated_at > changed ? before.updated_at : changed,
    }
  })
}

/** Monta a semana em volta do que a pessoa pôs à mão. Com `everything`, nem isso fica. */
async function _rebuild(everything = false) {
  const active = subjects()
  const marks = new Map(active.map((one) => [one.uid, one.mark]))
  const ids = new Map(active.map((one) => [one.mark, one.uid]))
  const rows = dados.list(BLOCK).filter((one) => isBlock(one) || one.gone)
  const [kept, old, changes] = [[], [], []]
  for (const row of rows) {
    const alive = !row.gone && (row.kind === 'free' || marks.has(row.subject_id))
    if (row.fixed && alive && !everything) kept.push(row)
    else if (AUTO.test(row.mark)) old.push(alive ? row : { ...row, gone: 1 })
    else if (!row.gone) changes.push([row.uid, BLOCK, { gone: 1 }])
  }
  const named = (row) => ({ ...row, subject: marks.get(row.subject_id) ?? '' })
  const week = planejador.plan(routine(), weekly(), active, kept.map(named))
  const highest = Math.max(0, ...rows.filter((row) => AUTO.test(row.mark)).map((row) => Number(row.mark.slice(1))))
  const byMark = new Map(rows.map((row) => [row.mark, row]))
  const used = new Set()
  for (const { mark, weekday, start, minutes, kind, subject: owner } of planejador.settle(old.map(named), week, highest)) {
    used.add(mark)
    const values = { weekday, start, minutes, kind, subject_id: ids.get(owner), fixed: 0, gone: 0 }
    const before = byMark.get(mark)
    if (!before) changes.push([await markUid(BLOCK, mark), BLOCK, { mark, ...values }])
    else if (Object.entries(values).some(([name, value]) => before[name] !== value)) changes.push([before.uid, BLOCK, values])
  }
  for (const row of old) if (!used.has(row.mark) && !byMark.get(row.mark).gone) changes.push([row.uid, BLOCK, { gone: 1, fixed: 0 }])
  if (changes.length) await dados.saveAll(changes)
  await _syncRules()
  await _refresh()
  return summary()
}

async function _saveBlock(values, uid = null) {
  const before = uid ? block(uid) : null
  const now = { kind: 'study', minutes: routine().block_minutes, ...before, ...values }
  if (!['study', 'cards'].includes(now.kind)) now.kind = 'study'
  const start = minutesOf(now.start)
  const clean = {
    weekday: number(now.weekday, 'Dia da semana', 0, 6), start, minutes: fits(start, number(now.minutes, 'Duração', 5, 720)),
    subject_id: subject(now.subject_id).uid, kind: now.kind, fixed: 1,
  }
  const over = blocks().find((other) => other.uid !== uid && other.fixed && other.kind !== 'free' && other.weekday === clean.weekday
    && other.start < start + clean.minutes && start < other.start + other.minutes)
  if (over) throw new Error(`Já tem um estudo posto por você às ${clock(over.start)} nesse dia.`)
  if (before) await dados.save(uid, BLOCK, clean)
  else {
    const mark = `m${dados.hex(16)}`
    await dados.save(await markUid(BLOCK, mark), BLOCK, { mark, gone: 0, ...clean })
  }
  return _rebuild()
}

/** Tira um estudo da semana. O horário fica livre, e a próxima semana montada não o enche de novo. */
async function _freeBlock(uid) {
  await dados.save(uid, BLOCK, AUTO.test(block(uid).mark) ? { kind: 'free', fixed: 1 } : { gone: 1 })
  return _rebuild()
}

async function _releaseBlock(uid) {
  await dados.save(uid, BLOCK, AUTO.test(block(uid).mark) ? { fixed: 0 } : { gone: 1 })
  return _rebuild()
}

/** Cada matéria com os minutos e os estudos dela em uma semana. */
export function balance() {
  const study = blocks().filter((one) => one.kind === 'study')
  return subjects().map((one) => {
    const mine = study.filter((block) => block.subject_id === one.uid)
    return { subject: one, minutes: mine.reduce((total, block) => total + block.minutes, 0), count: mine.length }
  })
}

export function summary() {
  const parts = balance()
  if (!parts.length) return 'Falta dizer o que você estuda.'
  const total = parts.reduce((sum, part) => sum + part.minutes, 0)
  if (!total) return 'Não sobrou tempo para estudar com essa rotina. Diminua o tempo livre guardado ou o tempo de cada estudo.'
  const out = parts.filter((part) => part.subject.focus && !part.minutes).map((part) => part.subject.name)
  return `A semana ficou com ${duration(total)} de estudo.${out.length ? ` Não coube: ${out.join(', ')}.` : ''}`
}

/** O que já está nesse horário. É só um aviso: quem decide é a pessoa. */
export const crossing = (day, start, minutes, but = '') => [...crossingItems(day, start, minutes),
  ...crossingStudies(day, start, minutes, new Set(agenda(day).map((one) => one.mark).filter((mark) => mark !== but)))]

const crossingItems = (day, start, minutes) => dayItems(day).filter((part) => part.start < start + minutes && start < part.end)
  .map((part) => `${part.title} (${clock(part.first)} às ${clock(part.last)})`)
const crossingStudies = (day, start, minutes, marks) => agenda(day).filter((one) => marks.has(one.mark) && isOpen(one) && one.start < start + minutes && start < one.start + one.minutes)
  .map((one) => `${titleOf(one)} (${clock(one.start)})`)

// Os dias

const isOpen = (one) => !one.done_at && !one.skipped_at

function sessions() {
  return dados.list(SESSION).filter((one) => isDay(one.day) && isDay(one.planned_day))
    .map((one) => ({ ...one, start: clamp(one.start, 0, DAY - 5), minutes: clamp(one.minutes, 0, DAY) }))
}

/** Os estudos de uma data, em ordem. Os que ninguém tocou ainda são feitos na hora, sem identificador. */
export const agenda = (day, now = new Date()) => agendaOf(day, now, sessions(), weekBlocks(day))

function agendaOf(day, now, all, week) {
  const found = all.filter((one) => one.day === day && !one.gone)
  if (day >= today(now) && !paused(day)) {
    const made = new Set(all.filter((one) => !one.gone).map((one) => one.mark))
    found.push(...plannedOf(day, now, all, week).filter((one) => !made.has(one.mark)))
  }
  return found.sort((a, b) => a.start - b.start || byText(a.mark, b.mark))
}

/** Os blocos de uma data. Um feito hoje para uma hora que já passou espera a semana seguinte. */
function plannedOf(day, now, all, week) {
  const mine = week.filter((one) => one.weekday === weekdayOf(day) && one.kind !== 'free')
  const marks = new Set(mine.map((one) => `${one.mark}|${day}`))
  // Depois de a semana ser montada de novo, o que já foi estudado hoje toma o lugar de um dos novos.
  const spare = all.filter((one) => one.planned_day === day && !one.gone && !marks.has(one.mark) && FROM_AUTO.test(one.mark) && (one.moved || !isOpen(one)))
  const made = new Set(all.filter((one) => !one.gone).map((one) => one.mark))
  const found = []
  for (const one of mine) {
    const mark = `${one.mark}|${day}`
    if (!made.has(mark)) {
      if (day === today(now) && localDay(one.updated_at) === day && one.start + one.minutes <= minuteOf(now)) continue
      const place = spare.findIndex((other) => other.subject_id === one.subject_id && other.kind === one.kind)
      if (place >= 0) {
        spare.splice(place, 1)
        continue
      }
    }
    found.push({
      uid: null, mark, subject_id: one.subject_id, task_id: null, kind: one.kind, title: '', planned_day: day, day, start: one.start, minutes: one.minutes,
      done_at: null, done_minutes: 0, skipped_at: null, tasked: 0, moved: 0, gone: 0,
    })
  }
  return found
}

export function titleOf(session) {
  if (session.title) return session.title
  if (session.kind === 'gym') return 'Treino'
  const name = dados.find(session.subject_id)?.name ?? 'a matéria'
  return session.kind === 'cards' ? `Revisar cartões de ${name}` : `Estudar ${name}`
}

/** Deixa as tarefas e o cronograma de acordo. É chamado sempre, e quase sempre não há nada a fazer. */
async function _refresh(now = new Date()) {
  let changed = await followTasks(now)
  const [all, first, how] = [sessions(), today(now), routine()]
  const [week, next] = [weekBlocks(first), weekBlocks(shift(first, 7))]
  const byMark = new Map(all.map((one) => [one.mark, one]))
  const wanted = new Map()
  for (let step = 0; step < 8; step += 1) {
    const day = shift(first, step)
    if (!paused(day)) for (const one of plannedOf(day, now, all, mondayOf(day) <= first ? week : next)) wanted.set(one.mark, one)
  }
  // O que ninguém tocou segue a semana.
  for (const session of all) {
    if (session.gone || !(FROM_AUTO.test(session.mark) || session.mark.startsWith('m'))) continue
    if (session.planned_day < first || session.planned_day > shift(first, 7) || !isOpen(session) || session.moved) continue
    const plan = wanted.get(session.mark)
    if (!plan) changed = (await putAway(session)) || changed
    else if (['subject_id', 'kind', 'start', 'minutes'].some((name) => session[name] !== plan[name])) {
      await followWeek(session, plan)
      changed = true
    }
  }
  if (how.make_tasks) {
    const until = shift(first, how.days_ahead)
    for (const [mark, plan] of wanted) if (plan.kind === 'study' && plan.day <= until) changed = (await make(plan, byMark.get(mark))) || changed
  }
  return changed
}

async function make(wanted, before) {
  if (before && !before.gone && (before.tasked || !isOpen(before))) return false
  await createTask(before && !before.gone ? before : { ...wanted, uid: before?.uid ?? null })
  return true
}

/** A tarefa de um estudo. O identificador sai da marca, então dois aparelhos fazem a mesma. */
async function createTask(session) {
  const { uid: given, ...values } = session
  const [uid, task] = await Promise.all([given ?? markUid(SESSION, session.mark), dados.uidOf('task', session.mark)])
  const category_id = dados.list('category').find((one) => one.name === CATEGORY)?.uid ?? null
  await dados.saveAll([
    [task, 'task', { ...regras.EMPTY_TASK, title: titleOf(session), category_id, icon_name: 'book', ...times(session) }],
    [uid, SESSION, { ...values, task_id: task, tasked: 1 }],
  ])
  return task
}

async function followWeek(session, wanted) {
  const title = titleOf(session)
  const changes = { subject_id: wanted.subject_id, kind: wanted.kind, start: wanted.start, minutes: wanted.minutes }
  const moved = { ...session, ...changes }
  const task = taskOf(session)
  const saving = [[session.uid, SESSION, changes]]
  // Um nome dado pela pessoa fica.
  if (task && !task.deleted_at) saving.push([task.uid, 'task', { ...times(moved), ...(task.title === title && { title: titleOf(moved) }) }])
  await dados.saveAll(saving)
}

/** A semana mudou. Uma tarefa em que a pessoa escreveu algo agora é dela, e fica. */
async function putAway(session) {
  const task = taskOf(session)
  if (task && !task.deleted_at) {
    const plain = task.title === titleOf(session) && !(task.notes || task.description || task.subtasks?.length)
    if (!plain || task.actual_minutes || task.status !== 'todo') return false
    await dados.erase(task.uid)
  }
  await dados.save(session.uid, SESSION, { gone: 1, tasked: 0, task_id: null })
  return true
}

const taskOf = (session) => dados.find(session.task_id)
const archived = () => ({ status: 'archived', archived_at: dados.utcNow() })

/** O que a pessoa fez na tarefa, em qualquer tela ou aparelho, também é do cronograma. */
async function followTasks(now) {
  const [oldest, changes] = [shift(today(now), -30), []]
  for (const session of sessions()) {
    const task = !session.gone && session.day >= oldest && taskOf(session)
    if (!task) continue
    let values = null
    if (task.status === 'done') {
      if (!session.done_at) values = { done_at: task.completed_at || dados.utcNow(), done_minutes: session.minutes, skipped_at: null }
    } else if (session.done_at) values = { done_at: null, done_minutes: 0 }
    else if (task.deleted_at) {
      if (!session.skipped_at) values = { skipped_at: task.deleted_at }
    } else {
      const moved = movedInTask(session, task)
      const limit = addDays(at(session.day), task.status === 'todo' ? 1 : 2).setHours(LATE_HOURS, 0, 0, 0)
      if (moved) {
        changes.push([task.uid, 'task', times({ ...session, ...moved })])
        values = moved
      } else if (task.status !== 'archived' && now >= limit) changes.push([task.uid, 'task', archived()]) // O que passou não se acumula como atrasado.
      else if (session.skipped_at && ['todo', 'in_progress'].includes(task.status)) values = { skipped_at: null }
      else if (task.status === 'archived' && session.day >= today(now) && !session.skipped_at) values = { skipped_at: dados.utcNow() }
    }
    if (values) changes.push([session.uid, SESSION, values])
  }
  if (changes.length) await dados.saveAll(changes)
  return changes.length > 0
}

/** Uma tarefa levada para outro dia no calendário leva o estudo junto. */
function movedInTask(session, task) {
  const due = regras.dueOf(task)
  if (!due || task.status === 'archived') return null
  const whole = due.getHours() === 23 && due.getMinutes() === 59
  const begin = parse(task.start_datetime)
  let { start } = session
  if (!whole) start = Math.max(0, minuteOf(due) - session.minutes)
  else if (begin && dayKey(begin) === dayKey(due)) start = minuteOf(begin)
  if (whole && dayKey(due) === session.day && start === session.start) return null
  start = Math.min(start, DAY - 5)
  return { day: dayKey(due), start, minutes: Math.min(session.minutes, DAY - start), moved: 1 }
}

// O que a pessoa faz com um estudo

/** O estudo de uma marca, mesmo quando ele só existe no plano. */
export function find(mark) {
  const day = mark.slice(mark.lastIndexOf('|') + 1)
  const found = sessions().find((one) => one.mark === mark && !one.gone) ?? (isDay(day) ? agenda(day).find((one) => one.mark === mark) : null)
  if (!found) throw new Error('Esse estudo não está mais no cronograma.')
  return found
}

async function write(session, changes) {
  const { uid: given, ...values } = session
  const uid = given ?? await markUid(SESSION, session.mark)
  await dados.save(uid, SESSION, given ? changes : { ...values, ...changes })
  return { ...session, ...changes, uid }
}

/** Leva um estudo para outra hora, só desta vez. Sem hora, ele vai para o primeiro lugar em que cabe. */
async function _move(mark, day, start = null, minutes = null) {
  const session = find(mark)
  if (session.done_at) throw new Error('Esse estudo já foi feito.')
  if (day < today()) throw new Error('Escolha um dia de hoje em diante.')
  let size = minutes === null ? session.minutes : number(minutes, 'Duração', 5, 720)
  if (start === null) {
    const spot = placeOn(day, size, mark)
    if (!spot) throw new Error(`Não há lugar livre ${dayText(day)}. Escolha um horário ou outro dia.`)
    ;[start, size] = spot
  } else {
    start = minutesOf(start)
    size = fits(start, size)
  }
  await shiftTo(session, day, start, size)
  return _refit(day, mark)
}

/** Mais tarde no mesmo dia, ou mais cedo com um número negativo. O que vem depois abre espaço. */
async function _delay(mark, minutes) {
  const session = find(mark)
  return _move(mark, session.day, session.start + number(minutes, 'Atraso', -720, 720))
}

async function shiftTo(session, day, start, minutes) {
  const moved = await write(session, { day, start, minutes, skipped_at: null, moved: 1 })
  const task = taskOf(moved)
  if (task && !task.deleted_at) await dados.save(task.uid, 'task', { ...times(moved), ...(task.status === 'archived' && { status: 'todo', completed_at: null, archived_at: null }) })
}

const windowsOf = (day, margin = true) => planejador.dateWindows(allItems(), weekdayOf(day), dates(day), margin)

function placeOn(day, minutes, but = '') {
  const [now, how] = [new Date(), routine()]
  const pause = how.break_minutes
  let [windows, close] = [windowsOf(day), windowsOf(day, false)]
  for (const one of agenda(day)) if (one.mark !== but && isOpen(one)) [windows, close] = [windows, close].map((free) => planejador.subtract(free, one.start - pause, one.start + one.minutes + pause))
  return planejador.findPlace(windows, close, minutes, Math.min(SHORTEST, minutes), how.best_time, day === today(now) ? minuteOf(now) : 0)
}

/** Depois que algo mudou em uma data, cada estudo que perdeu o lugar acha outro. Conta o que mudou. */
async function _refit(day, keep = '', late = null, first = null, held = new Set()) {
  const now = new Date()
  const minute = day === today(now) ? minuteOf(now) : -1 // O que já começou fica.
  const pause = routine().break_minutes
  let windows = windowsOf(day, false)
  let [roomy, close] = [windowsOf(day), windows]
  const [waiting, told] = [[], []]
  // Na ordem do dia, para cada um abrir espaço para o anterior.
  const order = (one) => (one.mark === keep ? -2 * DAY : held.has(one.mark) ? one.start - DAY : one.start)
  for (const one of agenda(day).filter((item) => isOpen(item) && item.kind === 'study').sort((a, b) => order(a) - order(b))) {
    let { start, minutes } = one
    const inside = windows.some(([first, last]) => first <= start && start + minutes <= last)
    const began = start <= minute && (late === null || start < late) // Se algo foi até mais tarde, o que vinha depois não começou.
    if (!(one.mark === keep || held.has(one.mark) || inside || began)) {
      const spot = planejador.findPlace(roomy, close, minutes, Math.min(SHORTEST, minutes), 'any', Math.max(start, minute))
      if (!spot) {
        waiting.push(one)
        continue
      }
      ;[start, minutes] = spot
      await shiftTo(one, day, start, minutes)
      told.push(`${titleOf(one)} foi para ${clock(start)}`)
    }
    windows = planejador.subtract(windows, start, start + minutes)
    ;[roomy, close] = [roomy, close].map((free) => planejador.subtract(free, start - pause, start + minutes + pause))
  }
  for (const one of waiting) {
    let place = null
    const nearby = Array.from({ length: AHEAD + 1 }, (_, step) => shift(day, step))
    for (const other of first && first >= today(now) ? [first, ...nearby] : nearby) {
      if (paused(other) || (other !== day && daysOf(routine().rest_days).includes(weekdayOf(other)))) continue
      const spot = placeOn(other, one.minutes, one.mark)
      if (!spot) continue
      place = `foi para ${other !== day ? `${dayText(other)}, ` : ''}${clock(spot[0])}`
      await shiftTo(one, other, ...spot)
      break
    }
    told.push(`${titleOf(one)} ${place ?? 'ficou sem lugar nos próximos dias'}`)
  }
  await _refresh()
  return told
}

const momentOf = (day, minutes) => {
  const date = at(day)
  date.setHours(0, minutes, 0, 0)
  return localIso(date)
}

async function _finish(mark, minutes = null) {
  let session = find(mark)
  const size = minutes === null ? session.minutes : number(minutes, 'Tempo estudado', 1, 1440)
  if (session.day > today()) session = await write(session, { day: today(), moved: 1 })
  // Um do passado conta no dia dele: a pessoa só está contando depois.
  const done_at = session.day === today() ? dados.utcNow() : momentOf(session.day, Math.min(session.start + size, DAY - 1))
  session = await write(session, { done_at, done_minutes: size, skipped_at: null })
  const task = taskOf(session)
  if (task && !task.deleted_at && task.status !== 'done') await regras.complete(task.uid)
}

/** A tarefa de um estudo, para o foco. É feita agora quando o cronograma não cria tarefas sozinho. */
async function _taskFor(mark) {
  const session = find(mark)
  const task = taskOf(session)
  return task && !task.deleted_at ? task.uid : createTask(session)
}

async function _reopen(mark) {
  const session = find(mark)
  if (/^(x|gym\|)/.test(mark)) return dados.save(session.uid, SESSION, { gone: 1, done_at: null, done_minutes: 0 })
  await write(session, { done_at: null, done_minutes: 0, skipped_at: null })
  const task = taskOf(session)
  if (task) await dados.save(task.uid, 'task', { status: 'todo', completed_at: null, archived_at: null, deleted_at: null })
}

async function _skip(mark) {
  let session = find(mark)
  if (session.done_at) throw new Error('Esse estudo já foi feito.')
  session = await write(session, { skipped_at: dados.utcNow() })
  const task = taskOf(session)
  if (task && !task.deleted_at) await dados.save(task.uid, 'task', archived())
}

/** Algo estudado fora do plano. */
async function _record(uid, minutes, day = today()) {
  past(day)
  await recordAs(`x${dados.hex(16)}|${day}`, 'study', day, number(minutes, 'Tempo estudado', 1, 1440), subject(uid).uid)
}

/** Treinou, para quem não anota cada série na Academia. */
async function _recordGym(day = today()) {
  past(day)
  await recordAs(`gym|${day}`, 'gym', day, 60, null)
}

function past(day) {
  if (!isDay(day) || day > today() || day < shift(today(), -366)) throw new Error('Escolha um dia de hoje para trás.')
}

async function recordAs(mark, kind, day, minutes, subject_id) {
  const now = new Date()
  const here = day === today(now)
  await dados.save(await markUid(SESSION, mark), SESSION, {
    mark, subject_id, task_id: null, kind, title: '', planned_day: day, day, start: here ? Math.max(0, minuteOf(now) - minutes) : 12 * 60, minutes,
    done_at: here ? localIso(now) : momentOf(day, 12 * 60), done_minutes: minutes, skipped_at: null, tasked: 0, moved: 0, gone: 0,
  })
}

/** O prazo é o dia inteiro, então um estudo que começa mais tarde não é uma tarefa atrasada. */
function times(session) {
  const start = at(session.day)
  start.setHours(0, session.start, 0, 0)
  const end = new Date(Math.min(start.getTime() + session.minutes * 60_000, endOfDay(start).getTime()))
  return {
    due_type: 'datetime', start_datetime: localIso(start), end_datetime: localIso(end), due_datetime: localIso(endOfDay(start)),
    estimated_minutes: session.minutes,
  }
}

// Tempo livre

/** Os horários livres de uma data (Date ou texto), sem a rotina, os estudos e as tarefas com hora.
 *  Fica vazio até a pessoa contar a rotina: antes disso ninguém sabe o que é livre. */
export function freeSlots(when) {
  const day = typeof when === 'string' ? when : dayKey(when)
  if (!items().length) return []
  const { light_minutes: minutes } = routine()
  let windows = windowsOf(day)
  let light = dayItems(day)
    .filter((part) => KINDS[part.kind]?.light && part.last - part.first >= minutes + 10)
    .map((part) => [part.first + Math.floor((part.last - part.first - minutes) / 10) * 5, part.title])
    .filter(([start]) => start >= 0 && start + minutes <= DAY)
    .map(([start, title]) => [start, start + minutes, title, true])
  const taken = agenda(day).filter(isOpen).map((one) => [one.start, one.start + one.minutes])
  for (const task of regras.tasks()) {
    const begin = parse(task.start_datetime)
    if (!begin || dayKey(begin) !== day) continue
    const [first, finish] = [minuteOf(begin), parse(task.end_datetime || task.due_datetime)]
    const ends = finish && dayKey(finish) === day && finish > begin && !(finish.getHours() === 23 && finish.getMinutes() === 59)
    taken.push([first, ends ? minuteOf(finish) : first + (task.estimated_minutes || 30)])
  }
  for (const [first, last] of taken) {
    windows = planejador.subtract(windows, first, last)
    light = light.filter((one) => last <= one[0] || first >= one[1])
  }
  const moment = (value) => { const date = at(day); date.setHours(0, value, 0, 0); return date }
  return [...windows.filter(([first, last]) => last - first >= LEAST_SLOT).map(([first, last]) => [first, last, 'Livre', false]), ...light]
    .sort((a, b) => a[0] - b[0] || a[1] - b[1])
    .map(([first, last, label, quick]) => ({ start: moment(first), end: moment(last), label, light: quick }))
    .filter((slot) => slot.end > new Date())
}
// Os deveres de casa sugerem estes horários.
estudos.schedule.freeSlots = freeSlots

// Férias e doença

export const pauses = () => dados.list(PAUSE).filter((one) => isDay(one.first_day) && isDay(one.last_day)).sort((a, b) => byText(a.first_day, b.first_day))
export const paused = (day) => pauses().some((one) => one.first_day <= day && day <= one.last_day)

async function _addPause(first_day, last_day, reason = '') {
  if (!isDay(first_day) || !isDay(last_day) || last_day < first_day || daysBetween(at(first_day), at(last_day)) > 366) throw new Error('O último dia precisa vir depois do primeiro.')
  const mark = dados.hex(16)
  await dados.save(await markUid(PAUSE, mark), PAUSE, { mark, first_day, last_day, reason: reason.trim() ? text(reason, 'o motivo') : '' })
  await _refresh()
}

async function _removePause(uid) {
  await dados.erase(uid)
  await _refresh()
}

// Sequências

const rules = (key = '') => dados.list(RULE).filter((one) => isDay(one.since) && (!key || one.streak === key)).sort((a, b) => byText(a.since, b.since))

/** Os dias que cada sequência pede na semana de uma data, pelo cronograma. */
function wantedDays(day = today()) {
  const study = weekBlocks(day).filter((one) => one.kind === 'study')
  const found = new Map([['study', weekdays(study.map((one) => one.weekday))]])
  for (const one of subjects()) found.set(`subject:${one.mark}`, weekdays(study.filter((block) => block.subject_id === one.uid).map((block) => block.weekday)))
  const gym = planejador.inWeek(weekly(), weekDates(day)).filter((one) => one.kind === 'gym')
  found.set('gym', weekdays(weekly().some((one) => one.kind === 'gym') ? gym.flatMap((one) => daysOf(one.weekdays)) : workouts().flatMap(workoutDays)))
  return found
}

/** As sequências seguem o cronograma de hoje em diante. O que já aconteceu fica com a regra que tinha. */
async function _syncRules(day = today()) {
  for (const date of [...turns(day), day]) {
    const all = rules()
    for (const [key, days] of wantedDays(date)) {
      const mine = all.filter((one) => one.streak === key)
      const now = mine.at(-1)
      if (date < day && (!now || now.since >= date)) continue
      if ((!now && days) || (now?.follows && now.weekdays !== days)) await putRule(key, mine, date, { weekdays: days })
    }
  }
}

/** As segundas em que começou uma semana de outro tipo sem ninguém abrir o Taskfy, se o cronograma não mudou depois. */
function turns(day) {
  const mine = weekly()
  if (mine.every((one) => one.every <= 1)) return []
  const changed = [...mine, ...blocks()].map((one) => localDay(one.updated_at)).reduce((a, b) => (a > b ? a : b))
  const monday = mondayOf(day)
  return [shift(monday, -7), monday].filter((date) => changed < date && date < day)
}

async function putRule(key, mine, day, changes) {
  const now = mine.at(-1) ?? { weekdays: wantedDays().get(key) ?? '', follows: 1, grace: 1, minutes: 0, active: 1 }
  const values = { makeup: now.makeup ?? 1, weekdays: now.weekdays, follows: now.follows, grace: now.grace, minutes: now.minutes, active: now.active, ...changes }
  const before = mine.findLast((one) => one.since < day)
  const weekday = weekdayOf(day)
  // Um dia que era livre não passa a ser pedido no meio dele.
  const since = before && daysOf(values.weekdays).includes(weekday) && !daysOf(before.weekdays).includes(weekday) ? shift(day, 1) : day
  const rows = mine.filter((one) => one.since >= since).map((one) => [one.uid, RULE, values])
  if (!mine.some((one) => one.since === since)) {
    const mark = `${key}|${since}`
    rows.push([await markUid(RULE, mark), RULE, { mark, streak: key, since, ...values }])
  }
  await dados.saveAll(rows)
}

/** `weekdays` escolhidos à mão deixam de seguir o cronograma, e `follows` volta a seguir. */
async function _setStreak(key, { weekdays: days, follows, grace, minutes, makeup, active }) {
  if (!['study', 'gym'].includes(key) && !subjects().some((one) => `subject:${one.mark}` === key)) throw new Error('Essa sequência não existe.')
  let clean = {}
  if (days !== undefined && days !== null) {
    clean = { weekdays: weekdays(days), follows: 0 }
    if (!clean.weekdays) throw new Error('Escolha pelo menos um dia da semana.')
  }
  if (follows) clean = { weekdays: wantedDays().get(key) ?? '', follows: 1 }
  if (grace !== undefined && grace !== null) clean.grace = number(grace, 'Faltas perdoadas por semana', 0, 6)
  if (minutes !== undefined && minutes !== null) clean.minutes = number(minutes, 'Mínimo por dia', 0, 600)
  if (makeup !== undefined && makeup !== null) clean.makeup = Number(Boolean(makeup))
  if (active !== undefined && active !== null) clean.active = Number(Boolean(active))
  await putRule(key, rules(key), today(), clean)
}

/** Os minutos de cada dia, por sequência. Um dia com qualquer coisa tem ao menos um. */
export function activity() {
  const all = sessions().filter((one) => !one.gone)
  const marks = new Map(everySubject().map((one) => [one.uid, `subject:${one.mark}`]))
  const [decks, books] = [new Map(), new Map()]
  for (const one of subjects()) {
    if (!decks.has(one.deck_id)) decks.set(one.deck_id, marks.get(one.uid))
    if (!books.has(one.notebook_id)) books.set(one.notebook_id, marks.get(one.uid))
  }
  const byTask = new Map(all.filter((one) => one.task_id).map((one) => [one.task_id, one]))
  // Contado pela pessoa, medido pelo foco, cartões contados e cartões revisados.
  const parts = new Map()
  const add = (key, day, place, seconds) => {
    const name = `${day} ${key}`
    if (!parts.has(name)) parts.set(name, [0, 0, 0, 0])
    parts.get(name)[place] += seconds
  }
  const gym = {}
  for (const set of dados.list('gym_set')) gym[localDay(set.done_at)] = 1
  for (const one of all) {
    const day = one.done_at && localDay(one.done_at)
    if (!day) continue
    if (one.kind === 'gym') gym[day] = Math.max(1, one.done_minutes)
    else add(marks.get(one.subject_id) ?? '', day, one.kind === 'cards' ? 2 : 0, Math.max(1, one.done_minutes) * 60)
  }
  const focus = new Map()
  for (const one of dados.list('focus')) {
    if (!one.task_id || !one.ended_at) continue
    const name = `${localDay(one.started_at)} ${one.task_id}`
    focus.set(name, (focus.get(name) ?? 0) + one.elapsed_seconds)
  }
  for (const [name, seconds] of focus) {
    const [day, task] = name.split(' ')
    const [session, found] = [byTask.get(task), dados.find(task)]
    if (found && seconds >= LEAST_FOCUS && (session || dados.find(found.category_id)?.name === CATEGORY)) add(marks.get(session?.subject_id) ?? '', day, 1, seconds)
  }
  for (const one of dados.list('review')) {
    const card = dados.find(one.flashcard_id)
    if (card) add(decks.get(card.deck_id) ?? '', localDay(one.reviewed_at), 3, CARD_SECONDS)
  }
  if (cadernos.studyDays) for (const book of dados.list('notebook')) for (const day of cadernos.studyDays(book.uid)) add(books.get(book.uid) ?? '', day, 0, 0)
  const found = { study: {}, gym }
  for (const [name, [told, focused, cards, reviewed]] of parts) {
    const [day, key] = [name.slice(0, 10), name.slice(11)]
    const minutes = Math.max(1, Math.floor((Math.max(told, focused) + Math.max(cards, reviewed)) / 60))
    found.study[day] = (found.study[day] ?? 0) + minutes
    if (key) (found[key] ??= {})[day] = minutes
  }
  return found
}

/** A geral, uma de cada matéria e a da academia, nesta ordem. Só as ligadas, a menos que se peça `hidden`. */
/** As datas diferentes da academia, para o planejador. */
const gymRows = () => changedDays().map((one) => ({ day: one.day, workout: dados.find(one.workout_id) ? one.workout_id : null, rest: one.rest, makes_up: one.makes_up, dismissed: one.dismissed }))

/** Os treinos que perderam o dia e não foram repostos nem dispensados, cada um com a data dele. */
export function openWorkouts(day = today()) {
  const mine = workouts()
  const usual = Object.fromEntries([0, 1, 2, 3, 4, 5, 6].map((weekday) => [weekday, mine.find((one) => workoutDays(one).includes(weekday))?.uid ?? null]))
  const since = Object.fromEntries(mine.map((one) => [one.uid, localDay(one.created_at)]))
  const trained = Object.fromEntries(Object.keys(activity().gym).map((date) => [date, []]))
  for (const set of dados.list('gym_set')) if (set.workout_id && localDay(set.done_at) >= shift(day, -30)) trained[localDay(set.done_at)].push(set.workout_id)
  const off = Array.from({ length: 35 }, (_, step) => shift(mondayOf(day), step - 14)).filter(paused)
  const all = rules('gym')
  const follows = all.at(-1)?.follows && !weekly().some((one) => one.kind === 'gym')
  return planejador.openWorkouts(day, usual, since, gymRows(), trained, off, follows ? all : [])
}

export function streaks({ hidden = false, day = today() } = {}) {
  const [all, done, studied, breaks] = [rules(), activity(), sessions().filter((one) => !one.gone && one.kind === 'study'), pauses()]
  // Uma semana que ainda não começou pode pedir outros dias, e a regra dela só é guardada quando ela chega.
  const coming = mondayOf(day) > today() ? wantedDays(day) : null
  const wanted = [['study', 'Estudo', ''], ...subjects().map((one) => [`subject:${one.mark}`, one.name, one.color, one.uid]), ['gym', 'Academia', '']]
  return wanted.flatMap(([key, title, color, uid]) => {
    const mine = all.filter((one) => one.streak === key)
    if (!mine.length || (!mine.at(-1).active && !hidden)) return []
    const last = mine.at(-1)
    if (coming?.has(key) && last.follows && last.weekdays !== coming.get(key)) mine.push({ ...last, since: mondayOf(day), weekdays: coming.get(key) })
    const first = mine[0].since > shift(day, -OLDEST) ? mine[0].since : shift(day, -OLDEST)
    const calendar = Array.from({ length: Math.max(0, daysBetween(at(first), at(day))) + 1 }, (_, step) => {
      const date = shift(first, step)
      const weekday = weekdayOf(date)
      return { date, weekday, week: shift(date, -weekday) }
    })
    const ruleOf = (date) => mine.findLast((one) => one.since <= date) ?? mine[0]
    const made = calendar.filter(({ date }) => (done[key]?.[date] ?? 0) >= Math.max(1, ruleOf(date).minutes)).map(({ date }) => date)
    const [excused, extra] = [[], []]
    for (const one of key === 'gym' ? [] : studied) {
      if (uid && one.subject_id !== uid) continue
      if (one.day !== one.planned_day) {
        excused.push(one.planned_day)
        extra.push(one.day)
      } else if (one.done_at && localDay(one.done_at) !== one.day) excused.push(one.day) // Feito depois, e conta lá.
    }
    const moves = key === 'gym' ? planejador.gymMoves(mine.map((one) => ({ ...one, makeup: one.makeup ?? 1 })), gymRows()) : [[], [], []]
    excused.push(...moves[0])
    extra.push(...moves[1])
    const reserved = moves[1].filter((date) => date > day && date <= shift(mondayOf(day), 6)).length
    const off = calendar.map(({ date }) => date).filter((date) => breaks.some((one) => one.first_day <= date && date <= one.last_day))
    const result = planejador.streak(mine.map((one) => ({ ...one, makeup: key === 'gym' ? one.makeup ?? 1 : 0 })), made, [...excused, ...off], extra.filter((date) => !off.includes(date)), calendar, moves[2], reserved)
    return [{ key, title, color, rule: mine.at(-1), ...result }]
  })
}

export const [saveRoutine, answerNo, saveItem, saveItems, removeItem, changeDate, addDate, undoDate, leaveLate, choose, followWorkout] =
  [_saveRoutine, _answerNo, _saveItem, _saveItems, _removeItem, _changeDate, _addDate, _undoDate, _leaveLate, _choose, _followWorkout].map(one)
export const [saveSubject, saveSubjects, removeSubject, rebuild, saveBlock, freeBlock, releaseBlock] =
  [_saveSubject, _saveSubjects, _removeSubject, _rebuild, _saveBlock, _freeBlock, _releaseBlock].map(one)
export const [refresh, move, delay, finish, taskFor, reopen, skip, record, recordGym, addPause, removePause, setStreak] =
  [_refresh, _move, _delay, _finish, _taskFor, _reopen, _skip, _record, _recordGym, _addPause, _removePause, _setStreak].map(one)
/** Os treinos da Academia também mudam os dias da sequência dela. */
export const follow = one(async () => {
  await _syncRules()
  return _refresh()
})
