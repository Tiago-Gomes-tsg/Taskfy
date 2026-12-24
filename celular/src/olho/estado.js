// O que a IA está fazendo agora, para o olho mostrar. As regras são as de taskfy/ui/agent_state.py.
export const TEXTS = {
  idle: 'Em repouso', listening: 'Ouvindo', thinking: 'Pensando', speaking: 'Falando',
  waiting: 'Esperando a sua confirmação', error: 'Algo deu errado',
}
const ORDER = ['listening', 'speaking', 'waiting', 'error', 'thinking', 'idle']
const CALM = 6000

const sources = new Map()
const listeners = new Set()
let calming
export const now = { state: 'idle', agent: '', source: '', level: 0, heard: 0, where: '' }

/** Avisa a cada mudança. Devolve como parar de avisar. */
export function watch(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** `where` é a conversa que se abre ao tocar no olho. */
export function show(state, { agent, source = 'voice', where = '' } = {}) {
  if (!TEXTS[state]) throw new Error(`Estado desconhecido: ${state}`)
  const known = agent ?? sources.get(source)?.agent ?? now.agent
  sources.delete(source)
  sources.set(source, { state, agent: known, where }) // O mais novo fica por último.
  if (state === 'error') {
    clearTimeout(calming)
    calming = setTimeout(() => {
      for (const item of sources.values()) if (item.state === 'error') item.state = 'idle'
      choose()
    }, CALM)
    calming.unref?.()
  }
  choose()
}

export function level(value) {
  now.level = Math.max(0, Math.min(1, value))
  now.heard = performance.now()
}

function choose() {
  const [source, best] = [...sources].reverse().reduce((one, other) => (ORDER.indexOf(other[1].state) < ORDER.indexOf(one[1].state) ? other : one))
  const { state, agent, where } = best
  if (state === now.state && agent === now.agent && source === now.source && where === now.where) return
  Object.assign(now, { state, agent, source, where })
  for (const listener of listeners) listener()
}
