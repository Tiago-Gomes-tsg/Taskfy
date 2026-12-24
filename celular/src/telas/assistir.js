import * as anime from '../anime.js'
import * as dados from '../dados.js'
import { button, empty, h } from '../tela.js'
import { pause } from './musica.js'
import { signIn } from './anime.js'

export const [tab, full, still] = ['mais', true, true]
export const title = (uid) => dados.find(uid)?.title ?? 'Episódio'
export const parent = (uid) => `anime/${dados.find(uid)?.series_id ?? ''}`

export async function render(place, uid) {
  const episode = dados.find(uid)
  const series = dados.find(episode?.series_id)
  if (!series) throw new Error('Este episódio não está mais na lista.')
  if (series.kind !== 'jellyfin') throw new Error('Este episódio não toca dentro do Taskfy.')
  let src
  try {
    src = await anime.streamOf(series, episode)
  } catch (error) {
    return void place.append(empty('play', 'Não consegui abrir', error.message, error.server && button('Entrar no Jellyfin', () => signIn(error.server), { kind: 'primary' })))
  }
  pause()
  const video = h('video', { src, controls: true, autoplay: true, playsinline: true })
  const note = h('p', { class: 'dica mt-2', role: 'status' })
  const all = anime.episodesOf(series.uid)
  const next = all[all.findIndex((item) => item.uid === uid) + 1]
  const keep = () => (video.currentTime > 0 ? anime.savePosition(uid, video.currentTime, video.duration) : null)
  video.addEventListener('loadedmetadata', () => { if (episode.position_ms) video.currentTime = episode.position_ms / 1000 }, { once: true })
  video.addEventListener('pause', keep)
  video.addEventListener('ended', () => { note.textContent = next ? 'Terminou. O próximo está logo abaixo.' : 'Terminou. Este era o último episódio.' })
  video.addEventListener('error', () => { note.textContent = 'Este celular não consegue tocar este vídeo. Ele pode estar em um formato que só o computador abre.' })
  const saving = setInterval(() => video.paused || keep(), 30_000)
  place.append(h('div', { class: 'cinema' }, video, note, next && button(`Próximo: ${next.title}`, () => { location.hash = `#/assistir/${next.uid}` }, { icon: 'next', class: 'btn btn-secondary w-100 text-break' })))
  return () => {
    clearInterval(saving)
    keep()
    video.pause()
    video.removeAttribute('src')
    video.load()
  }
}
