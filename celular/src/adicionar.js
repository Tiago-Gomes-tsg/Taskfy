// "Pagar luz amanhã 18h #casa !alta" vira uma tarefa. Segue taskfy/core/quick_add.py.
import { addDays, daysBetween, endOfDay } from './tempo.js'

const NAMES = ['segunda', 'terca', 'quarta', 'quinta', 'sexta', 'sabado', 'domingo']
const DAY = `(${NAMES.join('|')})(?:[- ]feira)?`
const RULES = [
  [/\b(?:todo dia util|(?:nos )?dias uteis)\b/, 'dias_uteis'],
  [/\b(?:todo dia|todos os dias|diariamente)\b/, 'diaria'],
  [/\b(?:toda semana|semanalmente)\b/, 'semanal'],
  [/\b(?:a cada 2 semanas|quinzenalmente)\b/, 'quinzenal'],
  [/\b(?:todo mes|mensalmente)\b/, 'mensal'],
  [/\b(?:todo ano|anualmente)\b/, 'anual'],
]

export const fold = (text) =>
  String(text).normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()

const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

class Source {
  constructor(text) {
    this.raw = text.normalize('NFC')
    // Os índices dos dois textos precisam ser iguais.
    this.folded = this.raw.split('').map((char) => (fold(char).length === 1 ? fold(char) : char)).join('')
  }

  take(pattern) {
    const match = new RegExp(pattern).exec(this.folded)
    if (match) {
      const blank = (text) =>
        text.slice(0, match.index) + ' '.repeat(match[0].length) + text.slice(match.index + match[0].length)
      this.raw = blank(this.raw)
      this.folded = blank(this.folded)
    }
    return match
  }

  rest() {
    return this.raw.replace(/\s+/g, ' ').replace(/^[ ,;-]+|[ ,;-]+$/g, '')
  }
}

/** usual é o dia de quem não disse nenhum, como o escolhido no Calendário. */
export function parseTask(text, { categories = [], priorities = [], now = new Date(), usual = null } = {}) {
  const source = new Source(text)
  const category = takeNamed(source, '#', categories)
  const priority = takeNamed(source, '!', priorities)
  let rule = null
  let ruleDay = null
  const every = source.take(`\\btod[ao]s? (?:as |os )?${DAY}s?\\b`)
  if (every) {
    rule = 'semanal'
    ruleDay = NAMES.indexOf(every[1])
  } else {
    rule = RULES.find(([pattern]) => source.take(pattern))?.[1] ?? null
  }

  let day = takeDay(source, now)
  if (!day && ruleDay !== null) day = nextWeekday(now, ruleDay, true)
  day ??= usual
  const time = takeTime(source)
  const minutes = takeDuration(source)
  let due = null
  if (time) {
    const base = day ?? now
    const at = (days) => new Date(base.getFullYear(), base.getMonth(), base.getDate() + days, ...time)
    due = at(0)
    if (!day && due <= now) due = at(1)
    else if (ruleDay !== null && due <= now) due = at(7)
  } else if (day) {
    due = endOfDay(day)
  } else if (rule) {
    due = endOfDay(now)
  }
  return { title: source.rest(), due, rule, minutes, category, priority }
}

function takeNamed(source, marker, items) {
  for (const [, term] of source.folded.matchAll(new RegExp(`(?:^|(?<=\\s))${escape(marker)}([\\w-]+)`, 'g'))) {
    const names = items.map((item) => [fold(item.name).replaceAll(' ', '-'), item])
    const found = names.find(([name]) => name === term) ?? names.find(([name]) => name.startsWith(term))
    if (found) {
      source.take(`(?:^|(?<=\\s))${escape(marker + term)}(?![\\w-])`)
      return found[1]
    }
  }
  return null
}

function takeDay(source, today) {
  if (source.take(/\bdepois de amanha\b/)) return addDays(today, 2)
  if (source.take(/\bamanha\b/)) return addDays(today, 1)
  if (source.take(/\bhoje\b/)) return addDays(today, 0)
  const ahead = source.take(/\b(?:em|daqui a) (\d{1,3}) (dias?|semanas?)\b/)
  if (ahead) return addDays(today, Number(ahead[1]) * (ahead[2].startsWith('semana') ? 7 : 1))
  for (const match of source.folded.matchAll(/(?<![\d/])(\d{1,2})\/(\d{1,2})(?:\/(\d{4}|\d{2}))?(?![\d/])/g)) {
    const found = calendarDay(match, today)
    if (found) {
      source.take(`\\b(?:no dia |dia |em )?(?<![\\d/])${escape(match[0])}(?![\\d/])`)
      return found
    }
  }
  const named = source.take(
    `\\b(?:(?:na|no|nesta|neste|proxim[ao]) ${DAY}\\b|${DAY.replace('(?:[- ]feira)?', '[- ]feira')}\\b` +
      `|${DAY}(?=\\s*$|\\s+(?:as |a |ate )?\\d{1,2}(?:h|:)|\\s+[#!]))`,
  )
  return named ? nextWeekday(today, NAMES.indexOf(named.slice(1).find(Boolean)), false) : null
}

function calendarDay([, dayText, monthText, yearText], today) {
  const [day, month] = [Number(dayText), Number(monthText) - 1]
  const make = (year) => {
    const date = new Date(year, month, day)
    return date.getMonth() === month && date.getDate() === day ? date : null
  }
  if (yearText) return make(Number(yearText) + (yearText.length === 2 ? 2000 : 0))
  const candidate = make(today.getFullYear())
  return candidate && daysBetween(today, candidate) < 0 ? make(today.getFullYear() + 1) : candidate
}

function nextWeekday(today, weekday, allowToday) {
  const delta = (weekday - ((today.getDay() + 6) % 7) + 7) % 7
  return addDays(today, delta || allowToday ? delta : 7)
}

function takeTime(source) {
  for (const pattern of [
    /\b(?:as|a|ate as|ate) ([01]?\d|2[0-3])(?:h([0-5]\d)?|:([0-5]\d))(?!\w)/,
    /(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])/,
    /(?<![\d:])(0?[5-9]|1\d|2[0-3])h([0-5]\d)?(?!\w)/,
  ]) {
    const match = source.take(pattern)
    if (match) return [Number(match[1]), Number(match[2] ?? match[3] ?? 0)]
  }
  return null
}

function takeDuration(source) {
  const minutes = source.take(/\b(?:por )?(\d{1,3}) ?(?:min|minutos)\b/)
  if (minutes) return Number(minutes[1]) || null
  const hours = source.take(/\b(?:por )?([1-4])h(\d{2})?\b/)
  return hours ? Number(hours[1]) * 60 + Number(hours[2] ?? 0) : null
}
