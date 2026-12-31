import * as dados from '../dados.js'
import * as regras from '../regras.js'
import { button, card, chips, h } from '../tela.js'
import { addDays, dayKey, formatDuration, parse } from '../tempo.js'

export const [title, tab, parent] = ['Relatório', 'mais', 'mais']
let length = 7

export function render(place) {
  const root = h('div', {})
  const draw = () => root.replaceChildren(chips('Período', [['7', '7 dias'], ['14', '14 dias'], ['30', '30 dias']], String(length), (key) => { length = Number(key); draw() }), ...report(),
    button('Relatório da academia e do corpo', () => { location.hash = '#/academia/relatorio' }, { icon: 'dumbbell', class: 'btn btn-secondary w-100' }))
  place.append(root)
  draw()
}

function report() {
  const now = new Date()
  const days = Array.from({ length }, (_, index) => addDays(now, index - length + 1))
  const recent = (kind, column) => dados.list(kind).filter((item) => parse(item[column]) >= days[0])
  const done = recent('task', 'completed_at').filter((task) => !task.deleted_at && task.completed_at)
  const open = regras.tasks()
  const late = open.filter((task) => regras.dueOf(task) && regras.dueOf(task) < now).length
  const focus = recent('focus', 'started_at')
  const reviews = recent('review', 'reviewed_at')
  const right = reviews.filter((item) => item.rating !== 'again').length
  const perDay = (items, column, value = () => 1) => {
    const totals = new Map()
    for (const item of items) { const key = dayKey(parse(item[column])); totals.set(key, (totals.get(key) ?? 0) + value(item)) }
    return days.map((day) => totals.get(dayKey(day)) ?? 0)
  }
  return [
    card(h('h2', {}, 'No período'), numbers([[done.length, 'tarefas feitas'], [formatDuration(focus.reduce((sum, item) => sum + (item.elapsed_seconds ?? 0), 0)), 'de foco'], [reviews.length, 'cartões revisados'],
      ...(reviews.length ? [[`${Math.round((right * 100) / reviews.length)}%`, 'de acerto']] : [])])),
    card(h('h2', {}, 'Agora'), numbers([[open.length, 'em aberto'], [open.filter((task) => task.status === 'in_progress').length, 'em andamento'], [late, late === 1 ? 'atrasada' : 'atrasadas']])),
    chart('Tarefas feitas por dia', days, perDay(done, 'completed_at'), String),
    chart('Foco por dia', days, perDay(focus, 'started_at', (item) => item.elapsed_seconds ?? 0), (value) => (value ? formatDuration(value) : '0')),
    ranking('Em aberto por categoria', open, 'category', 'Sem categoria'),
    ranking('Em aberto por prioridade', open, 'priority', 'Sem prioridade'),
  ].filter(Boolean)
}

const numbers = (items) => h('div', { class: 'numeros' }, items.map(([value, name]) => h('div', {}, h('strong', {}, String(value)), h('span', {}, name))))

/** Em períodos longos só cabem as barras. O número de cada dia fica no nome dela e o maior, embaixo. */
function chart(name, days, totals, shown) {
  const most = Math.max(1, ...totals)
  const wide = days.length <= 7
  const label = (day) => (wide ? day.toLocaleDateString('pt-BR', { weekday: 'short' }).replace('.', '') : String(day.getDate()))
  const best = totals.indexOf(Math.max(...totals))
  return card(h('h2', {}, name), h('div', { class: `grafico-dias${wide ? '' : ' longa'}` }, days.map((day, index) =>
    h('div', { role: 'img', 'aria-label': `Dia ${day.getDate()}, ${shown(totals[index])}` }, wide && h('strong', {}, shown(totals[index])), h('i', { style: `height:${(totals[index] * 100) / most}px` }),
      (wide || (days.length - 1 - index) % (days.length > 14 ? 5 : 2) === 0) && h('span', {}, label(day))))),
    !wide && totals[best] > 0 && h('p', { class: 'dica mt-2 mb-0' }, `O melhor foi o dia ${days[best].getDate()}, com ${shown(totals[best])}.`))
}

function ranking(name, tasks, kind, none) {
  if (!tasks.length) return null
  const counts = [...Map.groupBy(tasks, (task) => dados.find(task[`${kind}_id`])?.name ?? none)].map(([text, items]) => [text, items.length]).sort((a, b) => b[1] - a[1])
  const shown = counts.length > 8 ? [...counts.slice(0, 7), ['Outras', counts.slice(7).reduce((sum, [, total]) => sum + total, 0)]] : counts
  const most = Math.max(...shown.map(([, total]) => total))
  return card(h('h2', {}, name), shown.map(([text, total]) => h('div', { class: 'mb-2' }, h('div', { class: 'd-flex justify-content-between gap-2' }, h('span', { class: 'text-break' }, text), h('strong', {}, String(total))),
    h('div', { class: 'barra', 'aria-hidden': 'true' }, h('div', { style: `width:${(total * 100) / most}%` })))))
}
