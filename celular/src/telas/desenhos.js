// Os desenhos de como fazer cada exercício. São os mesmos arquivos do computador e já vêm no aplicativo.
import * as academia from '../academia.js'
import { h, select, sheet } from '../tela.js'

const files = import.meta.glob('../../../taskfy/resources/exercicios/*.png', { query: '?url', import: 'default', eager: true })
const single = new Set(['plank', 'side-plank', 'wall-sit']) // Quem fica parado tem uma posição só.

/** Uma posição, na cor do texto do tema. O arquivo tem as duas lado a lado. */
function position(drawing, index) {
  const total = single.has(drawing.key) ? 1 : 2
  const mask = `url("${files[`../../../taskfy/resources/exercicios/${drawing.key}.png`]}") ${index * 100}% 0 / ${total * 100}% 100% no-repeat`
  return h('span', { class: 'posicao', style: `-webkit-mask:${mask};mask:${mask}` })
}
const positions = (drawing) => (single.has(drawing.key) ? [0] : [0, 1])

/** Para as listas: só o fim do movimento, que é o que mais diz qual é o exercício. */
export const small = (drawing) => h('span', { class: 'foto desenho' }, position(drawing, positions(drawing).at(-1)))

/** Início e fim lado a lado. Tocar mostra grande. */
export const strip = (drawing, name) => h('button', { type: 'button', class: 'desenho movimento', 'aria-label': `Ver como fazer ${name}: ${drawing.about}`, onclick: () => show(drawing, name) },
  positions(drawing).map((index) => position(drawing, index)))

function show(drawing, name) {
  const titles = single.has(drawing.key) ? ['Fique nesta posição'] : drawing.turns ? ['Posição 1', 'Posição 2'] : ['Início', 'Fim']
  const about = drawing.about[0].toUpperCase() + drawing.about.slice(1)
  sheet(name, h('div', { class: 'desenho posicoes' }, positions(drawing).map((index) => h('figure', { class: 'm-0' }, position(drawing, index), h('figcaption', { class: 'text-center fw-semibold' }, titles[index])))),
    h('p', { class: 'mt-3 mb-2' }, drawing.name === name ? about : `${drawing.name}. ${about}`),
    h('p', { class: 'text-secondary m-0' }, 'Desenho de Everkinetic e Bryl Lim, licença CC BY-SA 4.0'))
}

/** Escolhe o desenho de um exercício. Sozinho, é o que tem o nome dele. */
export function drawingPicker(exercise, name) {
  const all = [...academia.drawings.values()].sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'))
  const element = select([['', ''], [academia.NO_DRAWING, 'Sem desenho'], ...all.map((item) => [item.key, item.name])], exercise?.drawing ?? '')
  const preview = h('div', { class: 'mb-3' })
  const update = () => {
    const same = academia.drawingByName(name.value)
    element.options[0].textContent = `Pelo nome: ${same?.name ?? 'nenhum'}`
    const shown = academia.drawingOf({ name: name.value, drawing: element.value })
    preview.replaceChildren(...(shown ? [strip(shown, shown.name)] : []))
  }
  name.addEventListener('input', update)
  element.addEventListener('change', update)
  update()
  return { element, preview, value: () => element.value }
}
