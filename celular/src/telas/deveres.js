import * as conquistas from '../conquistas.js'
import * as dados from '../dados.js'
import * as estudos from '../estudos.js'
import { byName } from '../ordem.js'
import { button, confirm, empty, field, h, iconButton, input, row, select, sheet, textarea, toast } from '../tela.js'
import { formatMoment, localIso } from '../tempo.js'

export const [title, tab, parent] = ['Dever de casa', 'estudar', 'cadernos']
export const actions = () => iconButton('Novo dever de casa', 'plus', () => ask())
const CHOICES = 8

export function render(place) {
  const all = estudos.homework()
  const waiting = all.filter((item) => !estudos.isDone(item))
  const done = all.filter(estudos.isDone).sort((a, b) => (b.task.completed_at ?? '').localeCompare(a.task.completed_at ?? '')).slice(0, 20)
  const line = (item) => {
    const when = formatMoment(estudos.startOf(item))
    const about = estudos.isDone(item) ? `Feito ${formatMoment(item.task.completed_at)}` : estudos.isLate(item) ? `Atrasado, era ${when}` : when
    return row({ name: estudos.isDone(item) ? 'check' : 'calendar', title: item.task.title,
      detail: [about, dados.find(item.notebook_id)?.name].filter(Boolean).join(' · '), onclick: () => options(item) })
  }
  if (!waiting.length) {
    place.append(empty('calendar', 'Nenhum dever aberto', 'No fim do estudo, marque um exercício ou uma revisão para outro dia, como um professor faria.',
      button('Novo dever de casa', () => ask(), { kind: 'primary', icon: 'plus' })))
  } else place.append(h('p', { class: 'dica' }, 'São tarefas com dia e hora. Atrasou ou mudou o dia? Troque o horário quando quiser.'), h('div', { class: 'lista' }, waiting.map(line)))
  if (done.length) place.append(h('h2', { class: 'secao' }, 'Feitos'), h('div', { class: 'lista' }, done.map(line)))
}

function options(item) {
  const done = estudos.isDone(item)
  const start = estudos.startOf(item) > new Date() ? estudos.startOf(item) : estudos.suggest(item.kind)[0]?.start ?? estudos.usualTime(item.kind)
  const [day, hour] = moment(start)
  const finish = async () => {
    await estudos.setDone(item, !done)
    panel.close()
    const won = await conquistas.fresh('study')
    if (won.length) toast(`Conquista nova: ${won[0].title}.`)
  }
  const save = async (event) => {
    event.preventDefault()
    const chosen = new Date(`${day.value}T${hour.value}`)
    if (chosen < Date.now() - 60_000) return toast('Este horário já passou.')
    await estudos.changeTime(item, chosen)
    panel.close()
    toast(`Mudou para ${formatMoment(chosen)}.`)
  }
  const remove = async () => {
    if (!(await confirm('Excluir dever de casa?', `“${item.task.title}” vai para a lixeira das tarefas.`, 'Excluir'))) return
    await estudos.removeHomework(item)
    panel.close()
  }
  const panel = sheet(item.task.title, item.task.description && h('p', { style: 'white-space:pre-wrap;overflow-wrap:anywhere' }, item.task.description),
    button(done ? 'Refazer' : 'Marcar como feito', finish, { kind: 'primary', icon: done ? 'restore' : 'check', class: 'btn btn-primary w-100 mb-3' }),
    !done && h('form', { onsubmit: save }, field('Dia', day), field('Hora', hour), h('button', { class: 'btn btn-secondary w-100' }, 'Mudar horário')),
    button('Excluir', remove, { kind: 'danger', icon: 'delete', class: 'btn btn-danger w-100 mt-3' }))
}

function moment(start) {
  const text = localIso(start)
  return [input({ type: 'date', value: text.slice(0, 10), required: true }), input({ type: 'time', value: text.slice(11, 16), required: true })]
}

/** O formulário de um dever novo. Funciona sem IA e sem internet. */
export function ask({ notebook = null, material = null } = {}) {
  const notebooks = dados.list('notebook').sort((a, b) => byName(a.name, b.name))
  if (!notebooks.length) return toast('Crie um caderno antes. O dever de casa fica ligado a ele.')
  const about = select(notebooks.map((item) => [item.uid, item.name]), notebooks.some((item) => item.uid === notebook) ? notebook : notebooks[0].uid)
  const kind = select(Object.entries(estudos.HOMEWORK).filter(([key]) => key !== 'lesson'), 'exercises')
  const chosen = () => (material ? 'lesson' : kind.value)
  const what = textarea({ rows: 3, maxlength: 2000, placeholder: 'Ex.: exercícios 1 a 5 da página 32' })
  const minutes = input({ type: 'number', inputmode: 'numeric', min: 1, max: 600, required: true })
  const [day, hour] = moment(estudos.usualTime(chosen()))
  const free = h('div', {})
  const set = (start) => { [day.value, hour.value] = localIso(start).split('T').map((text, index) => (index ? text.slice(0, 5) : text)) }
  const fill = () => {
    minutes.value = estudos.MINUTES[chosen()]
    const slots = estudos.suggest(chosen()).slice(0, CHOICES)
    set(slots[0]?.start ?? estudos.usualTime(chosen()))
    if (!slots.length) return free.replaceChildren()
    const list = select(slots.map((slot, index) => [index, [formatMoment(slot.start), slot.label].filter(Boolean).join(', ')]), 0)
    list.addEventListener('change', () => set(slots[Number(list.value)].start))
    free.replaceChildren(field('Horário livre', list, 'Ou escolha outro dia e hora abaixo.'))
  }
  kind.addEventListener('change', fill)
  fill()
  const save = async (event) => {
    event.preventDefault()
    const start = new Date(`${day.value}T${hour.value}`)
    await estudos.give(about.value, chosen(), start, { minutes: minutes.value, what: what.value, material })
    panel.close()
    toast(`Dever de casa marcado para ${formatMoment(start)}.`)
  }
  const panel = sheet('Novo dever de casa', material && h('p', {}, `Aula: ${estudos.titleOf(material)}`), h('form', { onsubmit: save },
    field('Caderno', about), !material && field('Tipo', kind), field('O que fazer', what), free, field('Dia', day), field('Hora', hour), field('Minutos', minutes),
    h('button', { class: 'btn btn-primary w-100' }, 'Marcar')))
}
