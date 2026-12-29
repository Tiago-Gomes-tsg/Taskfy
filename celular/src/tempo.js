// Datas e regras iguais às do Taskfy de PC (time_utils.py e recurrence.py).
const WEEKDAYS = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado']
const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
const two = (number) => String(number).padStart(2, '0')

/** Data local com fuso, como o PC grava. */
export function localIso(date) {
  const offset = -date.getTimezoneOffset()
  const sign = offset < 0 ? '-' : '+'
  const zone = `${sign}${two(Math.floor(Math.abs(offset) / 60))}:${two(Math.abs(offset) % 60)}`
  return `${dayKey(date)}T${two(date.getHours())}:${two(date.getMinutes())}:${two(date.getSeconds())}${zone}`
}

export const dayKey = (date) =>
  `${String(date.getFullYear()).padStart(4, '0')}-${two(date.getMonth() + 1)}-${two(date.getDate())}`
export const addDays = (date, days) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + days)
export const endOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate(), 23, 59)
export const daysBetween = (from, to) =>
  Math.round((Date.UTC(to.getFullYear(), to.getMonth(), to.getDate()) -
    Date.UTC(from.getFullYear(), from.getMonth(), from.getDate())) / 86400000)

export function parse(value) {
  const date = value ? new Date(value) : null
  return date && !Number.isNaN(date.getTime()) ? date : null
}

export function formatDay(date, today = new Date()) {
  const delta = daysBetween(today, date)
  if (delta === 0) return 'hoje'
  if (delta === 1) return 'amanhã'
  if (delta === -1) return 'ontem'
  if (delta > 1 && delta < 7) return WEEKDAYS[date.getDay()]
  const text = `${date.getDate()} ${MONTHS[date.getMonth()]}`
  return date.getFullYear() === today.getFullYear() ? text : `${text} ${date.getFullYear()}`
}

export function formatMoment(value, today = new Date()) {
  const date = parse(value)
  if (!date) return ''
  const wholeDay = date.getHours() === 23 && date.getMinutes() === 59
  return wholeDay ? formatDay(date, today) : `${formatDay(date, today)}, ${two(date.getHours())}:${two(date.getMinutes())}`
}

/** Quando fazer uma tarefa. A que vale o dia inteiro e tem hora para começar é nessa hora, como when_of no PC.
 *  As listas mostram este momento e ficam na ordem dele. */
export function whenOf(task) {
  const due = parse(task.due_datetime || task.end_datetime)
  const begin = parse(task.start_datetime)
  const whole = due && due.getHours() === 23 && due.getMinutes() === 59
  return whole && begin && dayKey(begin) === dayKey(due) ? begin : due
}
export const formatDue = (task, today = new Date()) => formatMoment(whenOf(task), today)

export function formatDuration(seconds) {
  const minutes = Math.floor(Math.max(0, seconds) / 60)
  const hours = Math.floor(minutes / 60)
  if (hours && minutes % 60) return `${hours}h ${minutes % 60}min`
  return hours ? `${hours}h` : `${minutes}min`
}

export const RECURRENCE = {
  diaria: 'Todo dia',
  dias_uteis: 'Dias úteis',
  semanal: 'Toda semana',
  quinzenal: 'A cada 2 semanas',
  mensal: 'Todo mês',
  anual: 'Todo ano',
}

function advance(base, rule, step) {
  const at = (year, month, day) =>
    new Date(year, month, day, base.getHours(), base.getMinutes(), base.getSeconds())
  const [year, month, day] = [base.getFullYear(), base.getMonth(), base.getDate()]
  const days = { diaria: 1, dias_uteis: 1, semanal: 7, quinzenal: 14 }[rule]
  if (days) return at(year, month, day + days * step)
  const months = month + (rule === 'mensal' ? step : 12 * step)
  const lastDay = new Date(year, months + 1, 0).getDate()
  return at(year, months, Math.min(day, lastDay))
}

export function nextOccurrence(due, rule, now) {
  if (!Object.hasOwn(RECURRENCE, rule)) return null
  for (let step = 1; ; step += 1) {
    const candidate = advance(due, rule, step)
    if (Number.isNaN(candidate.getTime())) return null
    const weekend = rule === 'dias_uteis' && [0, 6].includes(candidate.getDay())
    if (candidate > now && candidate > due && !weekend) return candidate
  }
}
