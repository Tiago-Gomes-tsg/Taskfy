import * as conquistas from '../conquistas.js'
import '../estudos.js'
import { h } from '../tela.js'
import { achievementList, newsCard } from './conquistas.js'

export const [title, tab, parent] = ['Conquistas de estudo', 'estudar', 'cadernos']

/** O que os estudos já renderam. As metas se medem sozinhas pelos cartões, aulas e deveres. */
export async function render(place) {
  let won = await conquistas.fresh('study')
  const box = h('div', {})
  const draw = () => box.replaceChildren(...[won.length && newsCard(won, done, () => { won = []; draw() }), achievementList('study', done)].flat().filter(Boolean))
  const done = async () => {
    won = await conquistas.fresh('study')
    draw()
  }
  draw()
  place.append(box)
}
