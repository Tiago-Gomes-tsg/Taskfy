import { parseTask } from '../adicionar.js'
import * as dados from '../dados.js'
import * as regras from '../regras.js'
import { button, chips, empty, field, h, icon, iconButton, input, longList, row, select, sheet, textarea, toast } from '../tela.js'
import { RECURRENCE, dayKey, endOfDay, formatDue, formatMoment, localIso } from '../tempo.js'

export const title = 'Tarefas'
export const STATUS = { todo: 'A fazer', in_progress: 'Em andamento', paused: 'Pausada', done: 'Concluída', archived: 'Arquivada' }
const FILTERS = [['open', 'Abertas'], ['in_progress', 'Em andamento'], ['late', 'Atrasadas'], ['done', 'Concluídas']]
let filter = 'open'
let search = ''

export function render(place) {
  const list = h('div', {})
  const draw = () => {
    const now = new Date()
    let found = regras.tasks({ search, done: filter === 'done' })
    if (filter === 'late') found = found.filter((task) => regras.dueOf(task) && regras.dueOf(task) < now)
    if (filter === 'in_progress') found = found.filter((task) => task.status === 'in_progress')
    list.replaceChildren(found.length ? taskList(found) : empty('tasks', 'Nada por aqui',
      search ? 'Nenhuma tarefa tem essas palavras.' : 'As tarefas deste filtro aparecem aqui.'))
  }
  const pick = (key) => {
    filter = key
    const next = options()
    bar.replaceWith(next)
    bar = next
    draw()
  }
  const options = () => chips('Filtrar tarefas', FILTERS, filter, pick)
  let bar = options()
  const searching = input({ type: 'search', placeholder: 'Procurar tarefa', 'aria-label': 'Procurar tarefa', value: search,
    oninput: (event) => { search = event.target.value; draw() } })
  draw()
  place.append(quickAdd(), h('div', { class: 'mb-2' }, searching), bar, list)
}

/** Campo que entende "Pagar luz amanhã 18h #casa !alta". */
export function quickAdd() {
  const read = () => parseTask(text.value, { categories: dados.list('category'), priorities: dados.list('priority') })
  const hint = h('p', { class: 'dica', 'aria-live': 'polite' })
  const text = input({ placeholder: 'Pagar luz amanhã 18h', 'aria-label': 'Nova tarefa', maxlength: 200, enterkeyhint: 'done', autocomplete: 'off',
    oninput: () => {
      const task = read()
      hint.textContent = text.value.trim() ? [task.due && formatMoment(task.due), RECURRENCE[task.rule], task.minutes && `${task.minutes} min`, task.category?.name, task.priority?.name].filter(Boolean).join(' · ') : ''
    } })
  const add = async (event) => {
    event.preventDefault()
    const task = read()
    if (!task.title) return text.focus()
    text.value = hint.textContent = ''
    text.blur()
    await regras.newTask({
      title: task.title.slice(0, 120), due_type: task.due ? 'datetime' : 'none', due_datetime: task.due && localIso(task.due),
      recurrence_rule: task.rule, estimated_minutes: task.minutes, category_id: task.category?.uid ?? null, priority_id: task.priority?.uid ?? null,
    })
    toast('Tarefa criada.')
  }
  return h('form', { onsubmit: add }, h('div', { class: 'rapida' }, text,
    h('button', { class: 'btn btn-primary btn-icone', 'aria-label': 'Criar tarefa' }, icon('plus'))), hint)
}

export const taskList = (tasks) => longList(tasks, taskRow)

function taskRow(task) {
  const done = task.status === 'done'
  const due = regras.dueOf(task)
  const late = !done && due && due < new Date()
  const steps = task.subtasks ?? []
  const details = [
    due && h('span', { class: late ? 'atrasada' : '' }, `${late ? 'Atrasada, ' : ''}${formatDue(task)}`),
    task.recurrence_rule && RECURRENCE[task.recurrence_rule],
    steps.length > 0 && `${steps.filter(([, finished]) => finished).length} de ${steps.length} etapas`,
    dados.find(task.category_id)?.name,
    task.status === 'in_progress' && STATUS.in_progress,
  ].filter(Boolean).flatMap((item, index) => (index ? [' · ', item] : [item]))
  return h('div', { class: `tarefa${done ? ' feita' : ''}` },
    h('button', { type: 'button', class: 'marcar', role: 'checkbox', 'aria-checked': String(done), 'aria-label': `Concluir ${task.title}`,
      onclick: (event) => toggle(task, event.currentTarget) }, h('span', {}, icon('check', 16))),
    row({ title: task.title, detail: details.length ? h('span', {}, ...details) : null, onclick: () => edit(task.uid) }))
}

async function toggle(task, box) {
  // A marca aparece na hora, e a tela espera ela terminar antes de se redesenhar.
  const done = task.status !== 'done'
  box.setAttribute('aria-checked', String(done))
  box.classList.toggle('marcou', done)
  box.parentElement.classList.toggle('feita', done)
  if (task.status === 'done') return regras.reopen(task.uid)
  const undo = await regras.complete(task.uid)
  toast('Tarefa concluída.', 'Desfazer', undo)
}

export function edit(uid) {
  const task = dados.find(uid)
  if (!task) return
  const due = regras.dueOf(task)
  const wholeDay = due && due.getHours() === 23 && due.getMinutes() === 59
  const named = (kind, none) => [['', none], ...dados.list(kind).map((item) => [item.uid, item.name])]
  const controls = {
    title: input({ value: task.title, maxlength: 120, required: true }),
    description: textarea({ value: task.description ?? '', maxlength: 2000 }),
    day: input({ type: 'date', value: due ? dayKey(due) : '' }),
    time: input({ type: 'time', value: due && !wholeDay ? localIso(due).slice(11, 16) : '' }),
    status: select(Object.entries(STATUS), task.status),
    category: select(named('category', 'Sem categoria'), task.category_id),
    priority: select(named('priority', 'Sem prioridade'), task.priority_id),
    rule: select([['', 'Não se repete'], ...Object.entries(RECURRENCE)], task.recurrence_rule),
    minutes: input({ type: 'number', min: 1, max: 1440, inputmode: 'numeric', value: task.estimated_minutes ?? '' }),
    notes: textarea({ value: task.notes ?? '', maxlength: 3000 }),
  }
  const steps = h('div', {})
  const addStep = (text = '', done = 0) => {
    const line = h('div', { class: 'd-flex align-items-center gap-2 mb-2' },
      h('input', { type: 'checkbox', class: 'form-check-input m-0', style: 'width:28px;height:28px;flex:none', checked: Boolean(done), 'aria-label': 'Etapa feita' }),
      input({ value: text, maxlength: 120, 'aria-label': 'Etapa' }),
      iconButton('Remover etapa', 'close', () => line.remove()))
    steps.append(line)
    return line
  }
  for (const [text, done] of task.subtasks ?? []) addStep(text, done)

  const save = async (event) => {
    event.preventDefault()
    const { day, time } = controls
    let moment = null
    if (day.value) moment = time.value ? new Date(`${day.value}T${time.value}`) : endOfDay(new Date(`${day.value}T12:00`))
    const dueText = moment && localIso(moment)
    const sameDue = (moment?.getTime() ?? null) === (due?.getTime() ?? null)
    const changes = {
      title: controls.title.value.trim(), description: controls.description.value.trim(), notes: controls.notes.value.trim(),
      ...(sameDue ? {} : { due_type: moment ? 'datetime' : 'none', due_datetime: dueText, end_datetime: null }),
      category_id: controls.category.value || null, priority_id: controls.priority.value || null,
      recurrence_rule: controls.rule.value || null, estimated_minutes: Number(controls.minutes.value) || null,
      subtasks: [...steps.children].map((line) => [line.children[1].value.trim(), Number(line.children[0].checked)]).filter(([text]) => text),
    }
    if (!changes.title) return controls.title.focus()
    const status = controls.status.value
    if (status !== task.status && status !== 'done') {
      Object.assign(changes, { status, completed_at: null, archived_at: status === 'archived' ? dados.utcNow() : null })
    }
    await dados.save(uid, 'task', changes)
    if (status === 'done' && task.status !== 'done') await regras.complete(uid)
    panel.close()
  }
  const remove = async () => {
    await dados.save(uid, 'task', { deleted_at: dados.utcNow() })
    panel.close()
    toast('Tarefa na lixeira.', 'Desfazer', () => dados.save(uid, 'task', { deleted_at: null }))
  }
  const panel = sheet('Tarefa', h('form', { onsubmit: save },
    field('Título', controls.title), field('Descrição', controls.description),
    h('div', { class: 'row g-2' }, h('div', { class: 'col-7' }, field('Prazo', controls.day)), h('div', { class: 'col-5' }, field('Hora', controls.time))),
    field('Situação', controls.status), field('Repetição', controls.rule),
    h('div', { class: 'row g-2' }, h('div', { class: 'col-6' }, field('Categoria', controls.category)), h('div', { class: 'col-6' }, field('Prioridade', controls.priority))),
    field('Tempo estimado, em minutos', controls.minutes),
    h('fieldset', { class: 'mb-3' }, h('legend', { class: 'form-label fs-6' }, 'Etapas'), steps,
      button('Adicionar etapa', () => { addStep().children[1].focus() }, { icon: 'plus' })),
    field('Anotações', controls.notes),
    h('div', { class: 'acoes' }, button('Excluir', remove, { kind: 'danger', icon: 'delete' }),
      button('Focar nesta tarefa', () => { panel.close(); location.hash = `#/foco/${uid}` }, { icon: 'timer' }),
      h('button', { class: 'btn btn-primary' }, 'Salvar'))))
}

