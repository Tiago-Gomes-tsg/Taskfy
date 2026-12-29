import { fold } from '../adicionar.js'
import * as dados from '../dados.js'
import { button, chips, confirm, count, empty, h, iconButton, input, longList, row, sheet, toast } from '../tela.js'
import { daysBetween, formatMoment, parse } from '../tempo.js'

export const [title, tab, parent] = ['Lixeira', 'mais', 'mais']
const deleted = () => dados.list('task').filter((task) => task.deleted_at).sort((a, b) => b.deleted_at.localeCompare(a.deleted_at))
export const actions = () => deleted().length > 0 && iconButton('Esvaziar a lixeira', 'delete', clear)
const DATES = [['', 'Todas as datas'], ['0', 'Hoje'], ['7', 'Últimos 7 dias'], ['30', 'Últimos 30 dias']]
let query = ''
let days = ''

export function render(place) {
  const tasks = deleted()
  if (!tasks.length) return void place.append(empty('delete', 'Lixeira vazia', 'As tarefas excluídas ficam aqui e podem voltar.'))
  const list = h('div', {})
  const bar = h('div', {})
  const draw = () => {
    const words = fold(query).split(/\s+/).filter(Boolean)
    const found = tasks.filter((task) => words.every((word) => fold(task.title).includes(word)) && (!days || daysBetween(parse(task.deleted_at), new Date()) <= Number(days)))
    bar.replaceChildren(chips('Quando foi excluída', DATES, days, (key) => { days = key; draw() }))
    list.replaceChildren(found.length ? longList(found, (task) => row({ title: task.title, detail: `Excluída ${formatMoment(task.deleted_at)}`, onclick: () => choose(task) }))
      : empty('search', 'Nada encontrado', 'Mude a busca ou a data.'))
  }
  place.append(h('div', { class: 'mb-2' }, input({ type: 'search', value: query, placeholder: 'Procurar tarefa excluída', 'aria-label': 'Procurar tarefa excluída', oninput: (event) => { query = event.target.value; draw() } })), bar, list)
  draw()
}

function choose(task) {
  const restore = async () => {
    await dados.save(task.uid, 'task', { deleted_at: null, ...(task.status === 'archived' && { status: 'todo', archived_at: null, completed_at: null }) })
    panel.close()
    toast('Tarefa restaurada.')
  }
  const remove = async () => {
    panel.close()
    if (await confirm('Apagar para sempre?', `“${task.title}” some de todos os aparelhos. Não dá para desfazer.`, 'Apagar')) await dados.erase(task.uid)
  }
  const panel = sheet(task.title, h('p', { class: 'text-secondary' }, `Excluída ${formatMoment(task.deleted_at)}`),
    h('div', { class: 'acoes' }, button('Apagar para sempre', remove, { kind: 'danger', icon: 'delete' }), button('Restaurar', restore, { kind: 'primary', icon: 'restore' })))
}

async function clear() {
  const tasks = deleted()
  if (!(await confirm('Esvaziar a lixeira?', `${count(tasks.length, 'tarefa some', 'tarefas somem')} de todos os aparelhos. Não dá para desfazer.`, 'Esvaziar'))) return
  await dados.erase(...tasks.map((task) => task.uid))
  toast('Lixeira vazia.')
}
