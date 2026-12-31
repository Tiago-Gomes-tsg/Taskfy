// A tarefa de um treino e a academia, com as mesmas regras de taskfy/core/services/workout_tasks.py: mude nos dois.
// A ligação é pelos nomes: a etapa com o nome de um exercício é aquele exercício. Nada a mais fica guardado, então o que
// veio de uma versão antiga ou de outro aparelho também vale. Só quem marca grava, e a sincronização leva o resultado.
import * as academia from './academia.js'
import { fold } from './adicionar.js'
import * as dados from './dados.js'
import * as regras from './regras.js'
import { addDays, dayKey, daysBetween, localIso, parse } from './tempo.js'

// O que uma etapa diz além do exercício, como em "Supino reto 4x8 a 12 reps".
const NOISE = new Set(['x', 'serie', 'rep', 'repeticao', 'repeticoe', 'kg', 'min', 'minuto', 's', 'seg', 'segundo', 'ate', 'descanso'])
const GYM = ['treino', 'academia', 'musculacao']

/** O treino que a tela da academia deve abrir, para quem vem de uma tarefa. */
export const going = { workout: null }

const cleaned = (text) => academia.plain(text.replace(/\d+/g, ' ').replaceAll('×', ' ')).split(' ').filter((word) => !NOISE.has(word)).join(' ')

export const titleOf = (workout) => (wordsOf(workout.name).includes(' treino ') ? workout.name : `Treino ${workout.name}`)

/** O exercício de uma etapa, nunca por semelhança. */
function exerciseOf(step, known) {
  const head = step.replace(/^[\s\d.)ºª-]+(?=\p{L})/u, '').split(/[:(;,|–—]|\s-\s/)[0]
  return known.get(academia.plain(step)) ?? known.get(academia.plain(head)) ?? known.get(cleaned(head)) ?? null
}

const wordsOf = (text) => ` ${(fold(text).match(/[a-z0-9]+/g) ?? []).join(' ')} `

/** O treino que o título diz: o próprio nome, junto de uma palavra que mostre que é um treino. */
function named(title, workouts) {
  const words = wordsOf(title)
  if (!GYM.some((word) => words.includes(` ${word} `))) return null
  return workouts.filter((item) => wordsOf(item.name).trim() && words.includes(wordsOf(item.name))).sort((a, b) => b.name.length - a.name.length)[0] ?? null
}

/** Lê os exercícios e treinos uma vez, e devolve quem diz a ligação de cada tarefa: o treino e o exercício de cada etapa. */
export function reader() {
  const known = new Map(academia.exercises().map((item) => [academia.plain(item.name), item.uid]))
  const workouts = academia.workouts()
  const replaced = new Map(workouts.map((item) => [item.uid, academia.places(item.uid)]))
  const inside = new Map(workouts.map((item) => [item.uid, academia.items(item.uid)]))
  return (task) => {
    const steps = (task.subtasks ?? []).map(([title]) => exerciseOf(title, known))
    const found = new Set(steps.filter(Boolean))
    let workout = named(task.title, workouts)
    if (!workout && found.size < 2) return null
    if (!workout) {
      const shared = (item) => inside.get(item.uid).filter((one) => found.has(one.exercise_id)).length
      workout = workouts.filter(shared).sort((a, b) => shared(b) - shared(a))[0] ?? null
    }
    const items = inside.get(workout?.uid) ?? []
    // Uma opção vale no lugar do exercício planejado.
    const place = (uid) => replaced.get(workout?.uid)?.get(uid) ?? uid
    const exercises = steps.length ? [...found] : items.map((item) => item.exercise_id)
    return { workout, steps, items, exercises, place, has: (uid) => exercises.some((one) => place(one) === place(uid)) }
  }
}
export const linkOf = (task) => reader()(task)

const goalOf = (link, exercise) => link.items.find((item) => item.exercise_id === link.place(exercise))?.sets ?? 1
/** Quantas séries de hoje são deste exercício ou do que ficou no lugar dele. */
const countOf = (link, exercise, today = academia.today()) => today.filter((item) => link.place(item.exercise_id) === link.place(exercise)).length
const isDone = (task) => task.status === 'done'
const doneToday = (task) => isDone(task) && dayKey(parse(task.completed_at)) === dayKey(new Date())
const dayOf = (task) => (regras.dueOf(task) ? dayKey(regras.dueOf(task)) : '')
const forToday = (task) => [dayKey(new Date()), ''].includes(dayOf(task))

/** A tarefa que o treino de agora cumpre: a de hoje, uma atrasada, uma sem prazo ou uma que viria nesta semana.
 *  As de outro dia só valem quando o treino é o delas. Com `exercise`, só as que têm esse exercício. */
function target(workout, exercise = null) {
  const read = reader()
  const now = new Date()
  const today = dayKey(now)
  const sunday = dayKey(addDays(now, (7 - now.getDay()) % 7))
  const linked = dados.list('task').filter((task) => regras.visible(task) && (!isDone(task) || doneToday(task)))
    .map((task) => ({ task, link: read(task), day: dayOf(task) })).filter(({ link }) => link)
  const same = ({ link }) => Boolean(workout) && link.workout?.uid === workout
  const finished = linked.find((one) => isDone(one.task) && same(one))
  const rank = (one) => {
    if (one.day === today) return exercise || same(one) ? 0 : -1
    // O treino de hoje já cumpriu uma tarefa: uma série a mais não adianta a próxima.
    if (finished || !same(one)) return -1
    return one.day === '' ? 2 : one.day < today ? 1 : one.day <= sunday ? 3 : -1
  }
  // Outro treino tomou o lugar deste hoje.
  const swap = academia.swapOf(today)
  const usual = swap ? academia.usualWorkout(today)?.uid : null
  const gaveWay = (one) => Boolean(usual) && usual !== swap.workout_id && one.link.workout?.uid === usual && !same(one)
  const open = linked.filter((one) => !isDone(one.task) && !gaveWay(one) && (!exercise || one.link.has(exercise)))
    .map((one) => ({ ...one, rank: rank(one) })).filter((one) => one.rank >= 0)
    .sort((a, b) => a.rank - b.rank || Number(same(b)) - Number(same(a)) || (a.rank === 1 ? b.day.localeCompare(a.day) : a.day.localeCompare(b.day)))
  return open[0] ?? (exercise ? null : finished ?? null)
}

/** A tarefa deste treino, para a tela da academia. */
export const taskOf = (workout) => target(workout)

// A tarefa vai com o treino para outra data

const MOMENTS = ['start_datetime', 'end_datetime', 'due_datetime']
export async function moveTask(workout, day, to) {
  const read = reader()
  const days = daysBetween(new Date(`${day}T12:00`), new Date(`${to}T12:00`))
  for (const task of regras.tasks()) {
    if (isDone(task) || dayOf(task) !== day || read(task)?.workout?.uid !== workout) continue
    await dados.save(task.uid, 'task', Object.fromEntries(MOMENTS.filter((name) => task[name]).map((name) => [name, localIso(movedBy(parse(task[name]), days))])))
  }
}
const movedBy = (moment, days) => new Date(moment.getFullYear(), moment.getMonth(), moment.getDate() + days, moment.getHours(), moment.getMinutes(), moment.getSeconds())

/** O prazo no dia de sempre, para a próxima tarefa de uma repetição não ficar no dia da reposição. */
export function usualDue(task, due) {
  const swap = due && academia.swapOf(dayKey(due))
  if (!swap?.makes_up || linkOf(task)?.workout?.uid !== swap.workout_id) return due
  return movedBy(due, daysBetween(new Date(`${swap.day}T12:00`), new Date(`${swap.makes_up}T12:00`)))
}

/** Depois de registrar ou apagar uma série: a etapa segue o que foi feito, e a tarefa termina com a última. */
export async function trained(exercise, workout = null, removed = false) {
  const found = target(workout, exercise)
  if (!found) return
  const { task, link } = found
  const [made, goal] = [countOf(link, exercise), goalOf(link, exercise)]
  if (removed ? made !== goal - 1 : made < goal) return
  const subtasks = (task.subtasks ?? []).map(([title, done], index) => [title, link.steps[index] && link.place(link.steps[index]) === link.place(exercise) ? Number(!removed) : done])
  if (JSON.stringify(subtasks) !== JSON.stringify(task.subtasks ?? [])) await dados.save(task.uid, 'task', { subtasks })
  if (removed) return
  if (subtasks.length ? subtasks.every(([, done]) => done) : link.items.every((item) => countOf(link, item.exercise_id) >= item.sets)) await regras.complete(task.uid)
}

/** A pessoa finalizou o treino: a tarefa dele é concluída, mesmo com etapa por fazer. */
export async function ended(workout) {
  const found = target(workout)
  // Sem nenhum exercício dela feito, concluir escreveria séries que ninguém fez.
  if (found && !isDone(found.task) && academia.today().some((item) => found.link.has(item.exercise_id))) await regras.complete(found.task.uid)
}

/** Registra as séries planejadas, com a última carga, do que ainda não tem nenhuma hoje. */
async function record(link, exercises) {
  const today = academia.today()
  const [added, missing] = [[], []]
  for (const uid of exercises.filter((item) => !countOf(link, item, today))) {
    const item = link.items.find((one) => one.exercise_id === uid)
    const { weight, reps } = academia.guess(uid, item?.reps ?? 0)
    // Sem saber a carga ou as repetições, quem diz é a pessoa.
    if (!reps || (dados.find(uid).kind === 'weight' && !weight && !academia.lastSame(uid))) missing.push(dados.find(uid).name)
    else for (let count = 0; count < goalOf(link, uid); count += 1) added.push(await academia.logOnly(uid, reps, weight, link.workout?.uid ?? null))
  }
  return { added, missing }
}
const NOTHING = { added: [], missing: [] }
// Quem marca depois pode ter treinado naquele dia ou agora: só a pessoa sabe, então nada é inventado.
const OTHER_DAY = { ...NOTHING, otherDay: true }

/** Depois de mudar as etapas à mão. `before` são as etapas de antes. */
export async function ticked(uid, before) {
  const task = dados.find(uid)
  const link = linkOf(task)
  if (!link) return NOTHING
  const was = new Map((before ?? []).map(([title, done]) => [title, done]))
  const now = task.subtasks.map(([title, done], index) => done && !was.get(title) && link.steps[index]).filter(Boolean)
  if (!forToday(task)) return now.length ? OTHER_DAY : NOTHING
  return record(link, [...new Set(now)])
}

/** Ao concluir a tarefa. Com alguma etapa marcada ou alguma série feita, a pessoa já disse o que fez. */
export async function finished(task) {
  const link = linkOf(task)
  if (!link || (task.subtasks ?? []).some(([, done]) => done)) return NOTHING
  if (academia.today().some((item) => link.has(item.exercise_id))) return NOTHING
  return forToday(task) ? record(link, link.exercises) : OTHER_DAY
}

export const forget = ({ added }) => (added.length ? dados.erase(...added) : null)

/** O que contar à pessoa, ou nada. */
export const noteOf = ({ added, missing, otherDay }) => [
  otherDay && 'Esta tarefa é de outro dia, então a academia não mudou. Se você treinou hoje, registre as séries lá.',
  added.length && `${added.length === 1 ? '1 série foi' : `${added.length} séries foram`} para a academia com a última carga.`,
  missing.length && `Registre a carga na academia: ${missing.join(', ')}.`].filter(Boolean).join(' ')

/** Liga uma tarefa que já existe a um treino, ou cria a tarefa dele. `swaps` diz qual exercício é cada etapa de outro nome. */
export async function connect(workout, uid = null, swaps = [], fields = {}) {
  const items = academia.items(workout.uid)
  if (!items.length) throw new Error(`O treino ${workout.name} ainda não tem exercícios.`)
  const title = titleOf(workout)
  let task = uid ? dados.find(uid) : { title, subtasks: [], ...fields }
  if (!uid) {
    const read = reader()
    const same = regras.tasks().find((one) => read(one)?.workout?.uid === workout.uid && dayOf(one) === dayOf(task))
    if (same) throw new Error(`Já existe uma tarefa deste treino para esse dia: ${same.title} (${same.uid.slice(0, 8)}). Ligue essa.`)
  }
  let subtasks = [...(task.subtasks ?? [])]
  for (const [step, exercise] of swaps) {
    const place = subtasks.findIndex(([name]) => fold(name.trim()) === fold(step.trim()))
    if (place < 0) throw new Error(`A tarefa não tem a etapa “${step}”. Etapas: ${subtasks.map(([name]) => name).join('; ') || 'nenhuma'}.`)
    subtasks[place] = [exercise.name, subtasks[place][1]]
  }
  const places = academia.places(workout.uid)
  const has = new Set()
  const known = new Map(academia.exercises().map((item) => [academia.plain(item.name), item.uid]))
  subtasks.forEach(([name]) => { const found = exerciseOf(name, known); has.add(places.get(found) ?? found) })
  subtasks.push(...items.filter((item) => !has.has(item.exercise_id)).map((item) => [item.exercise.name, 0]))
  if (subtasks.length > 50) throw new Error('Uma tarefa tem até 50 etapas.')
  task = { ...task, subtasks }
  if (linkOf(task)?.workout?.uid !== workout.uid) task.title = `${task.title.slice(0, 118 - title.length - 1)} (${title})`
  const link = linkOf(task)
  if (forToday(task)) {
    // O que já foi treinado hoje chega marcado.
    task.subtasks = subtasks.map(([name, done], index) => [name, link.steps[index] && countOf(link, link.steps[index]) >= goalOf(link, link.steps[index]) ? 1 : done])
  }
  const saved = uid ? (await dados.save(uid, 'task', { title: task.title, subtasks: task.subtasks }), uid) : await regras.newTask(task)
  return dados.find(saved)
}
