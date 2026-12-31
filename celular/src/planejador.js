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
export const FREE_NIGHT = [22 * 60, 10 * 60] // Um sono sem hora: nenhum estudo depois da primeira nem antes da segunda.
const MARGIN = 15 // Antes de algo sem hora exata, como um almoço entre 11:30 e 13:00.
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

const mondayOf = (text) => {
  const day = Date.parse(`${text}T00:00Z`) / 86_400_000
  return day - mod(day + 3, 7) // O dia 0 foi uma quinta.
}
/** Se algo de tantas em tantas semanas cai na semana de uma data. Sem data, ele não é da semana comum. */
export function isTurn(item, when) {
  if (item.every <= 1) return true
  if (!when || !item.since) return false
  const weeks = (mondayOf(when) - mondayOf(item.since)) / 7
  return weeks >= 0 && weeks % item.every === 0
}

/** Um sono sem hora. Os dias dele são os da noite, e a pessoa acorda no seguinte. */
export const isFreeNight = (item) => item.kind === 'sleep' && Boolean(item.loose)
const eveOf = (text) => new Date(Date.parse(`${text}T00:00Z`) - 86_400_000).toISOString().slice(0, 10)

/** O que é de toda semana e acontece em um dia da semana, ou em uma data quando `when` traz uma.
 *  O que cai em um dia ou outro fica no mais comum. O que outra coisa cancela não aparece, e o sono de sempre abre
 *  espaço para uma noite sem hora. Essa noite é da véspera, e aqui ela fica onde acaba. */
export function onDay(items, weekday, when) {
  const own = new Map(when ? items.filter((item) => item.day === when && item.replaces).map((item) => [item.replaces, item]) : [])
  const mine = items.filter((item) => {
    const [days, night] = [daysOf(item.weekdays), isFreeNight(item)]
    const usual = days.includes(item.usual) ? [item.usual] : days
    return !item.day && usual.includes(night ? mod(weekday - 1, 7) : weekday) && isTurn(item, night && when ? eveOf(when) : when)
  })
  const held = (item) => !own.has(item.mark) || own.get(item.mark).starts !== own.get(item.mark).ends
  const gone = new Set(mine.filter((item) => item.cancels && held(item)).map((item) => item.cancels))
  const free = mine.some(isFreeNight)
  return mine.filter((item) => !own.has(item.mark) && !gone.has(item.mark) && !(free && item.kind === 'sleep' && !item.loose))
}

/** A rotina da semana comum, ou da semana destas sete datas, cada coisa com os dias que ela tem de verdade.
 *  O que mudou só em uma data fica de fora: isso move os estudos da data, e não os da semana. */
export function inWeek(items, dates = null) {
  const weekly = items.filter((item) => !item.day)
  const days = new Map()
  for (const day of DAYS) for (const item of onDay(weekly, day, dates ? dates[day] : '')) days.set(item.mark, [...(days.get(item.mark) ?? []), isFreeNight(item) ? mod(day - 1, 7) : day])
  return weekly.filter((item) => days.has(item.mark) && item.starts !== item.ends)
    .map((item) => ({ ...item, weekdays: days.get(item.mark).sort((a, b) => a - b).join(','), usual: -1, every: 1, since: '', cancels: '' }))
}

/** O que ocupa o tempo em alguns dias, cada um [posição, dia da semana, data]. Nenhum estudo entra de `before` até `after`.
 *  O que é `loose` acontece em alguma hora entre `from` e `to`, e um sono assim não tem hora nenhuma. */
export function spans(items, days) {
  const found = []
  for (const [place, weekday, when] of days) {
    let slept = false
    for (const item of [...onDay(items, weekday, when), ...items.filter((one) => when && one.day === when)]) {
      const length = mod(item.ends - item.starts, DAY)
      if (item.kind === 'sleep') slept = true
      if (!length) continue
      const from = place * DAY + (item.kind === 'sleep' ? item.ends - length : item.starts)
      const to = from + length
      const exact = !(item.loose && item.kind === 'sleep')
      const start = exact ? from - item.ready - item.going : from
      const end = exact ? to + item.coming : to
      const after = Math.max(end + item.spare, item.closes ? (place + 1) * DAY : -Infinity) // `closes`: nenhum estudo até o fim daquele dia.
      found.push({ start, end, before: start - (item.loose && exact ? MARGIN : 0), after, from, to, mark: item.mark })
    }
    if (!slept) {
      const to = place * DAY + QUIET[1]
      const from = to - mod(QUIET[1] - QUIET[0], DAY)
      found.push({ start: from, end: to, before: from, after: to, from, to, mark: '' })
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

/** O tempo livre de cada dia. Sem `margin`, ele vai até o primeiro minuto em que algo sem hora exata pode acontecer. */
export function weekWindows(items, margin = true) {
  const busy = spans(items, DAYS.map((day) => [day, day, '']))
  return DAYS.map((day) => {
    let windows = [[day * DAY, (day + 1) * DAY]]
    for (const item of busy) for (const turn of [-WEEK, 0, WEEK]) windows = subtract(windows, (margin ? item.before : item.start) + turn, item.after + turn)
    return windows.map(([first, last]) => [first - day * DAY, last - day * DAY])
  })
}

export const around = (weekday, dates) => [-1, 0, 1].map((step) => [step, mod(weekday + step, 7), dates[step + 1]])

/** O tempo livre de uma data, com o que mudou só nela. `dates` são a véspera, o dia e o seguinte. */
export function dateWindows(items, weekday, dates, margin = true) {
  let windows = [[0, DAY]]
  for (const item of spans(items, around(weekday, dates))) windows = subtract(windows, margin ? item.before : item.start, item.after)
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

/** Como `place`, mas um estudo que não cabe inteiro em `windows` pode usar a margem que `close` ainda tem. */
export const findPlace = (windows, close, minutes, shortest, best = 'any', after = 0) =>
  place(windows, minutes, minutes, best, after) ?? place(close, minutes, shortest, best, after)

const sum = (values) => values.reduce((total, value) => total + value, 0)
const size = (subject, routine) => subject.minutes || routine.block_minutes
const wants = (subject, given, minutes) =>
  !subject.weekly_minutes || !given || subject.weekly_minutes - given >= Math.min(SHORTEST, minutes)

/** Os estudos da semana em volta de `kept`, que são os que a pessoa pôs à mão. Com sete `dates`, desde a segunda, é a
 *  semana delas, com o que só acontece de tantas em tantas semanas. */
export function plan(routine, everything, subjects, kept, dates = null) {
  const items = inWeek(everything, dates)
  const active = subjects.filter((item) => item.focus > 0 && daysOf(item.weekdays).length)
  const [windows, close] = [weekWindows(items), weekWindows(items, false)]
  const restDays = daysOf(routine.rest_days)
  const pause = routine.break_minutes
  const budgets = []
  const given = Object.fromEntries(active.map((item) => [item.mark, 0]))
  for (const day of DAYS) {
    let studied = 0
    for (const block of kept) {
      if (block.weekday !== day) continue
      for (const free of [windows, close]) free[day] = subtract(free[day], block.start - pause, block.start + block.minutes + pause)
      if (block.kind !== 'cards') { // Um horário que a pessoa deixou livre também sai do dia.
        studied += block.minutes
        if (block.kind === 'study' && Object.hasOwn(given, block.subject)) given[block.subject] += block.minutes
      }
    }
    const heavy = items.some((item) => isHeavy(item.kind) && !item.day && daysOf(item.weekdays).includes(day))
    const limit = heavy ? routine.busy_max : routine.free_max
    const free = sum(close[day].map(([first, last]) => last - first))
    // O lazer que já tem hora na rotina não é guardado pela segunda vez.
    const leisure = sum(items.filter((item) => item.kind === 'leisure' && daysOf(item.weekdays).includes(day)).map((item) => mod(item.ends - item.starts, DAY)))
    let room = free - Math.max(0, routine.leisure_minutes - leisure)
    if (!studied) room = Math.max(room, Math.min(free, routine.block_minutes)) // Um dia com pouco tempo ainda tem um estudo.
    const budget = Math.min(limit - studied, room)
    budgets.push(restDays.includes(day) ? 0 : Math.max(0, budget))
  }
  const targets = targetsOf(active, sum(budgets) + sum(Object.values(given)))

  // Um estudo de cada vez, sempre no dia que tem menos, para nenhum dia encher enquanto outro está vazio.
  const [found, closed, made] = [[], new Set(), DAYS.map(() => 0)]
  const studies = DAYS.map((day) => kept.filter((block) => block.weekday === day && block.kind === 'study').map((block) => block.subject))
  const openDays = (item) => (!wants(item, given[item.mark], size(item, routine)) ? [] : daysOf(item.weekdays).filter((day) =>
    budgets[day] > 0 && !closed.has(`${day} ${item.mark}`) && (studies[day].includes(item.mark) || new Set(studies[day]).size < routine.per_day)))
  for (;;) {
    const choices = active.filter((item) => openDays(item).length)
    if (!choices.length) break
    const chosen = choices.reduce((best, item) => (before(item, best, given, targets) ? item : best))
    const { mark } = chosen
    const mine = DAYS.filter((one) => studies[one].includes(mark))
    const gap = (one) => Math.min(7, ...mine.map((other) => Math.min(mod(one - other, 7), mod(other - one, 7))))
    const [day] = openDays(chosen).sort((a, b) => studies[a].length - studies[b].length || gap(b) - gap(a) || a - b)
    const usual = size(chosen, routine)
    const shortest = Math.min(SHORTEST, usual)
    // Do segundo em diante, uma sobra de tempo não vale outro estudo: outro dia pode ter um inteiro.
    const least = studies[day].length ? Math.max(shortest, Math.floor((usual * 3) / 4)) : shortest
    let wanted = Math.min(usual, budgets[day])
    const enough = wanted >= least
    if (chosen.weekly_minutes) wanted = Math.min(wanted, Math.max(shortest, chosen.weekly_minutes - given[mark]))
    const spot = enough ? findPlace(windows[day], close[day], wanted, Math.min(least, wanted), routine.best_time) : null
    if (!spot) {
      closed.add(`${day} ${mark}`)
      continue
    }
    const [start, minutes] = spot
    made[day] += 1
    const after = made[day] % IN_A_ROW === 0 ? Math.max(pause, LONG_BREAK) : pause
    for (const free of [windows, close]) free[day] = subtract(free[day], start - pause, start + minutes + after)
    found.push({ weekday: day, start, minutes, subject: mark, kind: 'study' })
    studies[day].push(mark)
    given[mark] += minutes
    budgets[day] -= minutes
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
function before(one, other, given, targets) {
  const mine = given[one.mark] * targets[other.mark]
  const theirs = given[other.mark] * targets[one.mark]
  if (mine !== theirs) return mine < theirs
  const order = (item) => [daysOf(item.weekdays).length, -item.focus, item.position]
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

/** Os blocos da semana de sete datas, quando a rotina dela não é a comum. Nulo quando é.
 *  O que a pessoa pôs à mão fica, a menos que algo desta semana esteja no lugar. */
export function weekOf(routine, items, subjects, blocks, last, dates) {
  const [usual, here] = [inWeek(items), inWeek(items, dates)]
  if (JSON.stringify(usual) === JSON.stringify(here)) return null
  const [before, now] = [weekWindows(usual, false), weekWindows(here, false)]
  const fits = (block, windows) => windows[block.weekday].some(([from, to]) => from <= block.start && block.start + block.minutes <= to)
  const kept = blocks.filter((block) => block.fixed && (block.kind === 'free' || fits(block, now) || !fits(block, before)))
  return [...kept, ...settle(blocks.filter((block) => !block.fixed), plan(routine, here, subjects, kept), last)]
}

// Os treinos em outras datas

export const WINDOW = 6 // Quantos dias um treino perdido espera. No seguinte, o mesmo dia da semana chega de novo.
const shiftText = (day, days) => new Date(Date.parse(`${day}T00:00Z`) + days * 86_400_000).toISOString().slice(0, 10)
const weekdayOf = (day) => Date.parse(`${day}T00:00Z`) / 86_400_000 - mondayOf(day)
const ruleAt = (rules, day) => rules.findLast((one) => one.since <= day) ?? rules[0]

/** O que as datas diferentes mudam na sequência: os dias dispensados, os que entram no lugar e as faltas que ninguém vai cobrir.
 *  Um treino levado para um dia livre da mesma semana passa a ser pedido lá. Quando ele toma o lugar de outro, a dívida é
 *  desse outro, até um dia livre ou um treino dispensado. A quantidade de dias pedidos nunca cresce. */
export function gymMoves(rules, rows) {
  const [excused, extra, waived] = [new Set(rows.filter((one) => one.rest).map((one) => one.day)), new Set(), new Set()]
  const dismissed = new Set(rows.filter((one) => one.dismissed).map((one) => one.day))
  const goes = new Map(rows.filter((one) => one.makes_up && one.workout).map((one) => [one.makes_up, one.day]))
  const receives = new Set(goes.values())
  for (const origin of goes.keys()) {
    let place = origin
    // Uma semana não tem corrente maior.
    for (let step = 0; step < 7 && goes.has(place) && mondayOf(goes.get(place)) === mondayOf(origin); step += 1) place = goes.get(place)
    const rule = ruleAt(rules, place)
    if (receives.has(origin) || !rule.makeup) continue
    if (place !== origin && !daysOf(rule.weekdays).includes(weekdayOf(place))) {
      excused.add(origin)
      extra.add(place)
    } else if (dismissed.has(place)) waived.add(origin)
  }
  for (const day of dismissed) if (!receives.has(day) && !goes.has(day)) waived.add(day)
  return [excused, extra, waived].map((days) => [...days].sort())
}

/** Os treinos sem dia: perdidos nos últimos dias, ou que cederam a data a outro. Cada um com a data dele.
 *  `usual` é por dia da semana, `since` diz desde quando cada treino existe, e `trained` traz os treinos das séries de cada
 *  data. `rules` só vem quando a sequência segue os treinos, para saber os dias que eles tinham antes de uma mudança. */
export function openWorkouts(today, usual, since, rows, trained, off, rules) {
  const [first, last] = [shiftText(today, -WINDOW), shiftText(today, 6 - weekdayOf(today))]
  const swaps = new Map(rows.filter((one) => one.rest || one.workout).map((one) => [one.day, one]))
  const dismissed = new Set(rows.filter((one) => one.dismissed).map((one) => one.day))
  const moved = [...swaps.values()].filter((one) => one.makes_up && one.day >= first)
  const placed = new Set(moved.filter((one) => one.day >= today || one.day in trained).map((one) => one.makes_up))
  const plan = (day) => {
    const weekday = weekdayOf(day)
    const found = usual[weekday] ?? null
    if (found === null || day < (since[found] ?? '')) return null
    if (rules.length && day < today && (day < rules[0].since || !daysOf(ruleAt(rules, day).weekdays).includes(weekday))) return null
    return found
  }
  const current = (day) => (swaps.has(day) ? (swaps.get(day).rest ? null : swaps.get(day).workout) : plan(day))
  const days = new Set([...Array.from({ length: 14 }, (_, step) => shiftText(first, step)).filter((day) => day <= last),
    ...[...swaps.keys()].filter((day) => day >= first), ...moved.map((one) => one.makes_up)])
  const free = new Map(Object.keys(trained).sort().filter((day) => first <= day && day <= today && current(day) === null).map((day) => [day, trained[day]]))
  const found = []
  for (const day of [...days].sort()) {
    if (placed.has(day) || dismissed.has(day) || off.includes(day)) continue
    const [own, now] = [plan(day), current(day)]
    let lost = null
    if (swaps.has(day) && own !== null && own !== now) lost = (trained[day] ?? []).includes(own) ? null : own
    else if (swaps.get(day)?.makes_up) continue // Quem conta é a data de onde ele veio.
    else if (day < today && !(day in trained)) lost = now
    if (lost === null) continue
    // Feito em um dia sem treino, ele não falta mais.
    const done = [...free.keys()].find((other) => free.get(other).includes(lost) && shiftText(day, -WINDOW) <= other && other <= shiftText(day, WINDOW))
    if (done) free.delete(done)
    else found.push([day, lost])
  }
  return found
}

/** Quantos dias seguidos. Um dia que a regra não pede nunca quebra, e estudar nele também conta.
 *  Com `makeup`, o que foi feito em um dia não pedido cobre uma falta da mesma semana, antes ou depois dela. */
export function streak(rules, done, excused, extra, calendar, waived = [], reserved = 0) {
  let [count, best, index, state, left, owed] = [0, 0, 0, 'free', 0, 0]
  const [misses, spare, recent] = [{}, {}, []]
  const [doneDays, excusedDays, extraDays] = [new Set(done), new Set(excused), new Set(extra)]
  const asked = calendar.map((day) => {
    while (rules[index + 1] && rules[index + 1].since <= day.date) index += 1
    const rule = rules[index]
    const planned = (daysOf(rule.weekdays).includes(day.weekday) && !excusedDays.has(day.date)) || extraDays.has(day.date)
    if (doneDays.has(day.date) && !planned && rule.makeup) spare[day.week] = (spare[day.week] ?? 0) + 1
    return [rule, planned]
  })
  // Os dias desta semana, de hoje em diante, que ainda podem cobrir uma falta.
  const now = calendar.at(-1)
  let room = 0
  if (now) {
    const [rule, planned] = asked.at(-1)
    room = DAYS.filter((day) => day > now.weekday && !daysOf(rule.weekdays).includes(day)).length + Number(!planned && !doneDays.has(now.date)) - reserved
  }
  calendar.forEach((day, position) => {
    const [rule, planned] = asked[position]
    const missed = misses[day.week] ?? 0
    if (doneDays.has(day.date)) {
      count += 1
      state = 'done'
    } else if (!planned) state = 'free'
    else if (position === calendar.length - 1) state = 'due'
    else if (count && rule.makeup && spare[day.week]) {
      spare[day.week] -= 1
      state = 'made'
    } else if (count && rule.makeup && day.week === now.week && owed < room && !waived.includes(day.date)) {
      owed += 1
      state = 'owed'
    } else if (count && missed < rule.grace) {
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
  if (owed && owed === room && state === 'free') state = recent.at(-1).state = 'due' // A última chance de cobrir a falta.
  return { count, best, today: state, recent: recent.slice(-14), grace: left, owed }
}

/** O lugar livre mais perto de uma hora, para o que não muda de tamanho. */
export function nearest(windows, start, minutes, after = 0) {
  const spots = windows.filter(([first, last]) => Math.max(first, after) + minutes <= last).map(([first, last]) => Math.max(first, after, Math.min(start, last - minutes)))
  return spots.sort((a, b) => Math.abs(a - start) - Math.abs(b - start) || a - b)[0] ?? null
}
