import { fold } from '../adicionar.js'
import * as dados from '../dados.js'
import { byName } from '../ordem.js'
import { button, confirm, empty, field, h, input, row, sheet, toast } from '../tela.js'

export const [title, tab, parent] = ['Categorias e prioridades', 'mais', 'mais']
const KINDS = [['category', 'Categorias', 'categoria', 'category'], ['priority', 'Prioridades', 'prioridade', 'priority']]

export function render(place) {
  for (const [kind, name, one, icon] of KINDS) {
    const items = dados.list(kind).sort((a, b) => (a.position ?? 0) - (b.position ?? 0) || byName(a.name, b.name))
    place.append(h('h2', { class: 'secao' }, name),
      items.length ? h('div', { class: 'lista' }, items.map((item) => row({ name: icon, color: item.color, title: item.name, onclick: () => edit(kind, one, item) }))) : empty(icon, `Nenhuma ${one}`, 'Crie as suas aqui. Se conectar o computador, as dele também aparecem.'),
      button(`Nova ${one}`, () => edit(kind, one), { icon: 'plus', class: 'btn btn-secondary w-100' }))
  }
}

function edit(kind, one, item) {
  const name = input({ value: item?.name ?? '', maxlength: 60, required: true })
  const color = input({ type: 'color', value: /^#[0-9a-f]{6}$/i.test(item?.color) ? item.color : '#FF79A8', class: 'form-control form-control-color w-100' })
  const weight = kind === 'priority' && input({ type: 'number', min: 0, max: 100, value: item?.weight ?? 1, inputmode: 'numeric' })
  const save = async (event) => {
    event.preventDefault()
    const value = name.value.trim()
    if (!value) return
    const others = dados.list(kind)
    if (others.some((other) => other.uid !== item?.uid && fold(other.name) === fold(value))) return toast(`Já existe uma ${one} com esse nome.`)
    const extra = item ? {} : { icon_name: kind, position: others.length, ...(weight && { description: '' }) }
    await dados.save(item?.uid ?? (await dados.uidOf(kind, '', fold(value))), kind, { ...extra, name: value, color: color.value, ...(weight && { weight: Number(weight.value) || 0 }) })
    panel.close()
  }
  const remove = async () => {
    if (!(await confirm(`Excluir ${one}?`, `As tarefas continuam, só ficam sem esta ${one}.`, 'Excluir'))) return
    const column = `${kind}_id`
    const using = dados.list('task').filter((task) => task[column] === item.uid)
    if (using.length) await dados.saveAll(using.map((task) => [task.uid, 'task', { [column]: null }]))
    await dados.erase(item.uid)
    panel.close()
  }
  const panel = sheet(item ? item.name : `Nova ${one}`, h('form', { onsubmit: save }, field('Nome', name), field('Cor', color), weight && field('Peso', weight, 'As de maior peso aparecem primeiro.'),
    h('div', { class: 'acoes' }, item && button('Excluir', remove, { kind: 'danger', icon: 'delete' }), h('button', { class: 'btn btn-primary' }, 'Salvar'))))
}
