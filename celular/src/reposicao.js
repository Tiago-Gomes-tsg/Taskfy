// Outro treino em uma data só, sem mudar a semana, com as mesmas regras de taskfy/core/services/workout_days.py: mude nos dois.
// Cada data diferente é um registro inteiro, e a sincronização o leva assim. O planejador diz o que continua pendente.
import * as academia from './academia.js'
import * as cronograma from './cronograma.js'
import * as dados from './dados.js'
import { WINDOW } from './planejador.js'
import { daysBetween } from './tempo.js'
import { moveTask, titleOf } from './treinos.js'

const NAMES = ['segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo']
const FARTHEST = 60 // Dias a partir de hoje.
const KIND = 'gym_day'

const at = (day) => new Date(`${day}T12:00`)
const away = (from, to) => Math.abs(daysBetween(at(from), at(to)))
export const brief = (day) => `${day.slice(8)}/${day.slice(5, 7)}`
const nameOfDay = (day) => NAMES[cronograma.weekdayOf(day)]
const capital = (text) => text[0].toUpperCase() + text.slice(1)
const rows = academia.changedDays
const rowOf = (day) => rows().find((one) => one.day === day) ?? null
const put = async (day, values) => dados.save(await dados.uidOf(KIND, '', day), KIND, values)

/** O dia da semana quando é perto, ou a data. */
export const dayName = (day) => (away(cronograma.today(), day) <= WINDOW ? nameOfDay(day) : brief(day))
export const isDay = academia.isDay
export { titleOf }

function check(day) {
  if (!isDay(day)) throw new Error(`“${day}” não é uma data. Use AAAA-MM-DD, como 2026-12-24.`)
  if (away(cronograma.today(), day) > FARTHEST) throw new Error(`Escolha uma data a até ${FARTHEST} dias de hoje.`)
}

/** Os treinos que perderam o dia e não foram repostos nem dispensados, cada um com a data dele. */
export const missing = () => cronograma.openWorkouts().map(([day, uid]) => ({ day, workout: dados.find(uid) })).filter((item) => item.workout)
  .map((item) => ({ ...item, title: `${titleOf(item.workout)} pendente (${dayName(item.day)})` }))

/** O que há de diferente nesta data, para escrever junto do treino. */
export function mark(day = cronograma.today()) {
  const swap = academia.swapOf(day)
  if (!swap) return ''
  const [usual, now] = [academia.usualWorkout(day), academia.workoutOn(day)]
  const instead = usual ? ` no lugar de ${titleOf(usual)}` : ''
  if (swap.makes_up && now) return `Reposição do ${titleOf(now)} (${dayName(swap.makes_up)})`
  return swap.rest ? `Descanso${instead}` : `Só nesta data${instead && `,${instead}`}`
}

/** De segunda a domingo, e as datas seguintes que estão diferentes. */
export function week() {
  const today = cronograma.today()
  const monday = cronograma.shift(today, -cronograma.weekdayOf(today))
  const days = NAMES.map((_name, step) => cronograma.shift(monday, step))
  days.push(...rows().map((one) => one.day).filter((day) => day > days[6]))
  const lost = missing()
  const trained = cronograma.activity().gym
  return days.map((day) => {
    const [workout, row, open] = [academia.workoutOn(day), rowOf(day), lost.find((item) => item.day === day)]
    return {
      day, when: `${capital(nameOfDay(day))}, ${brief(day)}`, changed: Boolean(row),
      title: workout ? titleOf(workout) : row?.rest ? 'Descanso' : 'Sem treino',
      notes: [mark(day), trained[day] && (academia.endOf(day) ? 'finalizado' : 'feito'), open ? `${titleOf(open.workout)} pendente` : row?.dismissed ? 'dispensado' : ''].filter(Boolean),
    }
  })
}

/** O treino de uma data em uma linha, para o cronograma. Vazio quando não há treino nem nada pendente. */
export function about(day) {
  const [line, workout] = [week().find((item) => item.day === day), academia.workoutOn(day)]
  return [workout && titleOf(workout), ...line ? line.notes : [mark(day)]].filter(Boolean)
    .map((part, index) => (index ? part[0].toLowerCase() + part.slice(1) : part)).join(', ')
}

const swaps = () => new Map(rows().filter((row) => row.workout_id || row.rest).map((row) => [row.day, `${row.workout_id}|${row.rest}`]))
let said = []
/** O que a última mudança fez no cronograma, para mostrar à pessoa. */
export const told = () => said

/** O cronograma acompanha as datas que mudaram, uma vez, depois da mudança inteira. */
const followed = (action) => async (...values) => {
  const before = swaps()
  said = []
  try {
    return await action(...values)
  } finally {
    const [now, lines] = [swaps(), []]
    for (const day of [...new Set([...before.keys(), ...now.keys()])].filter((one) => before.get(one) !== now.get(one)).sort()) {
      lines.push(...await cronograma.followWorkout(day, now.has(day) ? Boolean(academia.workoutOn(day)) : null))
    }
    said = lines
  }
}

/** Outro treino em uma data, ou descanso com nulo. Ele repõe o mesmo treino quando está pendente. */
async function _swap(day, workout, makesUp = null) {
  check(day)
  if (workout !== null && !dados.find(workout)) throw new Error('Este treino não existe mais.')
  await _undo(day)
  const usual = academia.usualWorkout(day)
  if (usual && usual.uid === workout) return
  if (workout !== null) makesUp ??= missing().find((item) => item.workout.uid === workout && item.day !== day)?.day ?? null
  if (makesUp) await forget(makesUp)
  await put(day, { day, workout_id: workout, rest: Number(workout === null), makes_up: makesUp, dismissed: 0 })
  if (makesUp) await moveTask(workout, makesUp, day)
  if (!usual) return
  // O treino que perdeu esta data pode já ter outra.
  const other = rows().find((one) => one.workout_id === usual.uid && !one.makes_up && away(day, one.day) <= WINDOW)
  if (!other) return
  await put(other.day, { makes_up: day })
  await moveTask(usual.uid, day, other.day)
}

/** Faz em `day` o treino de `origin`, que pode estar pendente ou ainda vir. */
async function _makeUp(workout, origin, day) {
  check(day)
  if (day === origin) {
    await forget(origin)
    await _undo(origin)
    return
  }
  const usual = academia.usualWorkout(day)
  if (usual && usual.uid === workout) throw new Error(`${capital(nameOfDay(day))} já é dia de ${titleOf(usual)}. Escolha outra data.`)
  if (origin >= cronograma.today() && academia.workoutOn(origin)?.uid === workout) await _swap(origin, null)
  else if (rowOf(origin)?.dismissed) await put(origin, { dismissed: 0 })
  await _swap(day, workout, origin)
}

/** Faz em outra data o treino que um dia mostra. */
async function _move(day, to) {
  const workout = academia.workoutOn(day)
  if (!workout) throw new Error('Não há treino nessa data.')
  if (to !== day) await _makeUp(workout.uid, academia.swapOf(day)?.makes_up || day, to)
}

/** A data volta ao normal. Falso quando não havia nada diferente. */
async function _undo(day) {
  const all = rows()
  const row = all.find((one) => one.day === day)
  if (!row) return false
  await dados.erase(row.uid)
  if (row.workout_id && row.makes_up) await moveTask(row.workout_id, day, row.makes_up)
  if (day < cronograma.today()) return true
  for (const one of all.filter((item) => item.makes_up === day && item.workout_id)) {
    await put(one.day, { makes_up: null }) // O treino dela voltou para a própria data.
    await moveTask(one.workout_id, one.day, day)
  }
  return true
}

/** As datas que iam repor esta. */
async function forget(origin) {
  for (const one of rows().filter((item) => item.makes_up === origin)) await _undo(one.day)
}

/** Deixa de esperar o treino desta data. */
async function _dismiss(day) {
  const found = missing().find((item) => item.day === day)
  if (!found) throw new Error(`Não há treino pendente em ${brief(day)}/${day.slice(0, 4)}.`)
  const row = rowOf(day)
  await put(day, row ? { dismissed: 1 } : { day, workout_id: null, rest: 0, makes_up: null, dismissed: 1 })
  return found
}

export const [swap, makeUp, move, undo, dismiss] = [_swap, _makeUp, _move, _undo, _dismiss].map(followed)
