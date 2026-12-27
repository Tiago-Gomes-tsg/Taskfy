// A sessão de foco deste celular.
import * as dados from './dados.js'
import * as regras from './regras.js'
import { parse } from './tempo.js'

export const session = () => dados.get('focus')
const listeners = new Set()
export const onChange = (listener) => listeners.add(listener)

async function keep(now) {
  await dados.set('focus', now)
  listeners.forEach((listener) => listener())
}

export const elapsed = (now) => {
  const end = now.paused_at ? parse(now.paused_at) : new Date()
  return Math.max(0, Math.floor((end - parse(now.started_at)) / 1000) - now.pause_seconds)
}

export async function start(task_id, minutes) {
  await keep({ task_id: task_id || null, estimated_minutes: minutes || null, started_at: dados.utcNow(), pause_seconds: 0, paused_at: null })
  if (task_id) await dados.save(task_id, 'task', { status: 'in_progress' })
}

/** Pausa, ou continua se já estava pausado. */
export function pause() {
  const [now, moment] = [session(), dados.utcNow()]
  return keep(now.paused_at
    ? { ...now, paused_at: null, pause_seconds: now.pause_seconds + Math.round((parse(moment) - parse(now.paused_at)) / 1000) }
    : { ...now, paused_at: moment })
}

/** Guarda a sessão e devolve quantos segundos ela teve. */
export async function stop(done = false) {
  const now = session()
  const seconds = elapsed(now)
  const { task_id, estimated_minutes, started_at, pause_seconds } = now
  const task = dados.find(task_id)
  const changes = [[null, 'focus', { task_id: task ? task_id : null, estimated_minutes, started_at, pause_seconds, ended_at: dados.utcNow(), elapsed_seconds: seconds, last_paused_at: null, state: done ? 'completed' : 'stopped', notes: '' }]]
  if (task) changes.push([task_id, 'task', { actual_minutes: (task.actual_minutes ?? 0) + Math.round(seconds / 60) }])
  await dados.saveAll(changes)
  await keep(null)
  if (done && task) await regras.complete(task_id)
  return seconds
}
