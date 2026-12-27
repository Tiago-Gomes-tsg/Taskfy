// As conquistas de todas as áreas e o desfazer, iguais às de taskfy/core/services/achievement_service.py.
// Uma fonte calcula as dela a partir dos dados, e nada é guardado: corrigir os dados corrige as conquistas.
// As outras são metas, ganhas sozinhas quando a medida chega lá, ou à mão quando não têm medida.
import { fold } from './adicionar.js'
import * as dados from './dados.js'

const KIND = 'achievement'
export const AREAS = { study: 'Estudo', gym: 'Academia', tasks: 'Tarefas', life: 'Vida' }
const MOST = 1_000_000_000

const measuresByKey = new Map()
const sources = new Map()
const seen = new Map()

/** { key, area, title, unit, value(subject), subjects() }. A chave é igual no computador. */
export const addMeasure = (measure) => { measuresByKey.set(measure.key, measure) }
/** `list` devolve as conquistas da área, e `undo(conquista, valor)` corrige os dados. */
export const addSource = (area, list, undo) => { sources.set(area, { list, undo }) }
export const measures = (area = null) => [...measuresByKey.values()].filter((item) => !area || item.area === area)

export const numberText = (value) => value.toLocaleString('pt-BR', { maximumFractionDigits: 2 })
const round = (value) => Math.round(value * 100) / 100
const goals = (area = null) => dados.list(KIND).filter((item) => !area || item.area === area).sort((a, b) => a.created_at.localeCompare(b.created_at))
const valueOf = (goal) => {
  const measure = measuresByKey.get(goal.measure)
  return measure ? measure.value(goal.subject) - goal.start : 0
}

/** Quais metas mudaram com o que já foi feito. Só `settle` grava. */
function judged(goal) {
  if (goal.earned_at || !goal.measure) return goal
  const value = valueOf(goal)
  let held = goal.held ?? null
  if (held !== null && value < held) held = value < goal.target ? null : value // O engano foi corrigido.
  if (value >= goal.target && (held === null || value > held)) return { ...goal, held: null, earned_at: dados.utcNow() }
  return held === (goal.held ?? null) ? goal : { ...goal, held }
}

/** Dá as metas que chegaram ao fim. Chame antes de mostrar e depois de cada ação. */
export async function settle(area = null) {
  const changed = goals(area).map((goal) => [goal, judged(goal)]).filter(([before, now]) => before !== now)
  if (changed.length) await dados.saveAll(changed.map(([{ uid }, { held, earned_at }]) => [uid, KIND, { held, earned_at }]))
}

function shown(goal) {
  const measure = measuresByKey.get(goal.measure)
  const value = goal.earned_at ? 0 : Math.max(0, valueOf(goal))
  const about = measure ? measure.title + (goal.subject ? ` em ${goal.subject}` : '') : ''
  return {
    mark: `goal.${goal.uid}`, area: goal.area, title: goal.title, detail: goal.detail || about, earned_at: goal.earned_at ?? null,
    progress: goal.earned_at ? 1 : goal.measure && goal.target > 0 ? Math.min(1, value / goal.target) : 0,
    progressText: goal.earned_at ? '' : goal.measure
      ? `${numberText(value)} de ${numberText(goal.target)}${measure?.unit ? ` ${measure.unit}` : ''}` : 'Você marca quando conseguir',
    undo: goal.earned_at ? 'Ela volta para as metas em andamento.' : '', fix: null, uid: goal.uid, byHand: !goal.measure,
  }
}

/** Da mais nova para a mais antiga. */
export const earned = (area = null) => [
  ...goals(area).filter((goal) => goal.earned_at).map(shown),
  ...[...sources].filter(([name]) => !area || name === area).flatMap(([, { list }]) => list()),
].sort((a, b) => (b.earned_at ?? '').localeCompare(a.earned_at ?? ''))

/** As metas em andamento, da mais perto para a mais longe. */
export const waiting = (area = null) => goals(area).filter((goal) => !goal.earned_at).map(shown).sort((a, b) => b.progress - a.progress)

/** As ganhas desde a última pergunta. Pergunte ao abrir a tela, para não comemorar o que veio de outro aparelho. */
export async function fresh(area) {
  const before = seen.get(area)
  const open = new Set(waiting(area).map((item) => item.mark))
  await settle(area)
  const now = earned(area)
  seen.set(area, new Set(now.map((item) => item.mark)))
  return now.filter((item) => (before ? !before.has(item.mark) : open.has(item.mark)))
}

export async function create({ area, title, detail = '', measure = '', target = 1, subject = '', fromNow = false, earned: won = false }) {
  title = title.trim().split(/\s+/).join(' ')
  detail = detail.trim()
  if (!Object.hasOwn(AREAS, area)) throw new Error('Escolha a área da conquista.')
  if (!title || title.length > 80 || detail.length > 300) throw new Error('Escreva um nome de até 80 letras e uma descrição de até 300.')
  if (goals(area).some((goal) => fold(goal.title) === fold(title))) throw new Error('Já existe uma conquista com esse nome.')
  let start = 0
  if (measure) {
    const found = measuresByKey.get(measure)
    if (found?.area !== area) throw new Error(`Medidas desta área: ${measures(area).map((item) => item.key).join(', ') || 'nenhuma'}.`)
    subject = found.subjects ? found.subjects().find((name) => fold(name) === fold(subject)) : ''
    if (subject === undefined) throw new Error(`Escolha do que contar em ${found.title}.`)
    if (!(target > 0 && target <= MOST)) throw new Error('A meta precisa ser maior que zero.')
    const now = found.value(subject)
    start = fromNow ? now : 0
    if (now - start >= target && !won) throw new Error(`Você já passou dessa meta: hoje está em ${numberText(now)}.`)
  }
  return dados.save(null, KIND, { area, title, detail, measure, subject: subject.trim(), target: round(target), start, held: null, earned_at: won ? dados.utcNow() : null })
}

export async function give(uid) {
  if (dados.find(uid)?.measure) throw new Error('Esta conquista é ganha sozinha, quando a meta é alcançada.')
  await dados.save(uid, KIND, { earned_at: dados.utcNow() })
}

export const remove = (uid) => dados.erase(uid)

/** O que as metas contam mudou de nome. */
export async function renameSubject(area, old, name) {
  const found = goals(area).filter((goal) => goal.subject && fold(goal.subject) === fold(old))
  if (found.length) await dados.saveAll(found.map(({ uid }) => [uid, KIND, { subject: name }]))
}

/** Desfaz uma ganha por engano. `value` é o número certo, quando `item.fix` pede. */
export async function undo(item, value = null) {
  if (!item.undo) throw new Error('Esta conquista não pode ser desfeita.')
  seen.get(item.area)?.delete(item.mark) // Ganhar de novo volta a ser novidade.
  if (!item.uid) {
    await sources.get(item.area).undo(item, value)
    // As metas que o mesmo engano tinha dado.
    const lost = goals(item.area).filter((goal) => goal.earned_at && measuresByKey.has(goal.measure) && valueOf(goal) < goal.target)
    for (const goal of lost) seen.get(item.area)?.delete(`goal.${goal.uid}`)
    if (lost.length) await dados.saveAll(lost.map(({ uid }) => [uid, KIND, { earned_at: null }]))
    return
  }
  const goal = dados.find(item.uid)
  if (!goal) throw new Error('Esta conquista não existe mais.')
  await dados.save(item.uid, KIND, { earned_at: null, held: goal.measure ? valueOf(goal) : null })
}
