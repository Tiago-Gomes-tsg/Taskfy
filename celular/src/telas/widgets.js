import { ponte } from '../ponte.js'
import { button, card, h, warn } from '../tela.js'
import * as widgets from '../widgets.js'

export const [title, tab, parent] = ['Widgets', 'mais', 'mais']

const KINDS = [
  ['dia', 'Meu dia', 'O que vem agora e as tarefas de hoje. Estique para caber mais.'],
  ['foguinho', 'Foguinhos', 'Os dias seguidos e se falta o de hoje. Mais largo, mostra até três.'],
]
const BY_HAND = 'Na tela inicial, segure um espaço vazio, toque em Widgets e procure o Taskfy.'

export async function render(place) {
  const state = await ponte.widgetsState()
  const add = async (kind) => {
    try {
      await widgets.tell()
      if (!await ponte.widgetsAdd(kind)) warn(BY_HAND)
    } catch (error) {
      warn(error.message)
    }
  }
  place.append(...KINDS.map(([kind, name, detail]) => card(h('h2', {}, name), h('p', { class: 'mb-0' }, detail),
    state[kind] > 0 && h('p', { class: 'dica mb-0' }, 'Já está na tela inicial.'),
    state.can && h('div', { class: 'acoes' }, button('Pôr na tela inicial', () => add(kind), { kind: state[kind] ? undefined : 'primary' })))),
  h('p', { class: 'dica' }, `${state.can ? 'Também dá para pôr à mão. ' : ''}${BY_HAND}`),
  h('p', { class: 'dica' }, 'Quem olhar a tela inicial vê os nomes das suas tarefas.'))
  // Quem pôs um widget volta e já vê que deu certo.
  const back = () => document.hidden || window.dispatchEvent(new HashChangeEvent('hashchange'))
  document.addEventListener('visibilitychange', back)
  return () => document.removeEventListener('visibilitychange', back)
}
