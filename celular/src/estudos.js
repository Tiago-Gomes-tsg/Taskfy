// Aulas da pasta de materiais, dever de casa e o que já foi estudado.
// Segue material_service.py, homework_service.py e study_review.py.
import { fold } from './adicionar.js'
import { addMeasure } from './conquistas.js'
import * as dados from './dados.js'
import * as regras from './regras.js'
import { addDays, localIso, parse } from './tempo.js'

export const HOMEWORK = { exercises: 'Exercícios', cards: 'Cartões', lesson: 'Videoaula', reading: 'Leitura' }
export const MINUTES = { exercises: 40, cards: 10, lesson: 45, reading: 30 }
const DAYS_AHEAD = 7
const MOST_MINUTES = 600
const SEEN_AT = 0.95

/** Os horários livres de um dia, ditos pelo cronograma: { start, end, label, light }. */
export const schedule = { freeSlots: () => [] }

// Materiais

const parts = (name) => fold(name).split(/(\d+)/).filter(Boolean)
/** Aula 2 vem antes de Aula 10. */
export function naturalOrder(a, b) {
  const [first, second] = [parts(a), parts(b)]
  for (let index = 0; index < Math.min(first.length, second.length); index += 1) {
    const [one, two] = [first[index], second[index]]
    if (one === two) continue
    const [digitsOne, digitsTwo] = [/^\d/.test(one), /^\d/.test(two)]
    if (digitsOne && digitsTwo && Number(one) !== Number(two)) return Number(one) - Number(two)
    if (digitsOne !== digitsTwo) return digitsOne ? -1 : 1
    if (one !== two) return one < two ? -1 : 1
  }
  return first.length - second.length
}

const nameOf = (key) => key.split('/').pop()
export const titleOf = (item) => nameOf(item.key).replace(/(.)\.[^.]*$/, '$1')
export const courseOf = (item) => item.key.split('/').slice(0, -1).join('/')
/** O computador guarda 0 ou 1. */
export const forAi = (item) => item.for_ai === undefined || Boolean(item.for_ai)

export function courses() {
  const groups = Map.groupBy(dados.list('material'), courseOf)
  return [...groups].sort(([a], [b]) => naturalOrder(a, b)).map(([name, items]) => [name, items.sort((a, b) =>
    (a.position ?? Infinity) === (b.position ?? Infinity) ? naturalOrder(titleOf(a), titleOf(b)) : (a.position ?? Infinity) - (b.position ?? Infinity))])
}
export const lessonsOf = (course) => (courses().find(([name]) => name === course)?.[1] ?? []).filter((item) => item.kind === 'video')
export function nextOf(item) {
  const all = lessonsOf(courseOf(item))
  const at = all.findIndex((other) => other.uid === item.uid)
  return at < 0 ? undefined : all[at + 1]
}
export const byKey = (key) => (key ? dados.list('material').find((item) => item.key === key) : undefined)

export const markSeen = (uid, seen) => dados.save(uid, 'material', { seen_at: seen ? dados.utcNow() : null, ...(seen && { stopped_at: 0 }) })

export async function keepPlace(uid, seconds, length) {
  const item = dados.find(uid)
  if (!item) return
  if (seconds < length * SEEN_AT) return dados.save(uid, 'material', { stopped_at: Math.floor(seconds) })
  if (!item.seen_at) return markSeen(uid, true)
}

/** Vale para o arquivo e para toda fonte lida dele. */
export async function setForAi(item, allowed) {
  const value = Number(allowed)
  const sources = dados.list('source').filter((source) => source.material === item.key)
  await dados.saveAll([[item.uid, 'material', { for_ai: value }], ...sources.map(({ uid }) => [uid, 'source', { for_ai: value }])])
}
export const setSourceForAi = (source, allowed) => {
  const item = byKey(source.material)
  return item ? setForAi(item, allowed) : dados.save(source.uid, 'source', { for_ai: Number(allowed) })
}

/** Os arquivos sem os que a pessoa guardou só para ela. */
export function openToAi(items) {
  const kept = dados.list('material').filter((item) => !forAi(item))
  const [hashes, names] = [new Set(kept.map((item) => item.sha256).filter(Boolean)), new Set(kept.filter((item) => !item.sha256).map((item) => nameOf(item.key)))]
  return items.filter((item) => !hashes.has(item.sha256) && !names.has(item.name))
}

export function momentText(seconds) {
  const [hours, minutes, rest] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, String(Math.floor(seconds) % 60).padStart(2, '0')]
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`
}
/** O segundo dito por um lugar como 1:02:03, ou null quando é uma página. */
export const momentOf = (place) => (/^(\d+:)?\d{1,2}:\d\d$/.test(place ?? '') ? place.split(':').reduce((sum, piece) => sum * 60 + Number(piece), 0) : null)

// Dever de casa

/** Do prazo mais perto para o mais longe, com a tarefa em `task`. */
export const homework = (notebook = null) => dados.list('homework')
  .filter((item) => !notebook || item.notebook_id === notebook)
  .map((item) => ({ ...item, task: dados.find(item.task_id) }))
  .filter((item) => item.task && regras.visible(item.task))
  .sort((a, b) => (regras.dueOf(a.task)?.getTime() ?? Infinity) - (regras.dueOf(b.task)?.getTime() ?? Infinity))
export const isDone = (item) => item.task.status === 'done'
export const isLate = (item) => !isDone(item) && regras.dueOf(item.task) < new Date() && Boolean(regras.dueOf(item.task))
export const startOf = (item) => parse(item.task.start_datetime) ?? regras.dueOf(item.task)

const times = (start, minutes) => ({
  due_type: 'datetime', start_datetime: localIso(start), due_datetime: localIso(new Date(start.getTime() + minutes * 60_000)), end_datetime: null })

export async function give(notebook, kind, start, { minutes = 0, what = '', material = null } = {}) {
  const found = dados.find(notebook)
  if (!found) throw new Error('Escolha o caderno.')
  if (!Object.hasOwn(HOMEWORK, kind)) throw new Error('Escolha o tipo do dever de casa.')
  if (kind === 'lesson' && !material) throw new Error('Escolha a videoaula.')
  if (!(start instanceof Date) || Number.isNaN(start.getTime())) throw new Error('Escolha o dia e a hora.')
  const length = Math.round(Number(minutes)) || MINUTES[kind]
  if (!(length >= 1 && length <= MOST_MINUTES)) throw new Error(`A duração vai de 1 a ${MOST_MINUTES} minutos.`)
  what = what.trim().split(/\s+/).join(' ')
  const title = `${HOMEWORK[kind]}: ${material ? titleOf(material) : found.name}${what && what.length <= 80 ? `, ${what}` : ''}`.slice(0, 180)
  const task = await regras.newTask({
    title, description: `Dever de casa do caderno ${found.name}.${what ? `\n${what}` : ''}`, icon_name: 'notebook', estimated_minutes: length, ...times(start, length) })
  return dados.save(null, 'homework', { task_id: task, notebook_id: notebook, kind, material: material?.key ?? '' })
}

export function changeTime(item, start) {
  if (Number.isNaN(start.getTime())) throw new Error('Escolha o dia e a hora.')
  return dados.save(item.task_id, 'task', times(start, item.task.estimated_minutes || MINUTES[item.kind] || 30))
}
export const setDone = (item, done) => (done ? regras.complete(item.task_id) : regras.reopen(item.task_id))
export const removeHomework = (item) => dados.save(item.task_id, 'task', { deleted_at: dados.utcNow() })

/** Os próximos horários livres. Um intervalo curto fora de casa serve só para cartões. */
export function suggest(kind, minutes = 0) {
  const length = (Number(minutes) || MINUTES[kind] || 30) * 60_000
  const found = []
  for (let ahead = 0; ahead < DAYS_AHEAD; ahead += 1) {
    const day = addDays(new Date(), ahead)
    const slots = schedule.freeSlots(day).filter((slot) => kind === 'cards' || !slot.light)
    if (kind === 'cards') slots.sort((a, b) => Number(Boolean(b.light)) - Number(Boolean(a.light)) || a.start - b.start)
    for (const slot of slots) {
      const start = new Date(Math.max(slot.start, Math.ceil((Date.now() + 600_000) / 300_000) * 300_000))
      if (slot.end - start >= length) found.push({ start, label: slot.label ?? '', light: Boolean(slot.light) })
    }
  }
  return found
}
/** Sem cronograma: amanhã, no almoço para cartões e à noite para o resto. */
export function usualTime(kind) {
  const day = addDays(new Date(), 1)
  day.setHours(...(kind === 'cards' ? [12, 30] : [19, 0]), 0, 0)
  return day
}

// O que já foi estudado. As mesmas medidas existem no computador.

const same = (name, wanted) => !wanted || fold(name ?? '') === fold(wanted)
function reviews(deck, right) {
  const inside = new Map(dados.list('card').map((card) => [card.uid, dados.find(card.deck_id)?.name]))
  return dados.list('review').filter((item) => inside.get(item.flashcard_id) !== undefined && same(inside.get(item.flashcard_id), deck) && (!right || item.rating !== 'again')).length
}
const ofNotebook = (item, name) => same(dados.find(item.notebook_id)?.name, name)
const names = (kind) => () => dados.list(kind).map((item) => item.name).sort((a, b) => a.localeCompare(b, 'pt-BR'))

addMeasure({ key: 'study.reviews', area: 'study', title: 'Cartões revisados', unit: 'cartões', value: (deck) => reviews(deck, false), subjects: names('deck') })
addMeasure({ key: 'study.right', area: 'study', title: 'Cartões lembrados', unit: 'cartões', value: (deck) => reviews(deck, true), subjects: names('deck') })
addMeasure({ key: 'study.lessons', area: 'study', title: 'Aulas vistas', unit: 'aulas', subjects: names('notebook'),
  value: (name) => dados.list('material').filter((item) => item.kind === 'video' && item.seen_at && ofNotebook(item, name)).length })
addMeasure({ key: 'study.homework', area: 'study', title: 'Deveres de casa feitos', unit: 'deveres', subjects: names('notebook'),
  value: (name) => homework().filter((item) => isDone(item) && ofNotebook(item, name)).length })

/** Como vão os estudos, em poucas palavras, para gastar poucos tokens. */
export function progress() {
  const from = addDays(new Date(), -30).toISOString()
  const recent = dados.list('review').filter((item) => item.reviewed_at >= from)
  const [perCard, missed] = [Map.groupBy(recent, (item) => item.flashcard_id), new Map()]
  const lines = dados.list('deck').slice(0, 40).map((deck) => {
    const cards = regras.cards(deck.uid)
    const done = cards.flatMap((card) => perCard.get(card.uid) ?? [])
    for (const card of cards) {
      const wrong = (perCard.get(card.uid) ?? []).filter((item) => item.rating === 'again').length
      if (wrong) missed.set(card.front, wrong)
    }
    const right = done.filter((item) => item.rating !== 'again').length
    return `Baralho ${deck.name}: ${cards.length} cartões, ${done.length} revisões em 30 dias, ${done.length ? `${Math.round(100 * right / done.length)}% lembrados` : 'nunca revisado'}`
  })
  const hard = [...missed].sort((a, b) => b[1] - a[1]).slice(0, 8)
  if (hard.length) lines.push(`Cartões mais errados: ${hard.map(([front, times]) => `${front.slice(0, 90)} (${times}x)`).join('; ')}`)
  for (const [name] of courses()) {
    const lessons = lessonsOf(name).filter(forAi)
    if (lessons.length) lines.push(`Curso ${name || 'Sem curso'}: ${lessons.filter((item) => item.seen_at).length} de ${lessons.length} aulas vistas`)
  }
  const all = homework()
  if (all.length) lines.push(`Deveres de casa: ${all.filter(isDone).length} feitos, ${all.filter((item) => !isDone(item)).length} abertos, ${all.filter(isLate).length} atrasados`)
  return lines.join('\n') || 'Ainda não há estudos registrados.'
}

