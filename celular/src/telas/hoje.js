import * as avisos from '../avisos.js'
import * as conexao from '../conexao.js'
import * as cronograma from '../cronograma.js'
import * as dados from '../dados.js'
import * as regras from '../regras.js'
import { ponte } from '../ponte.js'
import { button, card, count, empty, h } from '../tela.js'
import { dayKey, daysBetween } from '../tempo.js'
import { flame } from './cronograma.js'
import { resumoCard } from './resumo.js'
import { quickAdd, taskList } from './tarefas.js'

export const title = 'Hoje'

export async function render(place) {
  const now = new Date()
  const open = regras.tasks()
  const near = (from, to) => open.filter((task) => {
    const due = regras.dueOf(task)
    return due && daysBetween(now, due) >= from && daysBetween(now, due) <= to
  })
  const late = near(-Infinity, -1)
  const today = near(0, 0)
  const soon = near(1, 7)
  const started = open.filter((task) => task.status === 'in_progress' && ![...late, ...today].includes(task))
  const done = regras.tasks({ done: true }).filter((task) => task.completed_at && dayKey(new Date(task.completed_at)) === dayKey(now)).length
  const due = regras.dueCards().length
  const total = done + late.length + today.length

  place.append(quickAdd())
  const leave = await resumoCard(place, () => window.dispatchEvent(new HashChangeEvent('hashchange')))
  if (!conexao.peers().length) {
    place.append(card(h('h2', {}, 'Usa o Taskfy no computador também?'),
      h('p', { class: 'mb-0' }, 'Tudo aqui funciona sem ele. Se conectar os dois, suas tarefas, cartões e arquivos ficam iguais nos dois.'),
      h('div', { class: 'acoes' }, button('Conectar', () => { location.hash = '#/aparelhos' }, { kind: 'primary', icon: 'devices' }))))
  }
  // Só quando existe algo para avisar e o Android não deixa.
  if (avisos.choices().on && open.some((task) => regras.dueOf(task) > now)) {
    const state = await ponte.remindersState().catch(() => null)
    if (state && avisos.problems(state).some((one) => one.blocks)) {
      place.append(card(h('h2', {}, 'Os avisos de prazo estão bloqueados'), h('p', { class: 'mb-0' }, 'O Android não está deixando o Taskfy avisar das suas tarefas.'),
        h('div', { class: 'acoes' }, button('Resolver', () => { location.hash = '#/avisos' }, { kind: 'primary' }))))
    }
  }
  if (total) {
    place.append(card(h('h2', {}, `${done} de ${count(total, 'tarefa feita', 'tarefas feitas')} hoje`),
      h('div', { class: 'barra', role: 'img', 'aria-label': `${Math.round((done * 100) / total)}% do dia` }, h('div', { style: `width:${(done * 100) / total}%` }))))
  }
  const fires = cronograma.streaks()
  if (fires.length) {
    place.append(h('button', { type: 'button', class: 'cartao foguinhos', 'aria-label': 'Abrir o cronograma', onclick: () => { location.hash = '#/cronograma' } }, fires.map((item) => flame(item))))
  }
  if (due) {
    place.append(card(h('h2', {}, count(due, 'cartão para revisar', 'cartões para revisar')),
      h('div', { class: 'acoes mt-0' }, button('Revisar agora', () => { location.hash = '#/revisar/todos/rever' }, { kind: 'primary', icon: 'play' }))))
  }
  const section = (name, tasks) => tasks.length && place.append(h('h2', { class: 'secao' }, name), taskList(tasks))
  section('Atrasadas', late)
  section('Para hoje', today)
  section('Em andamento', started)
  section('Próximos dias', soon.slice(0, 8))
  if (!late.length && !today.length && !started.length && !soon.length) {
    place.append(empty('check', 'Nada com prazo', dados.list('task').length ? 'Você não tem nada marcado para os próximos sete dias.' : 'Escreva a primeira tarefa no campo de cima.'))
  }
  return leave
}
