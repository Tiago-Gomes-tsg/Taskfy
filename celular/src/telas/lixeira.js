import * as dados from '../dados.js'
import { button, empty, h, row, toast } from '../tela.js'
import { formatMoment } from '../tempo.js'

export const [title, tab, parent] = ['Lixeira', 'mais', 'mais']

export function render(place) {
  const tasks = dados.list('task').filter((task) => task.deleted_at).sort((a, b) => b.deleted_at.localeCompare(a.deleted_at))
  if (!tasks.length) return void place.append(empty('delete', 'Lixeira vazia', 'As tarefas excluídas ficam aqui e podem voltar.'))
  const restore = async (task) => {
    await dados.save(task.uid, 'task', { deleted_at: null })
    toast('Tarefa restaurada.')
  }
  place.append(h('div', { class: 'lista' }, tasks.map((task) => h('div', { class: 'd-flex align-items-center pe-2' },
    row({ title: task.title, detail: `Excluída ${formatMoment(task.deleted_at)}` }), button('Restaurar', () => restore(task))))))
}
