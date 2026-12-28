// Os widgets da tela inicial do Android. Aqui se tira uma foto do dia e das próximas semanas, já montadas pelo cronograma,
// e Painel.java escolhe o que mostrar em cada hora com o aplicativo fechado. O que muda no computador enquanto isso vem da
// lista dos avisos de prazo.
import * as avisos from './avisos.js'
import * as cronograma from './cronograma.js'
import * as dados from './dados.js'
import { ponte } from './ponte.js'
import temas from './temas.json' with { type: 'json' }

const MOST_TASKS = 100
const FIRE_DAYS = 3 // Mais longe que isso, sem abrir o aplicativo, a sequência já acabou.
const COLORS = ['bg', 'text', 'muted', 'primary', 'secondary', 'danger']

export async function plan(now = new Date()) {
  const first = cronograma.today(now)
  const days = Array.from({ length: avisos.DAYS }, (_, step) => cronograma.shift(first, step))
  const studies = await Promise.all(days.map((day) => avisos.studies(day, now)))
  const theme = temas[dados.get('theme')] ?? temas.dark
  return {
    since: new Date(`${first}T00:00`).getTime(),
    clock: dados.get('clock', '').slice(0, 18),
    colors: Object.fromEntries(COLORS.map((name) => [name, theme[name]])),
    items: [...avisos.deadlines(now).slice(0, MOST_TASKS), ...studies.flat()],
    fires: days.slice(0, FIRE_DAYS).map((day) => ({ day, list: cronograma.streaks({ day }).map(({ title, count, today }) => ({ title, count, today })) })),
  }
}

let told = ''

/** Entrega a foto ao Android quando ela muda. */
export async function tell() {
  const { clock, ...rest } = await plan()
  const text = JSON.stringify(rest)
  if (text === told) return
  told = text
  try {
    await ponte.widgetsSet({ clock, ...rest })
  } catch (error) {
    told = ''
    throw error
  }
}

export function start() {
  const now = () => tell().catch((error) => console.warn(error))
  let waiting
  const later = () => {
    clearTimeout(waiting)
    waiting = setTimeout(now, 2000) // Com o aplicativo na frente ninguém vê o widget, então não há pressa.
  }
  dados.onChange(later)
  document.addEventListener('visibilitychange', now)
  later()
}
