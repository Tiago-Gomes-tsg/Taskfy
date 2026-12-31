// O cronômetro do cardio, e de qualquer exercício por tempo, com as mesmas regras de taskfy/core/services/cardio_service.py:
// mude nos dois. Só fica guardada a hora em que ele começou, então nada precisa continuar rodando, e o Android conta na
// notificação com o aplicativo fechado (veja Cardio.java). Ele é deste aparelho: os outros recebem a série, gravada no fim.
import * as academia from './academia.js'
import * as dados from './dados.js'
import { ponte } from './ponte.js'
import { parse } from './tempo.js'

const KEY = 'gymTimer'
const MOST = 6 * 3600

/** O cronômetro de agora: { exercise, workout, goal, started_at, pause_seconds, paused_at }, com a meta em segundos ou 0. */
export function current() {
  const timer = dados.get(KEY)
  const exercise = timer && dados.find(timer.exercise)
  return exercise && !exercise.archived_at ? timer : null
}

export const elapsed = (timer, now = new Date()) =>
  Math.max(0, Math.floor(((timer.paused_at ? parse(timer.paused_at) : now) - parse(timer.started_at)) / 1000) - timer.pause_seconds)

async function keep(timer) {
  await dados.set(KEY, timer)
  if (!ponte.native) return
  const since = timer && Number(parse(timer.started_at)) + timer.pause_seconds * 1000
  const shown = timer && { name: dados.find(timer.exercise).name, since, goal: timer.goal && since + timer.goal * 1000, paused: timer.paused_at ? elapsed(timer) : -1 }
  // Sem esperar: na primeira vez o Android ainda pergunta se o Taskfy pode mostrar notificações.
  ponte.cardioSet(shown).then((state) => { warns = state.shows }).catch((error) => { warns = false; console.warn(error) })
}

/** O Android vai avisar quando a meta chegar, e a tela não precisa vibrar também. */
let warns = false
export const androidWarns = () => warns

export async function start(exercise, goal = 0, workout = null) {
  const now = current()
  if (now) throw new Error(`O cronômetro já está contando ${dados.find(now.exercise).name}. Termine ou descarte antes.`)
  const { kind, name } = dados.find(exercise)
  if (kind !== 'time') throw new Error(`${name} não é medido por tempo.`)
  if (!(goal >= 0 && goal <= MOST)) throw new Error('A meta vai até 6 horas.')
  await keep({ exercise, workout, goal: Math.round(goal), started_at: dados.utcNow(), pause_seconds: 0, paused_at: null })
}

function running() {
  const timer = current()
  if (!timer) throw new Error('O cronômetro não está contando.')
  return timer
}

/** Pausa, ou continua se já estava pausado. */
export async function pause() {
  const [timer, moment] = [running(), dados.utcNow()]
  await keep(timer.paused_at
    ? { ...timer, paused_at: null, pause_seconds: timer.pause_seconds + Math.max(0, Math.round((parse(moment) - parse(timer.paused_at)) / 1000)) }
    : { ...timer, paused_at: moment })
}

/** Grava o tempo como uma série, e devolve quantos segundos ela teve. */
export async function finish() {
  const timer = running()
  const seconds = Math.min(elapsed(timer), MOST)
  if (!seconds) throw new Error('O cronômetro acabou de começar.')
  await academia.log(timer.exercise, seconds, 0, dados.has(timer.workout) ? timer.workout : null)
  await keep(null)
  return seconds
}

export const discard = () => keep(null)

/** 5:03, ou 1:05:03. */
export const clock = (seconds) => [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
  .map((part, index) => (index ? String(part).padStart(2, '0') : String(part))).filter((part, index) => index || part !== '0').join(':').replace(/^0(\d)/, '$1')
