// A conta da pessoa: nome, foto e nível. O nome e a foto vão para todos os aparelhos, no registro `profile`.
// O nível é o de taskfy/core/services/gamification_service.py: mude nos dois. testes/contas.test.js compara os dois lados.
import * as conexao from './conexao.js'
import * as dados from './dados.js'
import { addDays, dayKey, parse } from './tempo.js'

const UNNAMED = 'Usuário Taskfy'
export const LONGEST = 80
export const SIDE = 384
export const MOST = 200_000 // Letras. O mesmo limite está em profile_service.py.

const DRAFT = 'perfil' // O que foi escolhido antes de conhecer o registro dos outros aparelhos.
const record = () => ({ ...dados.list('profile')[0], ...dados.get(DRAFT) })

/** Um registro incompleto daqui ganharia do completo de lá. Por isso a escolha espera o primeiro computador. */
async function save(changes) {
  if (dados.list('profile').length) await dados.save(await dados.uidOf('profile'), 'profile', changes)
  else {
    await dados.set(DRAFT, { ...dados.get(DRAFT), ...changes })
    conexao.changed()
  }
}

async function settle() {
  const draft = dados.get(DRAFT)
  if (!draft || !dados.list('profile').length) return
  await save(draft)
  await dados.set(DRAFT, null)
}
export const start = () => conexao.afterSync.add(settle)

/** Vazio enquanto a pessoa não escolheu um nome. */
export function name() {
  const found = String(record().name ?? '').trim()
  return found === UNNAMED ? '' : found
}

/** O endereço para mostrar a foto, ou nulo. O que veio estragado de outro aparelho não aparece. */
export function photo() {
  const image = record().photo
  return image && image.length <= MOST && /^\/9j\/[A-Za-z0-9+/]+={0,2}$/.test(image) ? `data:image/jpeg;base64,${image}` : null
}

export async function rename(text) {
  const clean = text.trim().replace(/\s+/g, ' ').slice(0, LONGEST)
  if (!clean) throw new Error('Escreva o seu nome.')
  await save({ name: clean })
}

/** `picture` é um JPEG em data:, ou nulo para tirar a foto. */
export async function setPhoto(picture) {
  const image = picture?.replace(/^data:image\/jpeg;base64,/, '') ?? ''
  if (picture && (!image.startsWith('/9j/') || image.length > MOST)) throw new Error('Não foi possível usar esta foto.')
  await save({ photo: image })
}

function streak(days) {
  let day = new Date()
  if (!days.has(dayKey(day))) day = addDays(day, -1)
  let count = 0
  for (; days.has(dayKey(day)); day = addDays(day, -1)) count += 1
  return count
}

const YEAR = 365
const daysOf = (moments) => new Set(moments.map((moment) => dayKey(parse(moment))))

export function level() {
  const done = dados.list('task').filter((task) => !task.deleted_at && task.completed_at)
  const focus = new Map()
  for (const item of dados.list('focus')) {
    if (!['stopped', 'completed'].includes(item.state)) continue
    const day = dayKey(parse(item.started_at))
    focus.set(day, (focus.get(day) ?? 0) + (item.elapsed_seconds ?? 0))
  }
  const lately = [...focus].sort(([a], [b]) => (a < b ? 1 : -1)).slice(0, YEAR)
  const reviews = dados.list('review')
  // Os livros ficam no computador. Vale o que tem mais, porque cada um conta os seus.
  const books = Math.max(0, ...Object.values(dados.get('files', {})).map((files) => files.filter((file) => file.folder === 'Estante').length))
  const streaks = [daysOf(done.map((task) => task.completed_at)), new Set(lately.filter(([, seconds]) => seconds).map(([day]) => day)), daysOf(reviews.map((item) => item.reviewed_at))].map(streak)
  const points = done.length * 10 + Math.floor(lately.reduce((sum, [, seconds]) => sum + seconds, 0) / 300)
    + dados.list('card').filter((card) => !card.archived_at).length * 2 + reviews.length * 3 + books * 15 + streaks.reduce((sum, days) => sum + days, 0) * 5
  return { level: Math.floor(points / 100) + 1, points, into: points % 100, streak: Math.max(...streaks) }
}
