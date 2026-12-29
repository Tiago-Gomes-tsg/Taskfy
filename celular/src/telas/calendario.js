import * as regras from '../regras.js'
import { empty, h, iconButton } from '../tela.js'
import { addDays, dayKey, formatDay } from '../tempo.js'
import { quickAdd, taskList } from './tarefas.js'

export const [title, tab, parent] = ['Calendário', 'mais', 'mais']
// Pronto uma vez só: montar o formato de novo para cada dia deixava o mês lento.
const DAY = new Intl.DateTimeFormat('pt-BR', { day: 'numeric', month: 'long' })
let chosen = new Date()
let month = new Date()

export function render(place) {
  const byDay = Map.groupBy(regras.tasks({ status: 'all' }).filter((task) => task.status !== 'archived' && regras.dueOf(task)), (task) => dayKey(regras.dueOf(task)))
  const draw = () => {
    const first = new Date(month.getFullYear(), month.getMonth(), 1)
    const start = addDays(first, -((first.getDay() + 6) % 7))
    const move = (by) => () => { month = new Date(month.getFullYear(), month.getMonth() + by, 1); draw() }
    const name = month.toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' })
    const weeks = Math.ceil((((first.getDay() + 6) % 7) + new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate()) / 7)
    const days = Array.from({ length: weeks * 7 }, (_, index) => {
      const day = addDays(start, index)
      const total = byDay.get(dayKey(day))?.length ?? 0
      return h('button', {
        type: 'button', class: `dia${day.getMonth() === month.getMonth() ? '' : ' fora'}${dayKey(day) === dayKey(new Date()) ? ' hoje' : ''}`,
        'aria-pressed': String(dayKey(day) === dayKey(chosen)), 'aria-label': `${DAY.format(day)}, ${total} tarefas`,
        onclick: () => { chosen = day; draw() },
      }, String(day.getDate()), total > 0 && h('i', {}))
    })
    const tasks = byDay.get(dayKey(chosen)) ?? []
    place.replaceChildren(
      h('div', { class: 'd-flex align-items-center' }, iconButton('Mês anterior', 'left', move(-1)), h('h2', { class: 'flex-fill text-center m-0', 'aria-live': 'polite' }, name), iconButton('Próximo mês', 'right', move(1))),
      h('div', { class: 'mes mb-3' }, ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'].map((text) => h('span', {}, text)), days),
      h('h2', { class: 'secao' }, formatDay(chosen).replace(/^./, (letter) => letter.toUpperCase())),
      quickAdd(chosen),
      tasks.length ? taskList(tasks) : empty('calendar', 'Dia livre', 'Nenhuma tarefa tem prazo neste dia.'))
  }
  draw()
}
