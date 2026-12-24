// As regras da academia, iguais às de taskfy/core/services/gym_service.py.
import { fold } from './adicionar.js'
import * as dados from './dados.js'
import { addDays, dayKey, parse } from './tempo.js'

export const MUSCLES = ['Peito', 'Costas', 'Ombros', 'Bíceps', 'Tríceps', 'Pernas', 'Glúteos', 'Abdômen', 'Cardio', 'Outro']
export const KINDS = [['weight', 'Carga e repetições'], ['reps', 'Só repetições'], ['time', 'Tempo']]
export const WEEKDAYS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
const MAX_REPS = { weight: 1000, reps: 1000, time: 6 * 3600 }
const RELIABLE_REPS = 12
const [EXERCISE, WORKOUT, ITEM, SET] = ['gym_exercise', 'gym_workout', 'gym_item', 'gym_set']

const byName = (a, b) => a.name.localeCompare(b.name, 'pt-BR')
const same = (one, other) => fold(one) === fold(other)
const weekday = (date) => (date.getDay() + 6) % 7

function cleanName(name) {
  const text = name.trim().split(/\s+/).join(' ')
  if (!text || text.length > 60) throw new Error('Escreva um nome de até 60 letras.')
  return text
}

/** Nomes iguais têm o mesmo identificador nos dois aparelhos, a menos que um item renomeado já o use. */
async function newUid(kind, name) {
  const uid = await dados.uidOf(kind, '', fold(name))
  return dados.find(uid) ? null : uid
}

// Exercícios

export const exercises = (archived = false) => dados.list(EXERCISE).filter((item) => Boolean(item.archived_at) === archived).sort(byName)

export async function saveExercise({ name, muscle, kind = 'weight', rest_seconds = 90 }, uid = null) {
  name = cleanName(name)
  const other = dados.list(EXERCISE).find((item) => same(item.name, name))
  if (other && other.uid !== uid) {
    if (!other.archived_at || uid) throw new Error('Já existe um exercício com esse nome.')
    uid = other.uid // Ele volta com o histórico.
  }
  const before = dados.find(uid)
  if (before && before.kind !== kind && sets(uid).length) throw new Error('O tipo de medida não muda depois de registrar séries. Crie outro exercício.')
  const values = { name, muscle, kind, rest_seconds: Math.max(0, Math.min(900, Math.round(rest_seconds) || 0)), archived_at: null }
  return dados.save(uid ?? await newUid(EXERCISE, name), EXERCISE, values)
}

export const missing = (ready) => ready.filter((item) => !exercises().some((mine) => same(mine.name, item.name)))

/** Tira da lista e dos treinos. Verdadeiro quando ficou guardado, por ter histórico. */
export async function removeExercise(uid) {
  const used = sets(uid).length > 0
  await dados.erase(...dados.list(ITEM).filter((item) => item.exercise_id === uid).map((item) => item.uid))
  if (used) await dados.save(uid, EXERCISE, { archived_at: dados.utcNow() })
  else await dados.erase(uid)
  return used
}

// Treinos

export const daysOf = (workout) => workout.weekdays.split(',').filter((day) => /^[0-6]$/.test(day)).map(Number).sort()

export const workouts = () => dados.list(WORKOUT).sort((a, b) => (daysOf(a)[0] ?? 7) - (daysOf(b)[0] ?? 7) || byName(a, b))

/** Os exercícios de um treino, cada um com o que foi planejado. */
export const items = (workout) => dados.list(ITEM)
  .filter((item) => item.workout_id === workout)
  .map((item) => ({ ...item, exercise: dados.find(item.exercise_id) }))
  .filter((item) => item.exercise)
  .sort((a, b) => a.position - b.position || a.created_at.localeCompare(b.created_at))

export async function saveWorkout(name, days, uid = null) {
  name = cleanName(name)
  if (dados.list(WORKOUT).some((item) => item.uid !== uid && same(item.name, name))) throw new Error('Já existe um treino com esse nome.')
  return dados.save(uid ?? await newUid(WORKOUT, name), WORKOUT, { name, weekdays: [...days].sort().join(',') })
}

/** As séries já feitas continuam no histórico. */
export async function removeWorkout(uid) {
  await dados.erase(...dados.list(ITEM).filter((item) => item.workout_id === uid).map((item) => item.uid), uid)
}

function plan(count, reps) {
  if (!(count >= 1 && count <= 20) || !(reps >= 1 && reps <= MAX_REPS.time)) throw new Error('Use de 1 a 20 séries e pelo menos 1 repetição.')
  return { sets: Math.round(count), reps: Math.round(reps) }
}

export async function addItem(workout, exercise, count = 3, reps = 10) {
  const before = items(workout)
  if (before.some((item) => item.exercise_id === exercise)) throw new Error('Este exercício já está no treino.')
  const position = Math.max(-1, ...before.map((item) => item.position)) + 1
  return dados.save(null, ITEM, { workout_id: workout, exercise_id: exercise, position, ...plan(count, reps) })
}

export const planItem = (uid, count, reps) => dados.save(uid, ITEM, plan(count, reps))
export const removeItem = (uid) => dados.erase(uid)

export async function moveItem(workout, uid, step) {
  const order = items(workout)
  const here = order.findIndex((item) => item.uid === uid)
  if (here < 0 || !order[here + step]) return
  order.splice(here + step, 0, ...order.splice(here, 1))
  const moved = order.map((item, position) => [item, position]).filter(([item, position]) => item.position !== position)
  await dados.saveAll(moved.map(([item, position]) => [item.uid, ITEM, { position }]))
}

export const workoutFor = (date = new Date()) => workouts().find((item) => daysOf(item).includes(weekday(date))) ?? null

// Séries

/** Da mais antiga para a mais nova. */
export const sets = (exercise) => dados.list(SET).filter((item) => !exercise || item.exercise_id === exercise).sort((a, b) => a.done_at.localeCompare(b.done_at))

function result(kind, reps, weight) {
  if (!(reps >= 1 && reps <= MAX_REPS[kind])) throw new Error(kind === 'time' ? 'Informe o tempo.' : 'Informe as repetições.')
  if (!(weight >= 0 && weight <= 1000)) throw new Error('A carga vai de 0 a 1000 kg.')
  return { reps: Math.round(reps), weight: kind === 'weight' ? Math.round(weight * 100) / 100 : 0 }
}

export const log = async (exercise, reps, weight = 0, workout = null) =>
  dados.save(null, SET, { exercise_id: exercise, workout_id: workout, done_at: dados.utcNow(), ...result(dados.find(exercise).kind, reps, weight) })

export const changeSet = async (item, reps, weight = 0) => dados.save(item.uid, SET, result(dados.find(item.exercise_id).kind, reps, weight))
export const removeSet = (uid) => dados.erase(uid)

const dayOf = (item) => dayKey(parse(item.done_at))
export const today = (all = sets()) => all.filter((item) => dayOf(item) === dayKey(new Date()))

/** Um resumo por dia treinado, do mais antigo para o mais novo. */
export function history(exercise, all = sets()) {
  const { kind } = dados.find(exercise)
  const days = new Map()
  for (const item of all) if (item.exercise_id === exercise) days.set(dayOf(item), [...(days.get(dayOf(item)) ?? []), item])
  const sum = (list, value) => list.reduce((total, item) => total + value(item), 0)
  return [...days].sort(([a], [b]) => a.localeCompare(b)).map(([day, done]) => {
    if (kind !== 'weight') return { day, sets: done, best: Math.max(...done.map((item) => item.reps)), volume: sum(done, (item) => item.reps), estimate: 0 }
    const short = done.filter((item) => item.reps <= RELIABLE_REPS)
    return {
      day, sets: done, best: Math.max(...done.map((item) => item.weight)), volume: sum(done, (item) => item.weight * item.reps),
      estimate: Math.max(0, ...short.map((item) => (item.reps > 1 ? item.weight * (1 + item.reps / 30) : item.weight))),
    }
  })
}

/** O dia anterior deste exercício, que é o que se quer superar. */
export const lastTime = (exercise, all) => history(exercise, all).filter((item) => item.day < dayKey(new Date())).at(-1) ?? null

/** De segunda até agora. */
export function week(all = sets()) {
  const now = new Date()
  const monday = dayKey(addDays(now, -weekday(now)))
  const done = all.filter((item) => dayOf(item) >= monday)
  return { days: new Set(done.map(dayOf)).size, sets: done.length }
}

// Textos

/** Aceita vírgula ou ponto. */
export const toNumber = (text) => (String(text).trim() ? Number(String(text).trim().replace(',', '.')) : 0)
export const numberText = (value) => String(Math.round(value * 100) / 100).replace('.', ',')
export const weightText = (weight) => `${numberText(weight)} kg`

export function timeText(seconds) {
  const [minutes, rest] = [Math.floor(seconds / 60), seconds % 60]
  return minutes && rest ? `${minutes}min ${rest}s` : minutes ? `${minutes}min` : `${rest}s`
}

export const goalText = (kind, reps) => (kind === 'time' ? timeText(reps) : `${reps} rep.`)
export const setText = (kind, { weight, reps }) => (kind === 'weight' ? `${weightText(weight)} × ${reps}` : goalText(kind, reps))
export const bestText = (kind, value) => (kind === 'weight' ? weightText(value) : goalText(kind, value))

/** Cargas repetidas aparecem uma vez: 40 kg × 10, 10, 8 e 42,5 kg × 6. */
export function setsText(kind, done) {
  if (kind !== 'weight') return done.map((item) => setText(kind, item)).join(', ')
  const groups = []
  for (const { weight, reps } of done) {
    if (groups.at(-1)?.weight === weight) groups.at(-1).reps.push(reps)
    else groups.push({ weight, reps: [reps] })
  }
  return groups.map(({ weight, reps }) => `${weightText(weight)} × ${reps.join(', ')}`).join(' e ')
}
