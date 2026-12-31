// As regras da academia, iguais às de taskfy/core/services/gym_service.py.
import listed from '../../taskfy/resources/exercicios.json' with { type: 'json' }
import { fold } from './adicionar.js'
import * as conquistas from './conquistas.js'
import * as dados from './dados.js'
import { addDays, dayKey, parse } from './tempo.js'
import { trained } from './treinos.js'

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
export const MAX_OPTIONS = 5 // De cada exercício de um treino.
export const MAX_TEXT = 500 // Letras nas observações e na descrição.
// Como o peso é contado. Sem escolha ele é só um número: nada se diz dele, e ele conta uma vez.
export const ASSIST = 'assist'
export const COUNTS = [
  ['total', 'Peso total', 'Barra ou máquina: o número é tudo o que você levanta'],
  ['side', 'Peso de cada lado', 'Halteres, ou um braço ou perna por vez: conta duas vezes no volume'],
  ['body', 'Peso do corpo, com carga extra', 'Barra fixa ou paralelas: anote só a carga extra'],
  [ASSIST, 'Ajuda da máquina', 'Máquina que ajuda na barra fixa ou nas paralelas: menos ajuda é melhor'],
  ['', 'Não informado'],
]
const UNTOLD = '-' // Em uma série ou carga: foi escrita antes de a pessoa dizer como.
export const MAX_DROPS = 9
export const KINDS = [['weight', 'Carga e repetições'], ['reps', 'Só repetições'], ['time', 'Tempo']]
export const WEEKDAYS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
const MAX_REPS = { weight: 1000, reps: 1000, time: 6 * 3600 }
const RELIABLE_REPS = 12
export const STEP = 2.5 // O próximo peso, em quilos.
const TRAINED = [1, 10, 25, 50, 100, 200, 300, 500, 1000] // Dias.
const LIFTED = [1, 10, 50, 100, 250, 500, 1000] // Toneladas.
const [LOAD, PHOTO, CHANGED] = ['gym_load', 'gym_photo', 'gym_day']
const [EXERCISE, WORKOUT, ITEM, SET, OPTION] = ['gym_exercise', 'gym_workout', 'gym_item', 'gym_set', 'gym_option']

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
  for (const item of dados.list(ITEM).filter((one) => one.exercise_id === uid)) await removeItem(item.uid)
  await dados.erase(...dados.list(OPTION).filter((item) => item.exercise_id === uid).map((item) => item.uid))
  if (kept) await dados.save(uid, EXERCISE, { archived_at: dados.utcNow() })
  else await dados.erase(...dados.list(PHOTO).filter((item) => item.exercise_id === uid).map((item) => item.uid), uid)
  return kept
}

const used = (uid) => sets(uid).length > 0 || loads(uid).length > 0

// Como o peso é contado

export const wayOf = (exercise) => (exercise?.kind === 'weight' && exercise.counts) || ''
/** O jeito desta série ou carga: o dela, quando tem, ou o do exercício. */
export const countedOf = (item) => (item.counts === UNTOLD ? '' : item.counts || wayOf(dados.find(item.exercise_id)))
const beats = (value, other, way) => (way === ASSIST ? value < other : value > other)

/** Nenhum número muda. `earlier` diz que o que já foi escrito também era contado assim. Sem ele, a primeira escolha vale
 *  também para o passado, e uma troca só daqui em diante. */
export async function setCounts(uid, counts, earlier) {
  const exercise = dados.find(uid)
  if (exercise.kind !== 'weight') throw new Error(`${exercise.name} não usa carga.`)
  if (!COUNTS.some(([key]) => key === counts)) throw new Error('Escolha como o peso é contado.')
  const [before, written] = [wayOf(exercise), [...sets(uid).map((item) => [SET, item]), ...loads(uid).map((item) => [LOAD, item])]]
  earlier ??= !before || (before === counts && !written.some(([, item]) => item.counts))
  const mark = (list, value) => dados.saveAll(list.filter(([, item]) => (item.counts ?? '') !== value).map(([kind, item]) => [item.uid, kind, { counts: value }]))
  if (earlier) await mark(written, '')
  else if (counts !== before) await mark(written.filter(([, item]) => !item.counts), before || UNTOLD)
  await dados.save(uid, EXERCISE, { counts })
}

/** Algo já foi escrito, então trocar o jeito de contar pergunta sobre o passado. */
export const hasWeights = (uid) => used(uid)
/** Os que não dizem como o peso é contado, com o que o nome sugere, para a pessoa conferir. */
export const untold = () => exercises().filter((item) => item.kind === 'weight' && !item.counts).map((item) => [item, countsByName(item.name)])
export function countsByName(name) {
  const words = plain(name).split(' ')
  const has = (...some) => some.some((word) => words.includes(word))
  if (has('graviton', 'assistido', 'assistida')) return ASSIST
  if (has('halter')) return 'side'
  return has('barra') && !has('fixa', 'paralela') ? 'total' : ''
}

// Desenhos de como fazer. Já vêm no aplicativo: o exercício guarda só qual é, ou nada para seguir o nome dele.

export const drawings = new Map(listed.map((item) => [item.key, item]))
const LITTLE = new Set(['de', 'do', 'da', 'dos', 'das', 'no', 'na', 'nos', 'nas', 'com', 'em', 'o', 'a', 'os', 'as', 'e', 'para', 'c'])
/** As palavras que dizem o exercício, em qualquer ordem: "Supino reto com halteres" e "Supino reto halter" são o mesmo. */
export const plain = (name) => [...new Set((fold(name).match(/[a-z0-9]+/g) ?? []).map((word) => (word.length > 3 && word.endsWith('s') ? word.slice(0, -1) : word))
  .map((word) => (word === 'haltere' ? 'halter' : word)))].filter((word) => !LITTLE.has(word)).sort().join(' ')
const byWords = new Map(listed.flatMap((item) => [item.name, ...item.words].map((name) => [plain(name), item])))

/** Só quando o nome é um dos conhecidos, nunca por semelhança. Em "Agachamento ou no hack", o primeiro. */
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
  for (const item of dados.list(ITEM).filter((one) => one.workout_id === uid)) await removeItem(item.uid)
  await dados.erase(uid)
}

function plan(count, low, high) {
  const [reps, reps_max] = range(low, high, MAX_REPS.time)
  if (!(count >= 1 && count <= 20) || !reps) throw new Error('Use de 1 a 20 séries e pelo menos 1 repetição.')
  return { sets: Math.round(count), reps, reps_max }
}

export async function addItem(workout, exercise, count = 3, reps = 10, repsMax = 0) {
  const before = items(workout)
  if (before.some((item) => item.exercise_id === exercise)) throw new Error('Este exercício já está no treino.')
  if (places(workout).has(exercise)) throw new Error('Este exercício já é uma opção de outro neste treino. Tire de lá antes.')
  const position = Math.max(-1, ...before.map((item) => item.position)) + 1
  return dados.save(null, ITEM, { workout_id: workout, exercise_id: exercise, position, ...plan(count, reps, repsMax) })
}

export const planItem = async (uid, count, reps, repsMax = 0) => dados.save(uid, ITEM, plan(count, reps, repsMax))
export const removeItem = (uid) => dados.erase(...dados.list(OPTION).filter((item) => item.item_id === uid).map((item) => item.uid), uid)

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

// Opções: o que dá para fazer no lugar de um exercício do treino. As séries de qualquer uma contam como as do planejado.

const optionRows = () => dados.list(OPTION).sort((a, b) => a.position - b.position || a.created_at.localeCompare(b.created_at))

/** Por exercício planejado, na ordem em que a pessoa quer tentar. */
export function options(workout) {
  const planned = new Map(items(workout).map((item) => [item.uid, item.exercise_id]))
  const [seen, found] = [new Set(planned.values()), new Map()]
  for (const option of optionRows()) {
    const exercise = dados.find(option.exercise_id)
    // Dois aparelhos podem ter posto o mesmo exercício em dois lugares: o primeiro fica.
    if (!planned.has(option.item_id) || !exercise || exercise.archived_at || seen.has(exercise.uid)) continue
    seen.add(exercise.uid)
    const main = planned.get(option.item_id)
    found.set(main, [...found.get(main) ?? [], exercise])
  }
  return found
}

/** Cada opção com o exercício planejado que ela substitui. */
export const places = (workout) => new Map([...options(workout)].flatMap(([planned, list]) => list.map((item) => [item.uid, planned])))

/** Estas opções, nesta ordem, e nenhuma outra. */
export async function setOptions(uid, exercises) {
  const item = dados.find(uid)
  if (!item) throw new Error('Este exercício não está mais no treino.')
  const wanted = [...new Set(exercises)]
  if (wanted.length > MAX_OPTIONS) throw new Error(`Cada exercício tem até ${MAX_OPTIONS} opções.`)
  const planned = new Map(items(item.workout_id).map((one) => [one.exercise_id, one.uid]))
  const taken = places(item.workout_id)
  for (const exercise of wanted) {
    const { name } = dados.find(exercise)
    if (planned.has(exercise)) throw new Error(`${name} já está neste treino.`)
    if (taken.has(exercise) && planned.get(taken.get(exercise)) !== uid) throw new Error(`${name} já é opção de ${dados.find(taken.get(exercise)).name} neste treino.`)
  }
  const [before, gone] = [new Map(), []]
  for (const option of optionRows().filter((one) => one.item_id === uid)) {
    if (wanted.includes(option.exercise_id) && !before.has(option.exercise_id)) before.set(option.exercise_id, option)
    else gone.push(option.uid)
  }
  if (gone.length) await dados.erase(...gone)
  await dados.saveAll(wanted.map((exercise, position) => [before.get(exercise), exercise, position]).filter(([now, , position]) => now?.position !== position)
    .map(([now, exercise, position]) => [now?.uid ?? null, OPTION, { item_id: uid, exercise_id: exercise, position }]))
}

/** O planejado para uma opção: as mesmas séries e, a menos que só uma delas seja por tempo, as mesmas repetições. */
export function asOption(item, option) {
  const alike = (item.exercise.kind === 'time') === (option.kind === 'time')
  return { ...item, exercise_id: option.uid, exercise: option, reps: alike ? item.reps : 0, reps_max: alike ? item.reps_max : 0 }
}

export const CARDIO = 'Cardio'
export const isCardio = (exercise) => exercise?.muscle === CARDIO && exercise.kind === 'time'
/** Segundos de cardio em uma data. */
export const cardioOn = (day) => setsOn(day).filter((item) => isCardio(dados.find(item.exercise_id))).reduce((sum, item) => sum + item.reps, 0)

/** Do começo da primeira série ao fim da última, em uma data. Só a que é por tempo diz quando começou. */
export function minutesOf(sets) {
  const ends = sets.map((item) => Number(parse(item.done_at)))
  const starts = sets.map((item, index) => ends[index] - (dados.find(item.exercise_id)?.kind === 'time' ? item.reps * 1000 : 0))
  return Math.floor((Math.max(...ends) - Math.min(...starts)) / 60000)
}

export const isDay = (text) => /^\d{4}-\d\d-\d\d$/.test(text) && dayKey(new Date(`${text}T12:00`)) === text
const dateOf = (day) => new Date(`${day}T12:00`)

/** As datas em que algo é diferente do normal. Quem as muda é reposicao.js. */
export const changedDays = () => dados.list(CHANGED).filter((item) => isDay(item.day) && (!item.makes_up || isDay(item.makes_up))).sort((a, b) => a.day.localeCompare(b.day))
const isSwap = (item) => Boolean(item.rest || dados.find(item.workout_id))

/** O treino do dia da semana, sem olhar o que mudou na data. */
export const usualWorkout = (day) => workouts().find((item) => daysOf(item).includes(weekday(dateOf(day)))) ?? null
export const swapOf = (day) => changedDays().find((item) => item.day === day && isSwap(item)) ?? null
export function workoutOn(day) {
  const swap = swapOf(day)
  return swap ? (swap.rest ? null : dados.find(swap.workout_id)) : usualWorkout(day)
}
export const workoutFor = (date = new Date()) => workoutOn(dayKey(date))

// Séries

/** Da mais antiga para a mais nova. */
export const sets = (exercise) => dados.list(SET).filter((item) => !exercise || item.exercise_id === exercise).sort((a, b) => a.done_at.localeCompare(b.done_at))

function result(kind, reps, weight) {
  if (!(reps >= 1 && reps <= MAX_REPS[kind])) throw new Error(kind === 'time' ? 'Informe o tempo.' : 'Informe as repetições.')
  if (!(weight >= 0 && weight <= 1000)) throw new Error('A carga vai de 0 a 1000 kg.')
  return { reps: Math.round(reps), weight: kind === 'weight' ? Math.round(weight * 100) / 100 : 0 }
}

// Quem baixa o peso no meio da série, sem descansar, faz uma série só. `weight` e `reps` são do primeiro trecho, e `drops`
// guarda os outros, como "15x4 10x3".

/** O peso e as repetições de cada trecho. Só o primeiro foi feito com o peso maior. */
export const partsOf = ({ weight, reps, drops }) => [{ weight, reps },
  ...[...(drops ?? '').matchAll(/(?:^| )(\d+(?:\.\d+)?)x(\d+)(?= |$)/g)].map(([, lighter, more]) => ({ weight: Number(lighter), reps: Number(more) }))]

function dropsText(kind, way, weight, drops) {
  if (drops.length && kind !== 'weight') throw new Error('Só um exercício com carga tem redução de peso.')
  if (drops.length > MAX_DROPS) throw new Error(`Uma série tem até ${MAX_DROPS} reduções de peso.`)
  return drops.map((item) => {
    const part = result(kind, item.reps, item.weight)
    if (!beats(weight, part.weight, way)) throw new Error(way === ASSIST ? 'A cada trecho a ajuda da máquina aumenta.' : 'Cada trecho tem de ser mais leve que o anterior.')
    weight = part.weight
    return `${part.weight}x${part.reps}`
  }).join(' ')
}

/** Um peso mais leve para continuar, com cerca de um quinto a menos, e o que falta da meta. A pessoa muda os dois. */
export function nextDrop({ weight, reps }, goal, way = '') {
  const step = Math.max(STEP, halfEven(weight * 0.2 / STEP) * STEP)
  return { weight: way === ASSIST ? Math.min(1000, weight + step) : Math.max(0, weight - step), reps: Math.max(1, goal - reps) }
}
/** Arredonda como o Python, com a metade para o par. */
const halfEven = (value) => (value % 1 === 0.5 ? 2 * Math.round(value / 2) : Math.round(value))

/** Só guarda a série. Quem treina passa por `log`, que também conta para a tarefa do treino. */
export async function logOnly(exercise, reps, weight = 0, workout = null, drops = []) {
  const { kind, counts } = dados.find(exercise)
  return dados.save(null, SET, { exercise_id: exercise, workout_id: workout, done_at: dados.utcNow(), ...result(kind, reps, weight), drops: dropsText(kind, counts, weight, drops), counts: '' })
}

export async function log(exercise, reps, weight = 0, workout = null, drops = []) {
  const uid = await logOnly(exercise, reps, weight, workout, drops)
  await trained(exercise, workout)
  return uid
}

/** Os trechos com menos peso ficam como estavam quando não vêm. */
export async function changeSet(item, reps, weight = 0, drops = partsOf(item).slice(1)) {
  const { kind } = dados.find(item.exercise_id)
  return dados.save(item.uid, SET, { ...result(kind, reps, weight), drops: dropsText(kind, countedOf(item), weight, drops) })
}
export async function removeSet(uid) {
  const item = dados.find(uid)
  await dados.erase(uid)
  if (item && dayOf(item) === dayKey(new Date())) await trained(item.exercise_id, item.workout_id, true)
}

const dayOf = (item) => dayKey(parse(item.done_at))
export const setsOn = (day, all = sets()) => all.filter((item) => dayOf(item) === day)
export const today = (all) => setsOn(dayKey(new Date()), all)
/** A pessoa disse que o treino desta data acabou. Quem marca é treino_feito.js. Sem série não há treino. */
export const endOf = (day) => (setsOn(day).length && dados.list('gym_end').find((item) => item.day === day)) || null
export const recordsOn = (day) => records().filter(([, , best]) => best.day === day).map(([item]) => item)

/** Um resumo por dia treinado, do mais antigo para o mais novo. */
export function history(exercise, all = sets()) {
  const { kind } = dados.find(exercise)
  const way = wayOf(dados.find(exercise))
  const days = new Map()
  for (const item of all) if (item.exercise_id === exercise) days.set(dayOf(item), [...(days.get(dayOf(item)) ?? []), item])
  const sum = (list, value) => list.reduce((total, item) => total + value(item), 0)
  return [...days].sort(([a], [b]) => a.localeCompare(b)).map(([day, done]) => {
    if (kind !== 'weight') return { day, sets: done, best: Math.max(...done.map((item) => item.reps)), volume: sum(done, (item) => item.reps), estimate: 0, same: done }
    // Os outros foram contados de outro jeito, e não se comparam.
    const alike = done.filter((item) => countedOf(item) === way)
    const short = way === 'body' || way === ASSIST ? [] : alike.filter((item) => item.reps <= RELIABLE_REPS)
    return {
      day, sets: done, same: alike, best: alike.length ? Math[way === ASSIST ? 'min' : 'max'](...alike.map((item) => item.weight)) : 0, volume: lifted(done),
      estimate: Math.max(0, ...short.map((item) => (item.reps > 1 ? item.weight * (1 + item.reps / 30) : item.weight))),
    }
  })
}

/** O dia anterior deste exercício, que é o que se quer superar. */
export const lastTime = (exercise, all) => history(exercise, all).filter((item) => item.day < dayKey(new Date())).at(-1) ?? null

/** O dia anterior com o peso contado como agora. */
export const lastSame = (exercise, all) => history(exercise, all).filter((item) => item.day < dayKey(new Date()) && item.same.length).at(-1) ?? null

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
  await dados.save(await dados.uidOf(LOAD, exercise, day), LOAD, { exercise_id: exercise, day, weight: value, counts: '' })
}

/** Carga e repetições para começar a próxima série. */
export function guess(exercise, planReps = 0, all = sets()) {
  const { kind } = dados.find(exercise)
  const way = wayOf(dados.find(exercise))
  const done = today(all).filter((item) => item.exercise_id === exercise && (kind !== 'weight' || countedOf(item) === way)).at(-1)
  if (done) return { weight: done.weight, reps: done.reps }
  const last = lastSame(exercise, all)
  const load = loads(exercise).filter((item) => countedOf(item) === way).at(-1)
  const { weight, reps } = last?.same[0] ?? { weight: 0, reps: planReps }
  return { weight: load && (!last || load.day > last.day) ? load.weight : weight, reps }
}

/** Uma carga maior, ou menos ajuda, quando tudo o que foi planejado foi feito da última vez. Em uma faixa, até o fim dela. */
export function suggestion(item, all = sets()) {
  const last = lastSame(item.exercise_id, all)
  const way = wayOf(dados.find(item.exercise_id))
  if (!last || !item.reps || dados.find(item.exercise_id).kind !== 'weight' || (!last.best && way !== 'body')) return null
  const full = last.same.filter((set) => set.weight === last.best && set.reps >= (item.reps_max || item.reps))
  if (full.length < item.sets || beats(guess(item.exercise_id, 0, all).weight, last.best, way)) return null
  if (way === ASSIST) return Math.max(0, last.best - STEP)
  return last.best + STEP <= 1000 ? last.best + STEP : null
}

/** O melhor de cada dia, por exercício e por jeito de contar o peso: um jeito nunca se compara com outro. */
function bestsByWay() {
  const found = new Map()
  const see = (exercise, counted, day, value, moment) => {
    if (!found.has(exercise)) found.set(exercise, new Map())
    const ways = found.get(exercise)
    if (!ways.has(counted)) ways.set(counted, new Map())
    const days = ways.get(counted)
    if (!days.has(day) || beats(value, days.get(day).value, counted)) days.set(day, { day, value, moment, counted })
  }
  for (const item of sets()) {
    const exercise = dados.find(item.exercise_id)
    const weighs = exercise?.kind === 'weight'
    if (exercise) see(item.exercise_id, weighs ? countedOf(item) : '', dayOf(item), weighs ? item.weight : item.reps, item.done_at)
  }
  for (const item of loads()) {
    const same = dayKey(parse(item.created_at)) === item.day
    if (dados.has(item.exercise_id)) see(item.exercise_id, countedOf(item), item.day, item.weight, same ? item.created_at : new Date(`${item.day}T00:00`).toISOString().slice(0, 19) + '+00:00')
  }
  return new Map([...found].map(([exercise, ways]) => [exercise, new Map([...ways].map(([counted, days]) => [counted, [...days.values()].sort((a, b) => a.day.localeCompare(b.day))]))]))
}

/** O melhor de cada dia por exercício, do mais antigo para o mais novo: só o que foi contado como o exercício conta agora,
 *  ou como da última vez, quando ainda não há nenhum assim. */
export const bests = () => new Map([...bestsByWay()].map(([uid, ways]) => [uid,
  ways.get(wayOf(dados.find(uid))) ?? [...ways.values()].reduce((one, other) => (other.at(-1).moment > one.at(-1).moment ? other : one))]))

// Conquistas

const record = (name) => {
  const found = dados.list(EXERCISE).find((item) => same(item.name, name))
  if (!found || wayOf(found) === ASSIST) return 0
  return Math.max(0, ...(bestsByWay().get(found.uid)?.get(wayOf(found)) ?? []).map((item) => item.value))
}
/** Os dois lados são levantados. A ajuda da máquina não é, e o peso do corpo não se sabe. */
export const lifted = (all) => all.reduce((total, item) => total + partsOf(item).reduce((sum, part) => sum + part.weight * part.reps, 0) * ({ side: 2, [ASSIST]: 0 }[countedOf(item)] ?? 1), 0)
const named = (kind) => () => exercises().filter((item) => item.kind === kind && wayOf(item) !== ASSIST).map((item) => item.name)
for (const [key, title, unit, value, kind] of [
  ['gym.load', 'Carga', 'kg', record, 'weight'],
  ['gym.reps', 'Repetições em uma série', '', record, 'reps'],
  ['gym.days', 'Dias treinados', 'dias', () => new Set(sets().map(dayOf)).size],
  ['gym.sets', 'Séries feitas', 'séries', () => sets().length],
  ['gym.volume', 'Peso levantado, carga × repetições', 'kg', () => lifted(sets())],
]) conquistas.addMeasure({ key, area: 'gym', title, unit, value, ...(kind && { subjects: named(kind) }) })

/** Cada dia em que um exercício passou do recorde, com o exercício e o melhor do dia. */
export function records() {
  const [found, marks] = [[], new Set()]
  for (const [uid, ways] of bestsByWay()) {
    const exercise = dados.find(uid)
    for (const days of [...ways.values()].sort((a, b) => (a[0].moment < b[0].moment ? -1 : 1))) {
      let [top, before] = [days[0].value, days[0].value]
      for (const best of days.slice(1)) {
        const { day, value, moment, counted } = best
        if (beats(value, top, counted)) {
          const text = (number) => bestText(exercise.kind, number, counted)
          const mark = `gym.record.${uid}.${day}`
          const item = {
            mark: marks.has(mark) ? `${mark}.${counted}` : mark, area: 'gym', title: `${exercise.name}: ${text(value)}`, earned_at: moment, progress: 1,
            detail: `${bestText(exercise.kind, Math.abs(value - top))} ${counted === ASSIST ? 'a menos que o' : 'acima do'} recorde anterior, de ${text(top)}`,
            undo: `O que foi anotado com ${text(value)} em ${day.slice(8)}/${day.slice(5, 7)} passa para o valor certo.`,
            fix: { label: { weight: 'Carga certa, em kg', reps: 'Repetições certas', time: 'Tempo certo, em segundos' }[exercise.kind], value: before },
          }
          marks.add(item.mark)
          found.push([item, uid, best])
          top = value
        }
        before = value
      }
    }
  }
  return found
}

/** Os recordes e os números redondos de treino. */
export function earned() {
  const found = records().map(([item]) => item)
  const days = new Set()
  const [steps, tonnes] = [[...TRAINED], [...LIFTED]]
  let weight = 0
  const add = (mark, title, detail, earned_at) => found.push({ mark, area: 'gym', title, detail, earned_at, progress: 1, undo: '', fix: null })
  for (const item of sets()) {
    days.add(dayOf(item))
    weight += lifted([item])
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
  const found = records().find(([known]) => known.mark === item.mark)
  if (!found) return
  const [, uid, best] = found
  const { kind } = dados.find(uid)
  const weighs = kind === 'weight'
  const mine = (one) => one.weight === best.value && countedOf(one) === best.counted
  const right = result(kind, weighs ? 1 : value ?? item.fix.value, weighs ? value ?? item.fix.value : 0)
  await dados.saveAll(sets(uid).filter((set) => dayOf(set) === best.day && (weighs ? mine(set) : set.reps === best.value))
    .map((set) => [set.uid, SET, weighs ? { weight: right.weight } : { reps: right.reps }]))
  for (const load of loads(uid).filter((one) => weighs && one.day === best.day && mine(one))) {
    if (right.weight && right.weight !== item.fix.value) await dados.save(load.uid, LOAD, { weight: right.weight })
    else await dados.erase(load.uid) // Volta ao que era, como se não tivesse sido anotada.
  }
}
conquistas.addSource('gym', earned, undo)

// Textos

/** Aceita vírgula ou ponto. */
export const toNumber = (text) => (String(text).trim() ? Number(String(text).trim().replace(',', '.')) : 0)
export const numberText = (value) => String(Math.round(value * 100) / 100).replace('.', ',')
/** 40 kg, 40 kg total, 12 kg cada lado, corpo + 5 kg ou 15 kg de ajuda. */
export function weightText(weight, way = '') {
  const text = `${numberText(weight)} kg`
  if (way === 'body') return weight ? `corpo + ${text}` : 'peso do corpo'
  if (way === ASSIST) return weight ? `${text} de ajuda` : 'sem ajuda'
  return text + ({ total: ' total', side: ' cada lado' }[way] ?? '')
}

export function timeText(seconds) {
  const [minutes, rest] = [Math.floor(seconds / 60), seconds % 60]
  return minutes && rest ? `${minutes}min ${rest}s` : minutes ? `${minutes}min` : `${rest}s`
}

/** 1min 20s a 1min 50s, ou nada. Uma versão antiga em outro aparelho muda só o primeiro número. */
export const restText = ({ rest_seconds: least, rest_max: most }) => (least ? [least, most > least && most].filter(Boolean).map(timeText).join(' a ') : '')

const rangeText = (low, high) => (high ? `${low} a ${high}` : String(low))
/** O que se planeja em cada série: 10 rep., 8 a 12 rep. ou 30s a 1min. */
export const goalText = (kind, reps, repsMax = 0) => (kind === 'time' ? [reps, repsMax].filter(Boolean).map(timeText).join(' a ') || '0s' : `${rangeText(reps, repsMax)} rep.`)

/** Cardio de 5 a 20 min, duração de 40 a 55 min, gasto estimado de 200 a 310 kcal. */
export const planText = (workout) => PLANS.filter(([key]) => workout[key])
  .map(([key, title, unit], index) => `${index ? title.toLowerCase() : title} de ${rangeText(workout[key], workout[`${key}_max`])} ${unit}`).join(', ')
/** Uma série como foi feita: 14 kg cada lado × 8 + 9 kg × 4. */
export const setText = (kind, item) => (kind === 'weight'
  ? partsOf(item).map(({ weight, reps }, index) => `${weightText(weight, index ? '' : countedOf(item))} × ${reps}`).join(' + ') : goalText(kind, item.reps))
export const bestText = (kind, value, way = '') => (kind === 'weight' ? weightText(value, way) : goalText(kind, value))

/** Cargas repetidas aparecem uma vez: 40 kg × 10, 10, 8 e 42,5 kg × 6. */
export function setsText(kind, done) {
  if (kind !== 'weight') return done.map((item) => setText(kind, item)).join(', ')
  const groups = []
  for (const item of done) {
    const [way, drops, last] = [countedOf(item), item.drops ?? '', groups.at(-1)]
    if (last?.weight === item.weight && last.way === way && last.drops === drops) last.items.push(item)
    else groups.push({ weight: item.weight, way, drops, items: [item] })
  }
  return groups.map(({ weight, way, drops, items: alike }) => (drops ? alike.map((item) => setText(kind, item)).join(', ')
    : `${weightText(weight, way)} × ${alike.map((item) => item.reps).join(', ')}`)).join(' e ')
}
