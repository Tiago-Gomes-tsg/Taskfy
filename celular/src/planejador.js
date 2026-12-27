// Como a semana de estudo nasce da rotina. As mesmas contas de taskfy/core/planner.py: mude nos dois.
// Aqui só há números inteiros, sem banco, relógio ou IA. As horas são minutos do dia, e 0 é segunda-feira.
import DATA from '../../taskfy/resources/cronograma.json' with { type: 'json' }

export { DATA }
export const KINDS = Object.fromEntries(DATA.kinds.map((item) => [item.key, item]))
export const DAY = 1440
const WEEK = 7 * DAY
const SHORTEST = 25
const LONG_BREAK = 30
const IN_A_ROW = 3
const MOST_LIGHT = 2
const QUIET = [22 * 60, 8 * 60]
const BANDS = {
  any: [[300, DAY], [0, 300]],
  morning: [[300, 720], [720, 1080], [1080, DAY], [0, 300]],
  afternoon: [[720, 1080], [1080, DAY], [300, 720], [0, 300]],
  night: [[1080, DAY], [720, 1080], [300, 720], [0, 300]],
}
const mod = (value, size) => ((value % size) + size) % size
const up = (value) => Math.ceil(value / 5) * 5
const DAYS = [0, 1, 2, 3, 4, 5, 6]

export const daysOf = (text) => [...new Set(String(text).split(',').filter((day) => /^[0-6]$/.test(day)).map(Number))].sort((a, b) => a - b)
export const clock = (minutes) => [Math.floor(minutes / 60) % 24, minutes % 60].map((part) => String(part).padStart(2, '0')).join(':')
export const isHeavy = (kind) => Boolean(KINDS[kind]?.heavy)

/** O que ocupa o tempo em alguns dias, cada um [posição, dia da semana, data]. */
export function spans(items, days) {
  const found = []
  for (const [place, weekday, date] of days) {
    const changed = new Set(date ? items.filter((item) => item.day === date && item.replaces).map((item) => item.replaces) : [])
    let slept = false
    for (const item of items) {
      if (item.day ? item.day !== date : !daysOf(item.weekdays).includes(weekday) || changed.has(item.mark)) continue
      const length = mod(item.ends - item.starts, DAY)
      if (item.kind === 'sleep') slept = true
      if (!length) continue
      const from = place * DAY + (item.kind === 'sleep' ? item.ends - length : item.starts)
      const to = from + length
      found.push({ start: from - item.ready - item.going, end: to + item.coming, from, to, mark: item.mark })
    }
    if (!slept) {
      const to = place * DAY + QUIET[1]
      const from = to - mod(QUIET[1] - QUIET[0], DAY)
      found.push({ start: from, end: to, from, to, mark: '' })
    }
  }
  return found
}

export function subtract(windows, start, end) {
  const left = []
  for (const [first, last] of windows) {
    if (end <= first || start >= last) {
      left.push([first, last])
      continue
    }
    if (first < start) left.push([first, start])
    if (end < last) left.push([end, last])
  }
  return left
}

export function weekWindows(items) {
  const busy = spans(items, DAYS.map((day) => [day, day, '']))
  return DAYS.map((day) => {
    let windows = [[day * DAY, (day + 1) * DAY]]
    for (const item of busy) for (const turn of [-WEEK, 0, WEEK]) windows = subtract(windows, item.start + turn, item.end + turn)
    return windows.map(([first, last]) => [first - day * DAY, last - day * DAY])
  })
}

export const around = (weekday, dates) => [-1, 0, 1].map((step) => [step, mod(weekday + step, 7), dates[step + 1]])

/** O tempo livre de uma data, com o que mudou só nela. `dates` são a véspera, o dia e o seguinte. */
export function dateWindows(items, weekday, dates) {
  let windows = [[0, DAY]]
  for (const item of spans(items, around(weekday, dates))) windows = subtract(windows, item.start, item.end)
  return windows
}

/** Onde um estudo cabe, como [início, minutos]. Ele só encolhe quando não há lugar para ele inteiro. */
export function place(windows, minutes, shortest, best = 'any', after = 0) {
  for (const whole of [true, false]) {
    for (const [firstOfBand, lastOfBand] of BANDS[best] ?? BANDS.any) {
      for (const [first, last] of windows) {
        const start = up(Math.max(first, firstOfBand, after))
        const room = Math.floor((Math.min(last, lastOfBand) - start) / 5) * 5
        if (room >= minutes) return [start, minutes]
        if (!whole && room >= shortest) return [start, room]
      }
    }
  }
  return null
}

const sum = (values) => values.reduce((total, value) => total + value, 0)
const size = (subject, routine) => subject.minutes || routine.block_minutes
const wants = (subject, given, minutes) =>
  !subject.weekly_minutes || !given || subject.weekly_minutes - given >= Math.min(SHORTEST, minutes)

/** Os estudos da semana em volta de `kept`, que são os que a pessoa pôs à mão. */
export function plan(routine, items, subjects, kept) {
  const active = subjects.filter((item) => item.focus > 0 && daysOf(item.weekdays).length)
  const windows = weekWindows(items)
  const restDays = daysOf(routine.rest_days)
  const pause = routine.break_minutes
  const budgets = []
  const given = Object.fromEntries(active.map((item) => [item.mark, 0]))
  for (const day of DAYS) {
    let studied = 0
    for (const block of kept) {
      if (block.weekday !== day) continue
      windows[day] = subtract(windows[day], block.start - pause, block.start + block.minutes + pause)
      if (block.kind !== 'cards') { // Um horário que a pessoa deixou livre também sai do dia.
        studied += block.minutes
        if (block.kind === 'study' && Object.hasOwn(given, block.subject)) given[block.subject] += block.minutes
      }
    }
    const heavy = items.some((item) => isHeavy(item.kind) && !item.day && daysOf(item.weekdays).includes(day))
    const limit = heavy ? routine.busy_max : routine.free_max
    const free = sum(windows[day].map(([first, last]) => last - first))
    const budget = Math.min(limit - studied, free - routine.leisure_minutes)
    budgets.push(restDays.includes(day) ? 0 : Math.max(0, budget))
  }
  const targets = targetsOf(active, sum(budgets) + sum(Object.values(given)))

  const found = []
  for (const day of DAYS) {
    const today = new Set(kept.filter((block) => block.weekday === day && block.kind === 'study').map((block) => block.subject))
    let [previous, count, budget] = ['', 0, budgets[day]]
    while (budget > 0) {
      const choices = active.filter((item) =>
        daysOf(item.weekdays).includes(day) && (today.has(item.mark) || today.size < routine.per_day) &&
        wants(item, given[item.mark], size(item, routine)))
      if (!choices.length) break
      const chosen = choices.reduce((best, item) => (before(item, best, given, targets, previous) ? item : best))
      const usual = size(chosen, routine)
      const shortest = Math.min(SHORTEST, usual)
      let wanted = Math.min(usual, budget)
      if (chosen.weekly_minutes) wanted = Math.min(wanted, Math.max(shortest, chosen.weekly_minutes - given[chosen.mark]))
      const spot = wanted >= shortest ? place(windows[day], wanted, shortest, routine.best_time) : null
      if (!spot) break
      const [start, minutes] = spot
      count += 1
      const after = count % IN_A_ROW === 0 ? Math.max(pause, LONG_BREAK) : pause
      windows[day] = subtract(windows[day], start - pause, start + minutes + after)
      found.push({ weekday: day, start, minutes, subject: chosen.mark, kind: 'study' })
      given[chosen.mark] += minutes
      today.add(chosen.mark)
      previous = chosen.mark
      budget -= minutes
    }
  }
  found.push(...light(routine, items, active, kept, restDays))
  return found.sort((a, b) => a.weekday - b.weekday || a.start - b.start)
}

function targetsOf(active, capacity) {
  const left = Math.max(0, capacity - sum(active.map((item) => item.weekly_minutes)))
  const weights = sum(active.filter((item) => !item.weekly_minutes).map((item) => item.focus))
  return Object.fromEntries(active.map((item) =>
    [item.mark, Math.max(1, item.weekly_minutes || Math.floor((left * item.focus) / weights))]))
}

/** Quem está mais longe do que devia ter vai primeiro. */
function before(one, other, given, targets, previous) {
  const mine = given[one.mark] * targets[other.mark]
  const theirs = given[other.mark] * targets[one.mark]
  if (mine !== theirs) return mine < theirs
  const order = (item) => [daysOf(item.weekdays).length, -item.focus, Number(item.mark === previous), item.position]
  const [first, second] = [order(one), order(other)]
  const different = first.findIndex((value, index) => value !== second[index])
  return different >= 0 && first[different] < second[different]
}

/** Alguns cartões no meio de uma refeição ou no caminho, nunca em dia de descanso. */
function light(routine, items, active, kept, restDays) {
  const minutes = routine.light_minutes
  const spots = []
  for (const item of items) {
    if (item.day || item.kind === 'sleep') continue
    const length = mod(item.ends - item.starts, DAY)
    for (const day of daysOf(item.weekdays)) {
      if (item.light && length >= minutes + 10) spots.push([day * DAY + item.starts + Math.floor((length - minutes) / 10) * 5, minutes])
      if (item.travel_light && item.going >= 10) spots.push([up(day * DAY + item.starts - item.going), Math.min(minutes, item.going)])
    }
  }
  for (const spot of spots) spot[0] = mod(spot[0], WEEK)
  spots.sort((a, b) => a[0] - b[0] || a[1] - b[1])
  const given = Object.fromEntries(active.map((item) => [item.mark, 0]))
  const found = []
  for (const day of DAYS) {
    if (restDays.includes(day)) continue
    let already = kept.filter((block) => block.weekday === day && block.kind === 'cards').length
    const choices = active.filter((item) => daysOf(item.weekdays).includes(day))
    for (const [start, length] of spots) {
      if (Math.floor(start / DAY) !== day || already >= MOST_LIGHT || !choices.length) continue
      const chosen = choices.reduce((best, item) => (given[item.mark] * best.focus < given[best.mark] * item.focus ? item : best))
      given[chosen.mark] += 1
      already += 1
      found.push({ weekday: day, start: start % DAY, minutes: length, subject: chosen.mark, kind: 'cards' })
    }
  }
  return found
}

/** Dá à semana nova as marcas da antiga, para o que não mudou continuar sendo o mesmo bloco. */
export function settle(old, fresh, last) {
  const number = (block) => Number(block.mark.slice(1))
  const waiting = [...old].sort((a, b) => Number(Boolean(a.gone)) - Number(Boolean(b.gone)) || number(a) - number(b))
  const settled = fresh.map(() => null)
  for (const names of [['weekday', 'start', 'subject', 'kind'], ['weekday', 'subject', 'kind'], ['subject', 'kind'], []]) {
    fresh.forEach((block, index) => {
      if (settled[index]) return
      const here = waiting.findIndex((item) => !(names.length && item.gone) && names.every((name) => item[name] === block[name]))
      if (here >= 0) settled[index] = { ...block, mark: waiting.splice(here, 1)[0].mark }
    })
  }
  return settled.map((block, index) => block ?? { ...fresh[index], mark: `a${(last += 1)}` })
}

/** Quantos dias seguidos. Um dia que a regra não pede nunca quebra, e estudar nele também conta. */
export function streak(rules, done, excused, extra, calendar) {
  let [count, best, index, state, left] = [0, 0, 0, 'free', 0]
  const misses = {}
  const recent = []
  const [doneDays, excusedDays, extraDays] = [new Set(done), new Set(excused), new Set(extra)]
  calendar.forEach((day, position) => {
    while (rules[index + 1] && rules[index + 1].since <= day.date) index += 1
    const rule = rules[index]
    const planned = (daysOf(rule.weekdays).includes(day.weekday) && !excusedDays.has(day.date)) || extraDays.has(day.date)
    const missed = misses[day.week] ?? 0
    if (doneDays.has(day.date)) {
      count += 1
      state = 'done'
    } else if (!planned) state = 'free'
    else if (position === calendar.length - 1) state = 'due'
    else if (count && missed < rule.grace) {
      misses[day.week] = missed + 1
      state = 'saved'
    } else {
      count = 0
      state = 'missed'
    }
    best = Math.max(best, count)
    left = Math.max(0, rule.grace - (misses[day.week] ?? 0))
    recent.push({ date: day.date, state })
  })
  return { count, best, today: state, recent: recent.slice(-14), grace: left }
}
