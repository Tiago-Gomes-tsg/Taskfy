import { parseTask } from '../adicionar.js'
import * as dados from '../dados.js'
import * as regras from '../regras.js'
import { button, chips, empty, field, h, icon, iconButton, input, longList, row, select, sheet, textarea, toast } from '../tela.js'
import { RECURRENCE, dayKey, endOfDay, formatDue, formatMoment, localIso } from '../tempo.js'
import * as treinos from '../treinos.js'

export const title = 'Tarefas'
export const STATUS = { todo: 'A fazer', in_progress: 'Em andamento', paused: 'Pausada', done: 'Concluída', archived: 'Arquivada' }
const FILTERS = [['open', 'Abertas'], ['today', 'Hoje'], ['late', 'Atrasadas'], ['in_progress', 'Em andamento'], ['paused', 'Pausadas'], ['done', 'Concluídas'], ['archived', 'Arquivadas'], ['all', 'Todas']]
let filter = 'open'
let search = ''
const only = { category: '', priority: '' }
const KINDS = { category: 'Todas as categorias', priority: 'Todas as prioridades' }
const sortNow = () => { const sort = dados.get('tasksSort'); return Object.hasOwn(regras.SORTS, sort) ? sort : 'due' }

export function render(place) {
  const list = h('div', {})
  const chosen = h('div', {})
  const draw = () => {
    const now = new Date()
    for (const kind of Object.keys(KINDS)) if (!dados.has(only[kind])) only[kind] = ''
    const sort = sortNow()
    let found = regras.tasks({ search, sort, ...only, status: ['open', 'today', 'late'].includes(filter) ? '' : filter })
    if (filter === 'late') found = found.filter((task) => regras.dueOf(task) && regras.dueOf(task) < now)
    if (filter === 'today') found = found.filter((task) => regras.dueOf(task) && dayKey(regras.dueOf(task)) === dayKey(now))
    const parts = sort === 'due' && filter === 'open' ? regras.byDay(found, now) : [['', found]]
    list.replaceChildren(...(found.length
      ? parts.flatMap(([name, tasks]) => [name && h('h2', { class: 'secao' }, `${name} `, h('span', { class: 'text-secondary fw-normal' }, String(tasks.length))), taskList(tasks)]).filter(Boolean)
      : [empty('tasks', 'Nada por aqui', search || only.category || only.priority ? 'Mude a busca ou os filtros para ver outras tarefas.' : 'As tarefas deste filtro aparecem aqui.')]))
    showChosen(sort)
  }
  /** O que está filtrando fica à vista, e um toque tira. */
  const showChosen = (sort) => {
    const off = (text, label, run) => h('button', { type: 'button', class: 'opcao filtro', 'aria-label': label, onclick: async () => { await run(); draw() } }, text, icon('close', 16))
    const items = [
      ...Object.keys(only).filter((kind) => only[kind]).map((kind) => off(dados.find(only[kind]).name, `Tirar o filtro ${dados.find(only[kind]).name}`, () => { only[kind] = '' })),
      sort !== 'due' && off(regras.SORTS[sort], 'Voltar para a ordem de horário', () => dados.set('tasksSort', 'due')),
    ].filter(Boolean)
    chosen.replaceChildren(...(items.length ? [h('div', { class: 'opcoes', role: 'group', 'aria-label': 'Filtros em uso' }, items)] : []))
  }
  const refine = () => {
    const order = select(Object.entries(regras.SORTS), sortNow())
    const controls = Object.fromEntries(Object.entries(KINDS).map(([kind, all]) => [kind, select([['', all], ...labels(kind)], only[kind])]))
    const apply = async () => {
      for (const kind of Object.keys(only)) only[kind] = controls[kind].value
      await dados.set('tasksSort', order.value)
      panel.close()
      draw()
    }
    const panel = sheet('Filtrar e ordenar', h('form', { onsubmit: apply }, field('Ordem', order, 'Horário mostra primeiro o que vem antes, separado por dia.'),
      field('Categoria', controls.category), field('Prioridade', controls.priority),
      h('div', { class: 'acoes' }, button('Limpar', () => { order.value = 'due'; controls.category.value = controls.priority.value = ''; return apply() }), h('button', { class: 'btn btn-primary' }, 'Ver tarefas'))))
  }
  const pick = (key) => {
    filter = key
    const next = options()
    const { scrollLeft } = bar
    bar.replaceWith(next)
    next.scrollLeft = scrollLeft
    bar = next
    draw()
  }
  const options = () => chips('Filtrar tarefas', FILTERS, filter, pick)
  let bar = options()
  const searching = input({ type: 'search', placeholder: 'Título, descrição ou anotações', 'aria-label': 'Procurar tarefa', value: search,
    oninput: (event) => { search = event.target.value; draw() } })
  draw()
  place.append(quickAdd(), h('div', { class: 'rapida mb-2' }, searching, iconButton('Filtrar e ordenar', 'filter', refine)), bar, chosen, list)
}

const labels = (kind) => dados.list(kind).sort((a, b) => (a.position ?? 0) - (b.position ?? 0)).map((item) => [item.uid, item.name])

/** Campo que entende "Pagar luz amanhã 18h #casa !alta". Com um dia escolhido, o que não disser outro dia fica nele. */
export function quickAdd(day = null) {
  const read = () => parseTask(text.value, { categories: dados.list('category'), priorities: dados.list('priority'), usual: day })
  const hint = h('p', { class: 'dica', 'aria-live': 'polite' })
  const text = input({ placeholder: day ? 'Dentista 15h' : 'Pagar luz amanhã 18h', 'aria-label': 'Nova tarefa', maxlength: 200, enterkeyhint: 'done', autocomplete: 'off',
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
  const late = regras.isOpen(task) && due && due < new Date()
  const steps = task.subtasks ?? []
  const details = [
    due && h('span', { class: late ? 'atrasada' : '' }, `${late ? 'Atrasada, ' : ''}${formatDue(task)}`),
    task.recurrence_rule && RECURRENCE[task.recurrence_rule],
    steps.length > 0 && `${steps.filter(([, finished]) => finished).length} de ${steps.length} etapas`,
    dados.find(task.category_id)?.name,
    dados.find(task.priority_id)?.name,
    ['in_progress', 'paused', 'archived'].includes(task.status) && STATUS[task.status],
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
  toast(['Tarefa concluída.', undo.note].filter(Boolean).join(' '), 'Desfazer', undo)
}

export function edit(uid) {
  const task = dados.find(uid)
  if (!task) return
  const due = regras.dueOf(task)
  const wholeDay = due && due.getHours() === 23 && due.getMinutes() === 59
  const named = (kind, none) => [['', none], ...labels(kind)]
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
    const before = task.subtasks
    await dados.save(uid, 'task', changes)
    const recorded = await treinos.ticked(uid, before)
    const undo = status === 'done' && task.status !== 'done' ? await regras.complete(uid) : null
    panel.close()
    const note = [treinos.noteOf(recorded), undo?.note].filter(Boolean).join(' ')
    if (note) toast(note, recorded.added.length ? 'Tirar da academia' : undo ? 'Desfazer' : null, () => (recorded.added.length ? treinos.forget(recorded) : undo()))
  }
  const remove = async () => {
    await dados.save(uid, 'task', { deleted_at: dados.utcNow() })
    panel.close()
    toast('Tarefa na lixeira.', 'Desfazer', () => dados.save(uid, 'task', { deleted_at: null }))
  }
  const { workout } = treinos.linkOf(task) ?? {}
  const panel = sheet('Tarefa', h('form', { onsubmit: save },
    field('Título', controls.title), field('Descrição', controls.description),
    h('div', { class: 'row g-2' }, h('div', { class: 'col-7' }, field('Prazo', controls.day)), h('div', { class: 'col-5' }, field('Hora', controls.time))),
    field('Situação', controls.status), field('Repetição', controls.rule),
    h('div', { class: 'row g-2' }, h('div', { class: 'col-6' }, field('Categoria', controls.category)), h('div', { class: 'col-6' }, field('Prioridade', controls.priority))),
    field('Tempo estimado, em minutos', controls.minutes),
    h('fieldset', { class: 'mb-3' }, h('legend', { class: 'form-label fs-6' }, 'Etapas'), workout && h('p', { class: 'dica' }, `Ligada a ${workout.name}. Marcar um exercício registra as séries dele na academia.`), steps,
      button('Adicionar etapa', () => { addStep().children[1].focus() }, { icon: 'plus' })),
    workout && button('Abrir na academia', () => { panel.close(); treinos.going.workout = workout.uid; location.hash = '#/academia/treinar' }, { icon: 'dumbbell', class: 'btn btn-secondary w-100 mb-3' }),
    field('Anotações', controls.notes),
    h('div', { class: 'acoes' }, button('Excluir', remove, { kind: 'danger', icon: 'delete' }),
      button('Focar nesta tarefa', () => { panel.close(); location.hash = `#/foco/${uid}` }, { icon: 'timer' }),
      h('button', { class: 'btn btn-primary' }, 'Salvar'))))
}

