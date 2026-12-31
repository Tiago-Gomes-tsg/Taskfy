// O que foi treinado, e como o corpo mudou, em um dia, semana, mês ou ano.
// As mesmas regras de taskfy/core/services/gym_report.py: mude nos dois.
import * as academia from './academia.js'
import { numberText } from './conquistas.js'
import * as corpo from './corpo.js'
import * as dados from './dados.js'
import { addDays, dayKey, parse } from './tempo.js'

export const KINDS = [['day', 'Dia'], ['week', 'Semana'], ['month', 'Mês'], ['year', 'Ano']]
const BEFORE = { day: 'o dia anterior', week: 'a semana anterior', month: 'o mês anterior', year: 'o ano anterior' }
const WEEK = ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom']
const DAY = ['segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo']
const MONTHS = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro']

const at = (day) => new Date(`${day}T12:00`) // Ao meio-dia, a mudança de horário não troca o dia.
const shift = (day, count) => dayKey(addDays(at(day), count))
const weekday = (day) => (at(day).getDay() + 6) % 7
const distance = (from, to) => Math.round((at(to) - at(from)) / 86_400_000)
const inOrder = (one, other) => (one < other ? -1 : one > other ? 1 : 0)

/** A primeira e a última data. A semana vai de segunda a domingo. */
export function period(kind, day) {
  if (kind === 'week') { const start = shift(day, -weekday(day)); return [start, shift(start, 6)] }
  if (kind === 'month') { const start = `${day.slice(0, 7)}-01`; return [start, shift(`${shift(start, 31).slice(0, 7)}-01`, -1)] }
  if (kind === 'year') return [`${day.slice(0, 4)}-01-01`, `${day.slice(0, 4)}-12-31`]
  return [day, day]
}

/** Uma data do período seguinte, ou do anterior. */
export function beside(kind, day, step) {
  const [start, end] = period(kind, day)
  return step > 0 ? shift(end, 1) : shift(start, -1)
}

export function periodTitle(kind, day) {
  const [start, end] = period(kind, day)
  if (kind === 'week') return `${corpo.dayText(start)} a ${corpo.dayText(end)}`
  if (kind === 'month') return `${MONTHS[Number(start.slice(5, 7)) - 1]} de ${Number(start.slice(0, 4))}`
  if (kind === 'year') return String(Number(start.slice(0, 4)))
  return `${DAY[weekday(start)]}, ${corpo.dayText(start)}`
}

/** O período de um tipo que tem a data dentro dele. */
export function report(kind, day = dayKey(new Date())) {
  const today = dayKey(new Date())
  const [start, end] = period(kind, day)
  const previous = period(kind, shift(start, -1))
  // O período não acabou, então o anterior é contado até o mesmo ponto.
  const partial = (start <= today && today < end) || start === today
  const point = partial ? shift(previous[0], distance(start, today)) : previous[1]
  const stop = point < previous[1] ? point : previous[1]
  const byDay = Map.groupBy(academia.sets(), (item) => dayKey(parse(item.done_at)))
  const between = (from, to) => new Map([...byDay].filter(([when]) => when >= from && when <= to))
  const inside = between(start, end)
  const done = [...inside.values()].flat()
  const works = [...Map.groupBy(done, (item) => item.exercise_id)].map(([uid, sets]) => ({
    name: dados.find(uid).name, muscle: dados.find(uid).muscle, sets: sets.length, days: new Set(sets.map((item) => dayKey(parse(item.done_at)))).size, volume: academia.lifted(sets),
  }))
  const muscles = new Map()
  for (const { muscle, sets } of works) muscles.set(muscle, (muscles.get(muscle) ?? 0) + sets)
  const records = new Map()
  for (const [item, uid, best] of academia.records().sort(([, , one], [, , other]) => inOrder(one.moment, other.moment))) {
    if (best.day >= start && best.day <= end) records.set(uid, [best.day, item.title])
  }
  return {
    kind, start, end, partial, title: periodTitle(kind, start), totals: totals(inside), before: totals(between(previous[0], stop)),
    // Com o que os números são comparados.
    beforeText: BEFORE[kind] + (partial && kind !== 'day' ? ', até o mesmo ponto' : ''),
    bars: bars(kind, start, end, inside),
    muscles: [...muscles].sort(([one, a], [other, b]) => b - a || inOrder(one, other)),
    exercises: works.sort((one, other) => other.sets - one.sets || inOrder(one.name, other.name)),
    records: [...records.values()].sort(([one, a], [other, b]) => inOrder(other, one) || inOrder(a, b)),
    body: corpo.changes(start, end),
  }
}

function totals(byDay) {
  const minutes = [...byDay.values()].reduce((sum, sets) => {
    const moments = sets.map((item) => Number(parse(item.done_at)))
    return sum + Math.floor((Math.max(...moments) - Math.min(...moments)) / 60000)
  }, 0)
  const done = [...byDay.values()].flat()
  return { days: byDay.size, sets: done.length, volume: academia.lifted(done), minutes }
}

/** Séries por dia, ou por mês em um ano. Um dia só não tem gráfico. */
function bars(kind, start, end, byDay) {
  if (kind === 'day') return []
  const count = (test) => [...byDay].reduce((sum, [when, sets]) => sum + (test(when) ? sets.length : 0), 0)
  if (kind === 'year') return MONTHS.map((name, index) => [name.slice(0, 3), count((when) => Number(when.slice(5, 7)) === index + 1)])
  return Array.from({ length: distance(start, end) + 1 }, (_, index) => shift(start, index))
    .map((when) => [kind === 'week' ? WEEK[weekday(when)] : String(Number(when.slice(8))), byDay.get(when)?.length ?? 0])
}

const kilos = (value) => `${numberText(Math.round(value * 10) / 10)} kg`
const time = (minutes) => [minutes >= 60 && `${Math.floor(minutes / 60)} h`, (minutes % 60 || minutes < 60) && `${minutes % 60} min`].filter(Boolean).join(' ')

export const numbers = ({ days, sets, volume, minutes }) => [
  [String(days), days === 1 ? 'dia treinado' : 'dias treinados'], [String(sets), sets === 1 ? 'série' : 'séries'], [kilos(volume), 'levantados'], [time(minutes), 'de treino']]

export const workText = ({ sets, days, volume }) => `${sets} ${sets === 1 ? 'série' : 'séries'} em ${days} ${days === 1 ? 'dia' : 'dias'}${volume ? `, ${kilos(volume)}` : ''}`

export function lines(one) {
  const text = (all) => numbers(all).map((pair) => pair.join(' ')).join(', ')
  return [`Academia e corpo, ${one.title}`, one.totals.sets ? text(one.totals) : 'Nenhuma série neste período.',
    `Para comparar, ${one.beforeText}: ${one.before.sets ? text(one.before) : 'nenhuma série'}`,
    one.muscles.length && `Séries por grupo: ${one.muscles.map((pair) => pair.join(' ')).join('; ')}`,
    ...one.exercises.map((item) => `${item.name}: ${workText(item)}`),
    one.records.length && `Recordes: ${one.records.map(([day, title]) => `${title}, em ${corpo.dayText(day)}`).join('; ')}`,
    ...one.body.map((item) => `Corpo, ${item.text}`)].filter(Boolean)
}
