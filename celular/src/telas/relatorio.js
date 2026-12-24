import * as dados from '../dados.js'
import { card, h } from '../tela.js'
import { addDays, dayKey, formatDuration, parse } from '../tempo.js'

export const [title, tab, parent] = ['Relatório', 'mais', 'mais']

export function render(place) {
  const days = Array.from({ length: 7 }, (_, index) => addDays(new Date(), index - 6))
  const from = days[0]
  const recent = (kind, column) => dados.list(kind).filter((item) => parse(item[column]) >= from)
  const done = recent('task', 'completed_at').filter((task) => !task.deleted_at && task.completed_at)
  const focus = recent('focus', 'started_at').reduce((sum, item) => sum + (item.elapsed_seconds ?? 0), 0)
  const reviews = recent('review', 'reviewed_at')
  const right = reviews.filter((item) => item.rating !== 'again').length
  const totals = days.map((day) => done.filter((task) => dayKey(parse(task.completed_at)) === dayKey(day)).length)
  const most = Math.max(1, ...totals)
  place.append(
    card(h('h2', {}, 'Últimos sete dias'), h('div', { class: 'numeros' }, [
      [done.length, 'tarefas feitas'], [formatDuration(focus), 'de foco'], [reviews.length, 'cartões revisados'],
      ...(reviews.length ? [[`${Math.round((right * 100) / reviews.length)}%`, 'de acerto']] : []),
    ].map(([value, name]) => h('div', {}, h('strong', {}, String(value)), h('span', {}, name))))),
    card(h('h2', {}, 'Tarefas feitas por dia'), h('div', { class: 'semana' }, days.map((day, index) =>
      h('div', {}, h('strong', {}, String(totals[index])), h('i', { style: `height:${(totals[index] * 100) / most}px`, 'aria-hidden': 'true' }),
        h('span', {}, day.toLocaleDateString('pt-BR', { weekday: 'short' }).replace('.', '')))))))
}
