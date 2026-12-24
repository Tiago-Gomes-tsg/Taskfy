import * as dados from '../dados.js'
import * as regras from '../regras.js'
import { button, card, field, h, input, select, toast } from '../tela.js'
import { dayKey, formatDuration, parse } from '../tempo.js'

export const [title, tab, parent, still] = ['Foco', 'mais', 'mais', true]

const elapsed = (session) => {
  const end = session.paused_at ? parse(session.paused_at) : new Date()
  return Math.max(0, Math.floor((end - parse(session.started_at)) / 1000) - session.pause_seconds)
}
const clock = (seconds) => [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map((part) => String(part).padStart(2, '0')).filter((part, index) => index || part !== '00').join(':')

export function render(place, chosen) {
  let ticking
  const draw = () => {
    clearInterval(ticking)
    const session = dados.get('focus')
    place.replaceChildren(...(session ? running(session) : setup()), today())
  }

  function setup() {
    const task = select([['', 'Sem tarefa'], ...regras.tasks().map((item) => [item.uid, item.title])], chosen)
    const minutes = input({ type: 'number', min: 1, max: 600, inputmode: 'numeric', value: dados.find(chosen)?.estimated_minutes ?? 25 })
    const start = async () => {
      const task_id = task.value || null
      await dados.set('focus', { task_id, estimated_minutes: Number(minutes.value) || null, started_at: dados.utcNow(), pause_seconds: 0, paused_at: null })
      if (task_id) await dados.save(task_id, 'task', { status: 'in_progress' })
      draw()
    }
    return [card(field('Tarefa', task), field('Tempo planejado, em minutos', minutes), button('Começar', start, { kind: 'primary', icon: 'play', class: 'btn btn-primary w-100' }))]
  }

  function running(session) {
    const planned = (session.estimated_minutes ?? 0) * 60
    const time = h('div', { class: 'relogio', role: 'timer' })
    const note = h('p', { class: 'text-center text-secondary', 'aria-live': 'polite' })
    const update = () => {
      const seconds = elapsed(session)
      const left = planned - seconds
      time.textContent = clock(planned && left > 0 ? left : seconds)
      const text = session.paused_at ? 'Pausado' : planned && left <= 0 ? 'Tempo planejado concluído' : planned ? 'Faltando' : 'Focando'
      if (note.textContent !== text) note.textContent = text
    }
    update()
    if (!session.paused_at) ticking = setInterval(update, 1000)
    const pause = async () => {
      const now = dados.utcNow()
      await dados.set('focus', session.paused_at
        ? { ...session, paused_at: null, pause_seconds: session.pause_seconds + Math.round((parse(now) - parse(session.paused_at)) / 1000) }
        : { ...session, paused_at: now })
      draw()
    }
    const task = dados.find(session.task_id)
    return [card(h('p', { class: 'text-center fw-semibold mb-0' }, task?.title ?? 'Foco livre'), time, note,
      h('div', { class: 'acoes' }, button(session.paused_at ? 'Continuar' : 'Pausar', pause, { icon: session.paused_at ? 'play' : 'pause' }),
        button('Encerrar', () => stop(session, false), { kind: 'primary', icon: 'stop' }),
        task && task.status !== 'done' && button('Encerrar e concluir a tarefa', () => stop(session, true), { icon: 'check' })))]
  }

  async function stop(session, done) {
    const seconds = elapsed(session)
    const { task_id, estimated_minutes, started_at, pause_seconds } = session
    const task = dados.find(task_id)
    const changes = [[null, 'focus', { task_id: task ? task_id : null, estimated_minutes, started_at, pause_seconds, ended_at: dados.utcNow(), elapsed_seconds: seconds, last_paused_at: null, state: done ? 'completed' : 'stopped', notes: '' }]]
    if (task) changes.push([task_id, 'task', { actual_minutes: (task.actual_minutes ?? 0) + Math.round(seconds / 60) }])
    await dados.saveAll(changes)
    await dados.set('focus', null)
    if (done && task) await regras.complete(task_id)
    toast(`Foco de ${formatDuration(seconds)} guardado.`)
    draw()
  }

  draw()
  return () => clearInterval(ticking)
}

function today() {
  const now = dayKey(new Date())
  const seconds = dados.list('focus').filter((item) => dayKey(parse(item.started_at)) === now).reduce((sum, item) => sum + (item.elapsed_seconds ?? 0), 0)
  return h('p', { class: 'text-secondary text-center' }, `Hoje: ${formatDuration(seconds)} de foco.`)
}
