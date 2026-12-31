// Os avisos de prazo deste celular. Aqui se faz a lista do que tem hora, e o Android avisa com o aplicativo fechado, sem
// internet e sem o computador: veja Avisos.java, e Lembretes.java para as regras de quando avisar. O que muda no computador
// enquanto o aplicativo está fechado chega pela ligação (taskfy/link/reminders.py).
import * as cronograma from './cronograma.js'
import * as dados from './dados.js'
import * as foco from './foco.js'
import { ponte } from './ponte.js'
import * as regras from './regras.js'
import { parse } from './tempo.js'

/** Os mesmos limites do computador, em minutos. */
export const [LEAST, MOST] = [5, 1440]
const USUAL = { on: true, lead: 15 }
export const DAYS = 14 // Quantos dias de estudo ficam prontos para quem não abre o aplicativo.
const REMIND_AT = 20 // A hora do foguinho, como em schedule_service.py.
const MOST_ITEMS = 500
// O que acabou de começar continua na lista: o Android pode atrasar um pouco, e tirar daqui apaga o aviso que está na tela.
const [STARTED, FIRE] = [30 * 60_000, 3 * 3_600_000]

export const choices = () => ({ ...USUAL, ...dados.get('reminders', {}) })

/** As tarefas abertas com prazo, a mais próxima primeiro. */
export function deadlines(now = new Date()) {
  const sessions = dados.list('study_session')
  // A tarefa de um estudo não avisa o prazo dela: o cronograma avisa a hora de começar.
  const quiet = new Set(sessions.map((one) => one.task_id).filter(Boolean))
  return dados.list('task').filter((task) => regras.visible(task) && task.status !== 'done' && !quiet.has(task.uid) && regras.dueOf(task))
    .map((task) => ({ id: task.uid, version: dados.versionOf(task.uid), kind: 'task', at: regras.dueOf(task).getTime(), title: task.title }))
    .sort((a, b) => Math.abs(a.at - now) - Math.abs(b.at - now)).slice(0, MOST_ITEMS)
}

/** Os estudos de um dia que ainda não foram feitos nem pulados. */
export async function studies(day, now = new Date()) {
  const open = cronograma.agenda(day, now).filter((one) => !one.done_at && !one.skipped_at)
  return Promise.all(open.map(async (one) => {
    const at = new Date(`${day}T00:00`)
    at.setMinutes(one.start)
    const id = one.task_id ?? await dados.uidOf('task', one.mark)
    return { id, version: dados.versionOf(id), kind: 'study', at: at.getTime(), minutes: one.minutes, title: cronograma.titleOf(one) }
  }))
}

/** O que tem hora: tarefas, estudos, o foco de agora e os foguinhos que faltam. */
export async function plan(now = new Date()) {
  const items = deadlines(now)
  const first = cronograma.today(now)
  for (let step = 0; step < DAYS; step += 1) {
    items.push(...(await studies(cronograma.shift(first, step), now)).filter((one) => one.at >= now - STARTED))
  }
  const session = foco.session()
  if (session?.estimated_minutes && !session.paused_at) {
    const at = parse(session.started_at).getTime() + (session.pause_seconds + session.estimated_minutes * 60) * 1000
    if (at > now - STARTED) items.push({ id: 'focus', version: '', kind: 'focus', at, minutes: session.estimated_minutes, title: '' })
  }
  const fires = []
  // Mais longe que isso, sem abrir o aplicativo, a sequência já acabou.
  for (let step = 0; step < 3; step += 1) {
    const day = cronograma.shift(first, step)
    const at = new Date(`${day}T${REMIND_AT}:00`)
    const waiting = cronograma.streaks({ day }).filter((one) => one.today === 'due' && one.count > 1)
    if (!waiting.length || at < now - FIRE) continue
    const best = waiting.reduce((a, b) => (b.count > a.count ? b : a))
    fires.push({ at: at.getTime(), title: `${best.title}: ${best.count} dias seguidos`, text: 'Falta o de hoje para o foguinho não apagar.' })
  }
  return { items, fires }
}

let told = ''

/** Entrega a lista ao Android quando ela muda. Desligado, ele não fica com nenhuma tarefa. `ask` pede a permissão antes. */
export async function tell(ask = false) {
  const { on, lead } = choices()
  const list = on ? { on, lead, ...(await plan()) } : { on, items: [], fires: [] }
  // O Android pergunta uma vez, e só quando existe algo para avisar.
  const first = on && list.items.length > 0 && !dados.get('remindersAsked')
  const text = JSON.stringify(list)
  if (text === told && !ask && !first) return
  told = text
  try {
    await ponte.remindersSet(on ? { ...list, clock: dados.get('clock', '').slice(0, 18) } : list, ask || first)
    if (first) await dados.set('remindersAsked', true)
  } catch (error) {
    told = ''
    throw error
  }
}

export async function choose(changes) {
  const next = { ...choices(), ...changes }
  if (!Number.isInteger(next.lead) || next.lead < LEAST || next.lead > MOST) throw new Error(`A antecedência vai de ${LEAST} a ${MOST} minutos.`)
  await dados.set('reminders', next)
  await tell(Boolean(changes.on))
}

/** O que o Android está impedindo. `blocks`: nenhum aviso aparece enquanto isso não mudar. */
export function problems(state) {
  const found = []
  const add = (page, blocks, title, detail) => found.push({ page, blocks, title, detail })
  if (!state.shows) add('notices', true, 'As notificações do Taskfy estão desligadas', 'Toque para permitir. Sem isso, nada aparece.')
  else if (!state.channel) add('notices', true, 'A categoria Avisos de prazo está desligada', 'Toque e ligue Avisos de prazo na lista.')
  if (state.restricted) add('taskfy', true, 'O Android proibiu o Taskfy em segundo plano', 'Toque, abra Bateria e escolha Sem restrições ou Otimizado.')
  if (!state.exact) add('exact', false, 'Os avisos podem atrasar', 'Toque e permita Alarmes e lembretes, para eles saírem na hora certa.')
  if (state.quiet) add('quiet', false, 'O Não perturbe está ligado', 'Os avisos chegam, mas sem som. Toque para ver.')
  if (!state.free && !state.restricted) add('battery', false, 'O limite de bateria está ligado', 'Em alguns celulares ele atrasa ou corta avisos. Toque para tirar o limite.')
  return found
}

/** As telas que um aviso ou um widget abre. */
export const PAGES = ['tarefas', 'cronograma', 'foco', 'hoje', 'academia']

export function start() {
  // Quem toca em um aviso ou em um widget cai na tela dele.
  ponte.onOpen(({ page }) => { if (PAGES.includes(page)) location.hash = `#/${page}` })
  let waiting
  const later = () => {
    clearTimeout(waiting)
    waiting = setTimeout(() => tell().catch((error) => console.warn(error)), 700)
  }
  dados.onChange(later)
  foco.onChange(later)
  // Ao sair e ao voltar: o dia pode ter virado, e o que acabou de mudar precisa ir antes de a página parar.
  document.addEventListener('visibilitychange', () => tell().catch((error) => console.warn(error)))
  later()
}
