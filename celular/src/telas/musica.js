import { fold } from '../adicionar.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import { ponte } from '../ponte.js'
import { empty, h, iconButton, input, longList, row, sheet, toast, warn } from '../tela.js'

export const [title, tab, parent] = ['Música', 'mais', 'mais']
const audio = typeof Audio === 'undefined' ? null : new Audio()
let queue = []
let index = -1
let search = ''
let failures = 0
// As que já tocaram na ordem aleatória, da mais antiga para a atual.
let heard = []
const MODES = { shuffle: ['Ordem aleatória', false], loopList: ['Repetir lista', true], loopOne: ['Repetir música', false] }
const mode = (name) => dados.get('audio', {})[name] ?? MODES[name][1]
const watchers = new Set()

export async function render(place) {
  const songs = (await conexao.library()).filter((item) => item.kind === 'music')
  if (!songs.length) return void place.append(empty('music', 'Nenhuma música', 'Adicione músicas em Arquivos. As das pastas escolhidas no computador também aparecem aqui.'))
  const list = h('div', {})
  const draw = () => {
    const found = songs.filter((song) => fold(song.title).includes(fold(search)))
    list.replaceChildren(longList(found, (song) =>
      row({ name: 'music', title: song.title, detail: conexao.places(song).join(' e '), onclick: () => play(found, song) })))
  }
  place.append(h('div', { class: 'mb-3' }, input({ type: 'search', placeholder: 'Procurar música', 'aria-label': 'Procurar música', value: search, oninput: (event) => { search = event.target.value; draw() } })), list)
  draw()
}

export async function play(songs, song) {
  queue = songs
  failures = 0
  heard = []
  await start(songs.indexOf(song))
}

async function start(position) {
  index = position
  const song = queue[index]
  if (heard.at(-1) !== song) heard.push(song)
  const url = await conexao.urlOf(song)
  if (song !== queue[index]) return
  audio.src = url
  if (!ponte.native && 'mediaSession' in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({ title: song.title, artist: 'Taskfy' })
    const controls = { play: () => audio.play(), pause: () => audio.pause(), previoustrack: () => step(-1), nexttrack: () => step(1), seekto: ({ seekTime }) => { audio.currentTime = seekTime } }
    for (const [name, action] of Object.entries(controls)) navigator.mediaSession.setActionHandler(name, action)
  }
  draw()
  await audio.play()
}

/** A próxima música, ou -1 no fim. Na ordem aleatória, todas tocam uma vez antes de alguma repetir. */
function following() {
  const repeat = mode('loopList')
  if (!mode('shuffle')) return index + 1 < queue.length ? index + 1 : repeat ? 0 : -1
  let left = queue.filter((song) => !heard.includes(song))
  if (!left.length && repeat) left = queue.length > 1 ? queue.filter((song) => song !== queue[index]) : queue
  return left.length ? queue.indexOf(left[Math.floor(Math.random() * left.length)]) : -1
}
const more = () => mode('loopList') || (mode('shuffle') ? queue.some((song) => !heard.includes(song)) : index < queue.length - 1)

function previous() {
  if (!mode('shuffle')) return index > 0 ? index - 1 : mode('loopList') ? queue.length - 1 : -1
  heard.pop()
  return heard.length ? queue.indexOf(heard.at(-1)) : -1
}

export const pause = () => audio?.pause()
export const isPlaying = () => Boolean(audio && !audio.paused)

async function step(by) {
  if (by < 0 && audio.currentTime > 4) { audio.currentTime = 0; return }
  if (by > 0 && mode('shuffle') && queue.every((song) => heard.includes(song))) heard = [queue[index]]
  const next = by > 0 ? following() : previous()
  if (next < 0) return
  try {
    await start(next)
  } catch (error) {
    if (error.name !== 'AbortError') warn(error.message)
  }
}

const toggle = () => { audio.paused ? audio.play().catch(() => {}) : audio.pause() }
const clock = (seconds) => (Number.isFinite(seconds) ? `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}` : '0:00')
const playButton = (props = {}) => iconButton(audio.paused ? 'Tocar' : 'Pausar', audio.paused ? 'play' : 'pause', toggle, props)

function draw() {
  const place = document.getElementById('player')
  const song = queue[index]
  place.hidden = !song
  if (song) {
    place.replaceChildren(h('div', { class: 'tocando' }, row({ name: 'music', title: song.title, onclick: openPlayer }), playButton(),
      iconButton('Próxima', 'next', () => step(1), { disabled: !more() }),
      iconButton('Fechar o tocador', 'close', () => { audio.pause(); audio.removeAttribute('src'); index = -1; ponte.stopped(); draw() })))
  }
  watchers.forEach((watch) => watch())
}

function openPlayer() {
  const box = h('div', {})
  const seek = h('input', { type: 'range', min: 0, max: 1000, value: 0, 'aria-label': 'Posição da música', oninput: () => { if (audio.duration) audio.currentTime = (audio.duration * seek.value) / 1000 } })
  const times = h('div', { class: 'tempos' })
  const move = () => {
    seek.value = audio.duration ? (audio.currentTime * 1000) / audio.duration : 0
    seek.setAttribute('aria-valuetext', clock(audio.currentTime))
    times.replaceChildren(h('span', {}, clock(audio.currentTime)), h('span', {}, clock(audio.duration)))
  }
  const change = () => {
    if (!queue[index]) return close()
    box.replaceChildren(h('p', { class: 'fs-5 fw-semibold text-center mt-3' }, queue[index].title), seek, times,
      h('div', { class: 'controles' }, iconButton('Anterior', 'previous', () => step(-1)), playButton({ class: 'btn btn-icone grande' }),
        iconButton('Próxima', 'next', () => step(1), { disabled: !more() })),
      h('div', { class: 'opcoes mt-3 mb-0', role: 'group', 'aria-label': 'Ordem das músicas' }, Object.entries(MODES).map(([name, [text]]) =>
        h('button', { type: 'button', class: 'opcao', 'aria-pressed': String(mode(name)), onclick: async () => {
          await dados.set('audio', { ...dados.get('audio', {}), [name]: !mode(name) })
          draw()
        } }, text))))
    move()
  }
  const { dialog, close } = sheet('Tocando agora', box)
  watchers.add(change)
  audio.addEventListener('timeupdate', move)
  dialog.addEventListener('close', () => { watchers.delete(change); audio.removeEventListener('timeupdate', move) })
  change()
}

/** O Android mostra a música na tela de bloqueio e mantém o aplicativo acordado. */
function tell() {
  if (!queue[index] || !audio.getAttribute('src')) return
  ponte.playing({ title: queue[index].title, playing: !audio.paused || (audio.ended && more()), position: audio.currentTime, duration: Number.isFinite(audio.duration) ? audio.duration : 0 })
}
if (audio) for (const name of ['play', 'pause', 'seeked', 'durationchange']) audio.addEventListener(name, tell)
ponte.onMedia(({ action, seconds }) => {
  if (index < 0) return
  if (action === 'play') audio.play().catch(() => {})
  else if (action === 'pause') audio.pause()
  else if (action === 'next') step(1)
  else if (action === 'previous') step(-1)
  else if (action === 'seek') audio.currentTime = seconds
})

audio?.addEventListener('play', draw)
audio?.addEventListener('pause', draw)
audio?.addEventListener('playing', () => { failures = 0 })
audio?.addEventListener('ended', () => {
  if (!mode('loopOne')) return step(1)
  audio.currentTime = 0
  audio.play().catch(() => {})
})
audio?.addEventListener('error', () => {
  if (index < 0 || !audio.getAttribute('src')) return
  toast(`Não consegui tocar ${queue[index].title}.`)
  failures += 1
  if (failures < 3) step(1)
})
