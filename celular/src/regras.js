// O que acontece com tarefas e cartões. Segue task_service.py, flashcard_service.py e study.py.
import * as dados from './dados.js'
import { byName, newest } from './ordem.js'
import { fold } from './adicionar.js'
import { addDays, dayKey, daysBetween, endOfDay, localIso, nextOccurrence, parse, whenOf } from './tempo.js'
import * as treinos from './treinos.js'

export const visible = (task) => !task.deleted_at && task.status !== 'archived'
export const dueOf = (task) => parse(task.due_datetime || task.end_datetime)

export const isOpen = (task) => !['done', 'archived'].includes(task.status)
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0)
const URGENCY = ['in_progress', 'todo', 'paused', 'done', 'archived']
/** As mesmas ordens de task_repository.py. */
export const SORTS = {
  due: 'Horário', priority_smart: 'Prioridade inteligente', priority: 'Nível de prioridade', title: 'Ordem alfabética',
  created: 'Criação recente', created_oldest: 'Criação antiga', updated: 'Atualização',
}

/** As tarefas que não estão na lixeira. status é uma situação, "all" para todas ou vazio para as abertas (ou as feitas, com done). */
export function tasks({ search = '', done = false, status = '', category = '', priority = '', sort = 'due' } = {}) {
  const weights = new Map(dados.list('priority').map((item) => [item.uid, item.weight]))
  const weight = (task) => weights.get(task.priority_id) ?? -1
  const words = fold(search).split(/\s+/).filter(Boolean)
  const wanted = (task) => (status === 'all' ? !task.deleted_at : status ? !task.deleted_at && task.status === status : visible(task) && (task.status === 'done') === done)
  const found = dados.list('task')
    .filter((task) => wanted(task) && (!category || task.category_id === category) && (!priority || task.priority_id === priority))
    .filter((task) => !words.length || words.every((word) => fold(`${task.title} ${task.description ?? ''} ${task.notes ?? ''}`).includes(word)))
  if ((done || status === 'done') && sort === 'due') return found.sort((a, b) => newest(a.completed_at, b.completed_at))
  const moments = new Map(found.map((task) => [task, whenOf(task)?.getTime() ?? Infinity]))
  const time = (a, b) => (moments.get(a) === moments.get(b) ? 0 : moments.get(a) - moments.get(b))
  const heavy = (a, b) => weight(b) - weight(a)
  const older = (a, b) => byText(a.created_at, b.created_at)
  return found.sort({
    due: (a, b) => time(a, b) || heavy(a, b) || older(b, a),
    priority_smart: (a, b) => URGENCY.indexOf(a.status) - URGENCY.indexOf(b.status) || heavy(a, b) || time(a, b) || older(a, b),
    priority: (a, b) => heavy(a, b) || time(a, b) || older(a, b),
    title: (a, b) => byName(a.title, b.title),
    created: (a, b) => older(b, a),
    created_oldest: older,
    updated: (a, b) => byText(b.updated_at, a.updated_at),
  }[sort] ?? ((a, b) => time(a, b)))
}

/** Separa por dia o que já está em ordem de horário. */
export function byDay(list, now = new Date()) {
  const names = ['Atrasadas', 'Hoje', 'Amanhã', 'Próximos 7 dias', 'Mais adiante', 'Sem prazo']
  const groups = Map.groupBy(list, (task) => {
    const due = dueOf(task)
    if (!due) return 'Sem prazo'
    if (due < now) return 'Atrasadas'
    const days = daysBetween(now, due)
    return names[days < 2 ? days + 1 : days < 8 ? 3 : 4]
  })
  return names.filter((name) => groups.has(name)).map((name) => [name, groups.get(name)])
}

export const EMPTY_TASK = {
  title: '', description: '', notes: '', status: 'todo', category_id: null, priority_id: null,
  icon_name: 'tasks', due_type: 'none', start_datetime: null, end_datetime: null, due_datetime: null,
  estimated_minutes: null, actual_minutes: 0, timer_enabled: 0, recurrence_rule: null, completed_at: null,
  archived_at: null, deleted_at: null, subtasks: [],
}
export const newTask = (fields) => dados.save(null, 'task', { ...EMPTY_TASK, ...fields })

/** Conclui a tarefa. Se ela se repete, cria a próxima, e a repetição passa para ela. O que volta desfaz, e `note` conta o que foi para a academia. */
export async function complete(uid, now = new Date()) {
  const { uid: _uid, ...task } = dados.find(uid)
  const recorded = await treinos.finished(task)
  const changes = [[uid, 'task', { status: 'done', completed_at: dados.utcNow(), archived_at: null }]]
  const due = dueOf(task)
  const next = task.recurrence_rule ? nextOccurrence(treinos.usualDue(task, due) ?? endOfDay(now), task.recurrence_rule, now) : null
  if (next) {
    changes[0][2].recurrence_rule = null
    const start = parse(task.start_datetime)
    const stamp = dados.utcNow()
    changes.push([null, 'task', {
      ...task, created_at: stamp, updated_at: stamp, status: 'todo', actual_minutes: 0, completed_at: null, archived_at: null,
      due_type: 'datetime', due_datetime: localIso(next), end_datetime: null,
      start_datetime: start && due ? localIso(new Date(next - (due - start))) : null,
      subtasks: (task.subtasks ?? []).map(([title]) => [title, 0]),
    }])
  }
  const saved = await dados.saveAll(changes)
  const undo = async () => {
    await treinos.forget(recorded)
    if (saved[1]) await dados.erase(saved[1])
    const { status, completed_at, archived_at = null, recurrence_rule } = task
    await dados.save(uid, 'task', { status, completed_at, archived_at, recurrence_rule })
  }
  return Object.assign(undo, { note: treinos.noteOf(recorded) })
}

export const reopen = (uid) => dados.save(uid, 'task', { status: 'todo', completed_at: null, archived_at: null })

// Categorias, prioridades, cadernos e baralhos

function free(kind, name, uid) {
  const value = String(name ?? '').trim().slice(0, 80)
  if (!value) throw new Error('Informe o nome.')
  if (dados.list(kind).some((item) => item.uid !== uid && fold(item.name) === fold(value))) throw new Error('Já existe um item com esse nome.')
  return value
}
export const rename = async (kind, uid, name) => dados.save(uid, kind, { name: free(kind, name, uid) })

/** Cria ou muda uma categoria ou prioridade. O que não vier fica como está. */
export async function saveLabel(kind, { name, color, weight }, uid = null) {
  const value = free(kind, name, uid).slice(0, 60)
  if (color !== undefined && !/^#[0-9a-f]{6}$/i.test(color)) throw new Error('A cor precisa ser como #FF79A8.')
  const heavy = kind === 'priority' && (weight !== undefined || !uid)
  const start = uid ? {} : { icon_name: kind, position: dados.list(kind).length, color: '#FF79A8', ...(kind === 'priority' && { description: '' }) }
  return dados.save(uid ?? (await dados.uidOf(kind, '', fold(value))), kind,
    { ...start, name: value, ...(color && { color }), ...(heavy && { weight: Math.max(0, Math.min(100, weight ?? 1)) }) })
}

/** As tarefas continuam, sem ela. */
export async function removeLabel(kind, uid) {
  const using = dados.list('task').filter((task) => task[`${kind}_id`] === uid)
  if (using.length) await dados.saveAll(using.map((task) => [task.uid, 'task', { [`${kind}_id`]: null }]))
  await dados.erase(uid)
}

export const removeDeck = (uid) => dados.erase(...dados.list('card').filter((item) => item.deck_id === uid).map((item) => item.uid), uid)

// Estudo

export const cards = (deck = null, archived = false) =>
  dados.list('card').filter((card) => Boolean(card.archived_at) === archived && (!deck || card.deck_id === deck) && dados.has(card.deck_id))

export const dueOnly = (list, now = new Date()) => list.filter((card) => !card.due_at || parse(card.due_at) <= now)
export const dueCards = (deck = null, now = new Date()) => dueOnly(cards(deck), now)

export function nextInterval(current, rating) {
  if (rating === 'again') return 0
  if (rating === 'hard') return Math.max(1, current)
  return Math.min(365, rating === 'good' ? Math.max(1, current * 2) : Math.max(3, current * 3))
}

export function review(card, rating) {
  const interval = nextInterval(card.interval_days ?? 0, rating)
  const now = dados.utcNow()
  const due = interval ? addDays(new Date(), interval).toISOString().slice(0, 19) + '+00:00' : now
  const mark = { flashcard_id: card.uid, rating, reviewed_at: now }
  return dados.saveAll([
    [card.uid, 'card', { interval_days: interval, due_at: due }],
    [null, 'review', mark],
  ])
}

export const reviewsToday = () =>
  reviewsSince(new Date(new Date().setHours(0, 0, 0, 0)))

function reviewsSince(moment) {
  // As datas são gravadas em UTC e no mesmo formato, e o texto já fica em ordem.
  const from = moment.toISOString().slice(0, 19)
  return dados.list('review').filter((item) => item.reviewed_at >= from).length
}

export const normalized = (text) => {
  const folded = fold(text)
  return folded.replace(/[^\p{L}\p{N}_\s+\-*/=<>%]/gu, ' ').split(/\s+/).filter(Boolean).join(' ') || folded.trim()
}

export const sameAnswer = (typed, expected) => Boolean(typed.trim()) && normalized(typed) === normalized(expected)

const shuffled = (items) => {
  const copy = [...items]
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[copy[i], copy[j]] = [copy[j], copy[i]]
  }
  return copy
}

export function choicesFor(card, all, count = 4) {
  const seen = new Set([normalized(card.back)])
  const others = []
  const pool = shuffled(all).sort((a, b) => (a.deck_id !== card.deck_id) - (b.deck_id !== card.deck_id))
  for (const item of pool) {
    const key = normalized(item.back)
    if (!seen.has(key) && normalized(item.front) !== normalized(card.front)) {
      seen.add(key)
      others.push(item.back)
    }
    if (others.length === count - 1) break
  }
  return shuffled([card.back, ...others])
}

/** Passa pelos cartões uma vez. O que for errado volta no fim até ser acertado. */
export class Round {
  constructor(cardList) {
    this.queue = shuffled(cardList)
    this.total = cardList.length
    this.missed = new Set()
    this.done = 0
  }

  get card() {
    return this.queue[0] ?? null
  }

  answer(remembered) {
    const card = this.queue.shift()
    if (remembered) this.done += 1
    else {
      this.missed.add(card.uid)
      this.queue.push(card)
    }
  }
}
