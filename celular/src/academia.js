// As regras da academia, iguais às de taskfy/core/services/gym_service.py.
import listed from '../../taskfy/resources/exercicios.json' with { type: 'json' }
import { fold } from './adicionar.js'
import * as conquistas from './conquistas.js'
import * as dados from './dados.js'
import { addDays, dayKey, parse } from './tempo.js'

export const MUSCLES = ['Peito', 'Costas', 'Trapézio', 'Ombros', 'Ombro posterior', 'Bíceps', 'Tríceps', 'Antebraço', 'Pernas', 'Panturrilha', 'Glúteos', 'Abdômen', 'Cardio', 'Outro']
// Grupos que vieram depois: onde os exercícios deles ficavam antes, e as palavras que os mostram.
const LATER = {
  Antebraço: [['Bíceps', 'Tríceps', 'Outro'], ['punho', 'antebraco']],
  Trapézio: [['Costas', 'Ombros', 'Outro'], ['encolhimento', 'trapezio']],
  Panturrilha: [['Pernas', 'Outro'], ['panturrilha', 'gemeos']],
  'Ombro posterior': [['Ombros', 'Costas', 'Outro'], ['crucifixo inverso', 'crucifixo invertido', 'ombro posterior', 'posterior de ombro', 'deltoide posterior', 'face pull']],
}
// Do que um treino planeja: o nome do campo, o texto, a unidade e o limite.
export const PLANS = [['cardio', 'Cardio', 'min', 300], ['minutes', 'Duração', 'min', 600], ['calories', 'Gasto estimado', 'kcal', 5000]]
export const NO_DRAWING = '-'
const MAX_REST = 900 // Segundos.
export const MAX_TEXT = 500 // Letras nas observações e na descrição.
export const KINDS = [['weight', 'Carga e repetições'], ['reps', 'Só repetições'], ['time', 'Tempo']]
export const WEEKDAYS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
const MAX_REPS = { weight: 1000, reps: 1000, time: 6 * 3600 }
const RELIABLE_REPS = 12
export const STEP = 2.5 // O próximo peso, em quilos.
const TRAINED = [1, 10, 25, 50, 100, 200, 300, 500, 1000] // Dias.
const LIFTED = [1, 10, 50, 100, 250, 500, 1000] // Toneladas.
const [LOAD, PHOTO] = ['gym_load', 'gym_photo']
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

/** O que não vier de `notes`, `rest_max` e `drawing` fica como estava. */
export async function saveExercise({ name, muscle, kind = 'weight', rest_seconds = 90, rest_max, notes, drawing }, uid = null) {
  name = cleanName(name)
  const other = dados.list(EXERCISE).find((item) => same(item.name, name))
  if (other && other.uid !== uid) {
    if (!other.archived_at || uid) throw new Error('Já existe um exercício com esse nome.')
    uid = other.uid // Ele volta com o histórico.
  }
  const before = dados.find(uid)
  if (before && before.kind !== kind && used(uid)) throw new Error('O tipo de medida não muda depois de registrar séries ou cargas. Crie outro exercício.')
  if (notes?.trim().length > MAX_TEXT) throw new Error(`As observações podem ter até ${MAX_TEXT} letras.`)
  if (before && before.name !== name) await conquistas.renameSubject('gym', before.name, name)
  if (drawing && drawing !== NO_DRAWING && !drawings.has(drawing)) throw new Error('Este desenho não existe.')
  if (rest_max === undefined) rest_max = before?.rest_max > rest_seconds ? before.rest_max : 0
  const [least, most] = range(...[rest_seconds, rest_max].map((value) => Math.max(0, Math.min(MAX_REST, value || 0))), MAX_REST)
  const values = { ...(notes !== undefined && { notes: notes.trim() }), ...(drawing !== undefined && { drawing }), name, muscle, kind, rest_seconds: least, rest_max: most, archived_at: null }
  return dados.save(uid ?? await newUid(EXERCISE, name), EXERCISE, values)
}

export const missing = (ready) => ready.filter((item) => !exercises().some((mine) => same(mine.name, item.name)))

/** Exercícios feitos antes de o grupo deles existir, cada um com o grupo em que cabe. */
export const misplaced = () => exercises().flatMap((item) => Object.entries(LATER)
  .filter(([, [before, words]]) => before.includes(item.muscle) && words.some((word) => fold(item.name).includes(word)))
  .map(([muscle]) => [item, muscle]))

export async function setMuscle(uid, muscle) {
  if (!MUSCLES.includes(muscle)) throw new Error('Escolha o grupo muscular.')
  await dados.save(uid, EXERCISE, { muscle })
}

/** Tira da lista e dos treinos. Verdadeiro quando ficou guardado, por ter histórico. */
export async function removeExercise(uid) {
  const kept = used(uid)
  await dados.erase(...dados.list(ITEM).filter((item) => item.exercise_id === uid).map((item) => item.uid))
  if (kept) await dados.save(uid, EXERCISE, { archived_at: dados.utcNow() })
  else await dados.erase(...dados.list(PHOTO).filter((item) => item.exercise_id === uid).map((item) => item.uid), uid)
  return kept
}

const used = (uid) => sets(uid).length > 0 || loads(uid).length > 0

// Desenhos de como fazer. Já vêm no aplicativo: o exercício guarda só qual é, ou nada para seguir o nome dele.

export const drawings = new Map(listed.map((item) => [item.key, item]))
const LITTLE = new Set(['de', 'do', 'da', 'dos', 'das', 'no', 'na', 'nos', 'nas', 'com', 'em', 'o', 'a', 'os', 'as', 'e', 'para', 'c'])
/** As palavras que dizem o exercício, em qualquer ordem: "Supino reto com halteres" e "Supino reto halter" são o mesmo. */
const plain = (name) => [...new Set((fold(name).match(/[a-z0-9]+/g) ?? []).map((word) => (word.length > 3 && word.endsWith('s') ? word.slice(0, -1) : word))
  .map((word) => (word === 'haltere' ? 'halter' : word)))].filter((word) => !LITTLE.has(word)).sort().join(' ')
const byWords = new Map(listed.flatMap((item) => [item.name, ...item.words].map((name) => [plain(name), item])))

/** Só quando o nome é um dos conhecidos, nunca por semelhança. Em "Remada curvada ou na máquina", o primeiro. */
export const drawingByName = (name) => byWords.get(plain(name)) ?? byWords.get(plain(name.split(/\s+ou\s+/i)[0])) ?? null
export const drawingOf = (exercise) => (exercise.drawing ? drawings.get(exercise.drawing) ?? null : drawingByName(exercise.name))

// Fotos. Ficam fora do exercício, em base64, para as listas não carregarem o peso delas.

/** O endereço para mostrar a foto, ou nulo. O que veio estragado de outro aparelho não aparece. */
export function photoOf(uid) {
  const image = dados.list(PHOTO).find((item) => item.exercise_id === uid)?.image
  return image && /^\/9j\/[A-Za-z0-9+/]+={0,2}$/.test(image) ? `data:image/jpeg;base64,${image}` : null
}

/** `picture` é um JPEG em data:, ou nulo para tirar a foto. */
export async function setPhoto(uid, picture) {
  const place = await dados.uidOf(PHOTO, '', uid)
  if (!picture) return dados.erase(place)
  const image = picture.replace(/^data:image\/jpeg;base64,/, '')
  if (!image.startsWith('/9j/') || image.length > 400_000) throw new Error('Não foi possível usar esta foto.')
  await dados.save(place, PHOTO, { exercise_id: uid, image })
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

/** As duas pontas como ficam guardadas: um número só não tem fim. */
function range(low, high, most) {
  ;[low, high] = [Math.round(low || 0), Math.round(high || 0)]
  if (!(low >= 0 && low <= most && high >= 0 && high <= most)) throw new Error(`Use números de 0 a ${most}.`)
  if (high && high < low) throw new Error('Em uma faixa, o segundo número é o maior.')
  return low ? [low, high > low ? high : 0] : [high, 0]
}

/** `more` pode ter `about` e as duas pontas de `cardio`, `minutes` e `calories`. O que não vier fica como estava. */
export async function saveWorkout(name, days, uid = null, { about, ...plans } = {}) {
  name = cleanName(name)
  if (dados.list(WORKOUT).some((item) => item.uid !== uid && same(item.name, name))) throw new Error('Já existe um treino com esse nome.')
  const more = about === undefined ? {} : { about: about.trim() }
  if (more.about?.length > MAX_TEXT) throw new Error(`A descrição pode ter até ${MAX_TEXT} letras.`)
  for (const [key, , , most] of PLANS) if (plans[key]) [more[key], more[`${key}_max`]] = range(...plans[key], most)
  return dados.save(uid ?? await newUid(WORKOUT, name), WORKOUT, { name, weekdays: [...days].sort().join(','), ...more })
}

/** As séries já feitas continuam no histórico. */
export async function removeWorkout(uid) {
  await dados.erase(...dados.list(ITEM).filter((item) => item.workout_id === uid).map((item) => item.uid), uid)
}

function plan(count, low, high) {
  const [reps, reps_max] = range(low, high, MAX_REPS.time)
  if (!(count >= 1 && count <= 20) || !reps) throw new Error('Use de 1 a 20 séries e pelo menos 1 repetição.')
  return { sets: Math.round(count), reps, reps_max }
}

export async function addItem(workout, exercise, count = 3, reps = 10, repsMax = 0) {
  const before = items(workout)
  if (before.some((item) => item.exercise_id === exercise)) throw new Error('Este exercício já está no treino.')
  const position = Math.max(-1, ...before.map((item) => item.position)) + 1
  return dados.save(null, ITEM, { workout_id: workout, exercise_id: exercise, position, ...plan(count, reps, repsMax) })
}

export const planItem = async (uid, count, reps, repsMax = 0) => dados.save(uid, ITEM, plan(count, reps, repsMax))
export const removeItem = (uid) => dados.erase(uid)

export async function moveItem(workout, uid, step) {
  const order = items(workout)
  const here = order.findIndex((item) => item.uid === uid)
  if (here < 0 || !order[here + step]) return
  order.splice(here + step, 0, ...order.splice(here, 1))
  const moved = order.map((item, position) => [item, position]).filter(([item, position]) => item.position !== position)
  await dados.saveAll(moved.map(([item, position]) => [item.uid, ITEM, { position }]))
}

/** Estes exercícios primeiro, nesta ordem. */
export async function orderItems(workout, exercises) {
  const place = (item) => (exercises.includes(item.exercise_id) ? exercises.indexOf(item.exercise_id) : exercises.length)
  await dados.saveAll(items(workout).sort((a, b) => place(a) - place(b)).map((item, position) => [item.uid, ITEM, { position }]))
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

// Carga

const loads = (exercise) => dados.list(LOAD).filter((item) => !exercise || item.exercise_id === exercise).sort((a, b) => a.day.localeCompare(b.day))

/** Anota a carga de hoje, sem uma série. */
export async function setLoad(exercise, weight) {
  if (dados.find(exercise).kind !== 'weight') throw new Error('Este exercício não usa carga.')
  const value = result('weight', 1, weight).weight
  if (!value) throw new Error('Informe a carga.')
  const day = dayKey(new Date())
  await dados.save(await dados.uidOf(LOAD, exercise, day), LOAD, { exercise_id: exercise, day, weight: value })
}

/** Carga e repetições para começar a próxima série. */
export function guess(exercise, planReps = 0, all = sets()) {
  const done = today(all).filter((item) => item.exercise_id === exercise).at(-1)
  if (done) return { weight: done.weight, reps: done.reps }
  const last = lastTime(exercise, all)
  const load = loads(exercise).at(-1)
  const { weight, reps } = last?.sets[0] ?? { weight: 0, reps: planReps }
  return { weight: load && (!last || load.day > last.day) ? load.weight : weight, reps }
}

/** Uma carga maior, quando tudo o que foi planejado foi feito da última vez. Em uma faixa, até o fim dela. */
export function suggestion(item, all = sets()) {
  const last = lastTime(item.exercise_id, all)
  if (!last?.best || dados.find(item.exercise_id).kind !== 'weight') return null
  const full = last.sets.filter((set) => set.weight === last.best && set.reps >= (item.reps_max || item.reps))
  return full.length >= item.sets && last.best + STEP <= 1000 && guess(item.exercise_id, 0, all).weight <= last.best ? last.best + STEP : null
}

/** O melhor de cada dia por exercício, em uma série ou anotado à mão, do mais antigo para o mais novo. */
export function bests() {
  const found = new Map()
  const see = (exercise, day, value, moment) => {
    if (!found.has(exercise)) found.set(exercise, new Map())
    const days = found.get(exercise)
    if (!days.has(day) || value > days.get(day).value) days.set(day, { day, value, moment })
  }
  for (const item of sets()) {
    const exercise = dados.find(item.exercise_id)
    if (exercise) see(item.exercise_id, dayOf(item), exercise.kind === 'weight' ? item.weight : item.reps, item.done_at)
  }
  for (const item of loads()) {
    const same = dayKey(parse(item.created_at)) === item.day
    if (dados.has(item.exercise_id)) see(item.exercise_id, item.day, item.weight, same ? item.created_at : new Date(`${item.day}T00:00`).toISOString().slice(0, 19) + '+00:00')
  }
  return new Map([...found].map(([exercise, days]) => [exercise, [...days.values()].sort((a, b) => a.day.localeCompare(b.day))]))
}

// Conquistas

const record = (name) => {
  const found = dados.list(EXERCISE).find((item) => same(item.name, name))
  return Math.max(0, ...(bests().get(found?.uid) ?? []).map((item) => item.value))
}
const lifted = (all) => all.reduce((sum, item) => sum + item.weight * item.reps, 0)
const named = (kind) => () => exercises().filter((item) => item.kind === kind).map((item) => item.name)
for (const [key, title, unit, value, kind] of [
  ['gym.load', 'Carga', 'kg', record, 'weight'],
  ['gym.reps', 'Repetições em uma série', '', record, 'reps'],
  ['gym.days', 'Dias treinados', 'dias', () => new Set(sets().map(dayOf)).size],
  ['gym.sets', 'Séries feitas', 'séries', () => sets().length],
  ['gym.volume', 'Peso levantado, carga × repetições', 'kg', () => lifted(sets())],
]) conquistas.addMeasure({ key, area: 'gym', title, unit, value, ...(kind && { subjects: named(kind) }) })

/** Cada dia em que um exercício passou do recorde, e os números redondos de treino. */
export function earned() {
  const found = []
  for (const [uid, days] of bests()) {
    const exercise = dados.find(uid)
    const text = (value) => bestText(exercise.kind, value)
    let [top, before] = [days[0].value, days[0].value]
    for (const { day, value, moment } of days.slice(1)) {
      if (value > top) {
        found.push({
          mark: `gym.record.${uid}.${day}`, area: 'gym', title: `${exercise.name}: ${text(value)}`, earned_at: moment, progress: 1,
          detail: `${text(value - top)} acima do recorde anterior, de ${text(top)}`,
          undo: `O que foi anotado com ${text(value)} em ${day.slice(8)}/${day.slice(5, 7)} passa para o valor certo.`,
          fix: { label: { weight: 'Carga certa, em kg', reps: 'Repetições certas', time: 'Tempo certo, em segundos' }[exercise.kind], value: before },
        })
        top = value
      }
      before = value
    }
  }
  const days = new Set()
  const [steps, tonnes] = [[...TRAINED], [...LIFTED]]
  let weight = 0
  const add = (mark, title, detail, earned_at) => found.push({ mark, area: 'gym', title, detail, earned_at, progress: 1, undo: '', fix: null })
  for (const item of sets()) {
    days.add(dayOf(item))
    weight += item.weight * item.reps
    if (steps.length && days.size >= steps[0]) {
      const total = steps.shift()
      add(`gym.days.${total}`, total === 1 ? 'Primeiro treino' : `${conquistas.numberText(total)} treinos`, 'Dias diferentes com séries feitas', item.done_at)
    }
    while (tonnes.length && weight >= tonnes[0] * 1000) {
      const total = tonnes.shift()
      add(`gym.lifted.${total}`, `${conquistas.numberText(total)} ${total === 1 ? 'tonelada' : 'toneladas'}`, 'Peso levantado, somando todas as séries', item.done_at)
    }
  }
  return found
}

/** Corrige o que deu um recorde: tudo o que tem o valor errado naquele dia recebe o certo. */
async function undo(item, value) {
  const [, , uid, day] = item.mark.split('.')
  const { kind } = dados.find(uid)
  const wrong = bests().get(uid)?.find((best) => best.day === day)?.value
  const weighs = kind === 'weight'
  const right = result(kind, weighs ? 1 : value ?? item.fix.value, weighs ? value ?? item.fix.value : 0)
  await dados.saveAll(sets(uid).filter((set) => dayOf(set) === day && (weighs ? set.weight : set.reps) === wrong)
    .map((set) => [set.uid, SET, weighs ? { weight: right.weight } : { reps: right.reps }]))
  for (const load of loads(uid).filter((load) => weighs && load.day === day && load.weight === wrong)) {
    if (right.weight && right.weight !== item.fix.value) await dados.save(load.uid, LOAD, { weight: right.weight })
    else await dados.erase(load.uid) // Volta ao que era, como se não tivesse sido anotada.
  }
}
conquistas.addSource('gym', earned, undo)

// Textos

/** Aceita vírgula ou ponto. */
export const toNumber = (text) => (String(text).trim() ? Number(String(text).trim().replace(',', '.')) : 0)
export const numberText = (value) => String(Math.round(value * 100) / 100).replace('.', ',')
export const weightText = (weight) => `${numberText(weight)} kg`

export function timeText(seconds) {
  const [minutes, rest] = [Math.floor(seconds / 60), seconds % 60]
  return minutes && rest ? `${minutes}min ${rest}s` : minutes ? `${minutes}min` : `${rest}s`
}

/** 1min 30s a 2min, ou nada. Uma versão antiga em outro aparelho muda só o primeiro número. */
export const restText = ({ rest_seconds: least, rest_max: most }) => (least ? [least, most > least && most].filter(Boolean).map(timeText).join(' a ') : '')

const rangeText = (low, high) => (high ? `${low} a ${high}` : String(low))
/** O que se planeja em cada série: 10 rep., 8 a 12 rep. ou 30s a 1min. */
export const goalText = (kind, reps, repsMax = 0) => (kind === 'time' ? [reps, repsMax].filter(Boolean).map(timeText).join(' a ') || '0s' : `${rangeText(reps, repsMax)} rep.`)

/** Cardio de 10 a 15 min, duração de 65 a 85 min, gasto estimado de 390 a 690 kcal. */
export const planText = (workout) => PLANS.filter(([key]) => workout[key])
  .map(([key, title, unit], index) => `${index ? title.toLowerCase() : title} de ${rangeText(workout[key], workout[`${key}_max`])} ${unit}`).join(', ')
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
