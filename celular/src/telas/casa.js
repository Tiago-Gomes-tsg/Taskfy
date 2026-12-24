// As luzes, as tomadas e a TV da casa, pelo Home Assistant que o computador conhece.
import { fold } from '../adicionar.js'
import { ask, ready } from '../pc.js'
import { button, card, empty, h, input, row, toast } from '../tela.js'
import { chosen } from './controle.js'

export const [title, tab, parent, still] = ['Casa', 'mais', 'mais', true]

export function render(place) {
  const root = h('div', {})
  place.append(root)
  let [open, waiting, turn, drawn, wanted] = [true, 0, 0, '', '']
  const list = h('div', {})
  const search = input({ type: 'search', placeholder: 'Procurar aparelho', 'aria-label': 'Procurar aparelho', class: 'form-control mb-3', oninput: () => { wanted = fold(search.value); draw() } })
  let state = null

  const act = async (item, on) => {
    const mine = ++turn
    const next = await ask('POST', 'casa', { id: item.id, on })
    if (open && mine === turn) show(next)
    if (item.kind === 'scene') toast(`Cena ${item.name} em uso.`)
  }
  const line = (item) => row({
    title: item.name, detail: item.available ? item.kind !== 'scene' && (item.on ? 'Ligado' : 'Desligado') : 'Sem resposta',
    end: button(item.kind === 'scene' ? 'Usar' : item.on ? 'Desligar' : 'Ligar', () => act(item, !item.on), { disabled: !item.available, 'aria-label': `${item.kind === 'scene' ? 'Usar' : item.on ? 'Desligar' : 'Ligar'} ${item.name}` }),
  })
  const draw = () => list.replaceChildren(...Object.entries(state.kinds).flatMap(([kind, name]) => {
    const found = state.devices.filter((item) => item.kind === kind && fold(item.name).includes(wanted))
    return found.length ? [h('h2', { class: 'secao' }, name), h('div', { class: 'lista' }, found.map(line))] : []
  }))
  const show = (next) => {
    if (JSON.stringify(next) === drawn) return
    drawn = JSON.stringify(next)
    state = next
    if (!state.configured) {
      return void root.replaceChildren(card(h('h2', {}, 'Conecte a sua casa'),
        h('p', {}, 'Luzes, tomadas e TV inteligentes aparecem aqui pelo Home Assistant, um programa grátis que junta aparelhos de várias marcas.'),
        h('p', { class: 'text-secondary mb-0' }, `Em ${chosen().name}, abra o Taskfy em Conexão, Casa. Os passos estão lá, e o acesso fica só no computador.`)))
    }
    if (state.problem) return void root.replaceChildren(empty('lamp', 'A casa não respondeu', state.problem, button('Tentar de novo', update)))
    if (!state.devices.length) return void root.replaceChildren(empty('lamp', 'Nenhum aparelho', 'O Home Assistant respondeu, mas ainda não tem luzes, tomadas, TV, ventiladores nem cenas.'))
    search.hidden = state.devices.length <= 8
    if (!list.isConnected) root.replaceChildren(search, list)
    draw()
  }
  const later = () => {
    clearTimeout(waiting)
    if (open) waiting = setTimeout(update, 5000)
  }
  async function update() {
    const mine = turn
    if (!document.hidden) {
      try {
        const next = await ask('GET', 'casa')
        if (open && mine === turn) show(next)
      } catch { /* A próxima tentativa conta se voltou. */ }
    }
    later()
  }
  ready(root, 'lamp', () => ask('GET', 'casa'), (first) => {
    if (!open) return
    show(first)
    later()
  })
  return () => {
    open = false
    clearTimeout(waiting)
  }
}
