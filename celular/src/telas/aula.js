import * as conexao from '../conexao.js'
import * as conquistas from '../conquistas.js'
import * as dados from '../dados.js'
import * as estudos from '../estudos.js'
import { button, empty, h, toast } from '../tela.js'
import { fileOf } from './materiais.js'
import { ask } from './deveres.js'
import { pause } from './musica.js'

export const [tab, full, still] = ['estudar', true, true]
export const title = (uid) => (dados.find(uid) ? estudos.titleOf(dados.find(uid)) : 'Aula')
export const parent = (uid, second) => {
  const item = dados.find(uid)
  if (!item) return 'materiais'
  return second !== undefined && item.notebook_id ? `cadernos/${item.notebook_id}` : `materiais/${encodeURIComponent(estudos.courseOf(item))}`
}

/** `second` vem de um trecho citado e abre o vídeo naquele ponto. */
export async function render(place, uid, second) {
  const item = dados.find(uid)
  if (!item) throw new Error('Esta aula não está mais na lista.')
  const file = await fileOf(item)
  if (!file || !conexao.reachable(file)) {
    return void place.append(empty('play', 'O vídeo não está aqui', 'Ligue o computador que tem esta aula, ou baixe o vídeo antes, em Materiais, Ver o arquivo.'))
  }
  const src = await conexao.urlOf(file)
  pause()
  const video = h('video', { src, controls: true, autoplay: true, playsinline: true })
  const note = h('p', { class: 'dica mt-2', role: 'status' })
  const next = estudos.nextOf(item)
  const keep = async () => {
    if (!(video.currentTime > 0 && video.duration > 0)) return
    await estudos.keepPlace(uid, video.currentTime, video.duration)
    for (const won of await conquistas.fresh('study')) toast(`Conquista nova: ${won.title}.`)
  }
  const start = second === undefined ? item.stopped_at : Number(second)
  video.addEventListener('loadedmetadata', () => { if (start > 0) video.currentTime = start }, { once: true })
  video.addEventListener('pause', keep)
  video.addEventListener('ended', () => { note.textContent = next ? 'Terminou. A próxima aula está logo abaixo.' : 'Terminou. Esta era a última aula do curso.' })
  video.addEventListener('error', () => { note.textContent = 'Este celular não consegue tocar este vídeo. Ele pode estar em um formato que só o computador abre.' })
  const saving = setInterval(() => video.paused || keep(), 30_000)
  place.append(h('div', { class: 'cinema' }, video, note,
    button('Marcar dever de casa desta aula', () => ask({ notebook: item.notebook_id, material: item }), { icon: 'calendar', class: 'btn btn-secondary w-100' }),
    next && button(`Próxima: ${estudos.titleOf(next)}`, () => { location.hash = `#/aula/${next.uid}` }, { icon: 'next', class: 'btn btn-secondary w-100 text-break mt-2' })))
  return () => {
    clearInterval(saving)
    keep()
    video.pause()
    video.removeAttribute('src')
    video.load()
  }
}
