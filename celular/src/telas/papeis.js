// Os papéis de parede do Wallpaper Engine do computador.
import { fold } from '../adicionar.js'
import { ask, picture, ready } from '../pc.js'
import { button, card, chips, empty, h, iconButton, input, longList, toast } from '../tela.js'

export const [title, tab, parent, still] = ['Papel de parede', 'mais', 'mais', true]
let search = ''
let monitor = 0
let kind = ''
const KINDS = [['', 'Todos'], ['scene', 'Cenas'], ['video', 'Vídeos'], ['web', 'Páginas']]

export function render(place) {
  const root = h('div', {})
  place.append(root)
  const load = () => ask('GET', `papeis?monitor=${monitor}`)
  ready(root, 'image', load, (first) => {
    let state = first
    const list = h('div', {})
    const top = h('div', {})
    const kinds = h('div', {})
    const act = async (action, done, id) => {
      const answer = await ask('POST', 'papeis', { action, id, monitor })
      show(answer)
      toast(done)
    }
    const pick = async (index) => { monitor = index; show(await load()) }
    const show = (next) => {
      state = next
      top.replaceChildren(...[
        state.screens > 1 && chips('Tela', Array.from({ length: state.screens }, (_, index) => [index, `Tela ${index + 1}`]), monitor, pick),
        !state.open && card(h('p', {}, 'O Wallpaper Engine está fechado no computador.'),
          button('Abrir', () => act('start', 'Abrindo o Wallpaper Engine. Ele leva alguns segundos.'), { kind: 'primary', icon: 'play', class: 'btn btn-primary w-100' })),
        state.open && h('div', { class: 'controles mt-0 mb-3' },
          iconButton('Parar a animação', 'pause', () => act('pause', 'Papel de parede pausado.')),
          iconButton('Continuar a animação', 'play', () => act('play', 'Papel de parede em movimento.')),
          button('Sortear', () => act('random', 'Papel de parede sorteado.'), { icon: 'restore' })),
        state.open && h('div', { class: 'acoes mt-0 mb-3' },
          button('Tirar o som', () => act('mute', 'Papel de parede sem som.')),
          button('Ligar o som', () => act('unmute', 'Som do papel de parede ligado.'))),
      ].filter(Boolean))
      draw()
    }
    const draw = () => {
      const found = state.wallpapers.filter((item) => (!kind || item.kind === kind) && fold(item.title).includes(fold(search)))
      kinds.replaceChildren(chips('Tipo', KINDS, kind, (key) => { kind = key; draw() }))
      found.sort((a, b) => (b.id === state.used) - (a.id === state.used))
      list.replaceChildren(found.length
        ? longList(found, (item) => tile(item, state, () => act('use', `Em uso: ${item.title}`, item.id)), 'mosaico')
        : empty('image', 'Nada encontrado', search ? 'Nenhum papel de parede tem esse nome.' : 'Os papéis de parede do Wallpaper Engine aparecem aqui.'))
    }
    root.replaceChildren(top, h('div', { class: 'mb-2' }, input({ type: 'search', placeholder: 'Procurar papel de parede', 'aria-label': 'Procurar papel de parede', value: search, oninput: (event) => { search = event.target.value; draw() } })), kinds, list)
    show(first)
  })
}

function tile(item, state, use) {
  const used = item.id === state.used
  const place = button(used ? `Em uso: ${item.title}` : item.title, use, { class: 'figura', 'aria-pressed': String(used), disabled: !state.open || used })
  place.prepend(picture('wallpaper', item.id, 'image'))
  return place
}
