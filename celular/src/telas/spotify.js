// Controla o Spotify da pessoa, direto daqui ou por meio do computador. Só botões podem chamar isto: as regras do Spotify não aceitam IA nem voz.
import { ask as askPc, ready } from '../pc.js'
import { ponte } from '../ponte.js'
import * as direto from '../spotify.js'
import { button, card, chips, confirm, cover, empty, field, h, icon, iconButton, input, row, sheet, toast, longList } from '../tela.js'
import { chosen, slider } from './controle.js'

export const [title, tab, parent, still] = ['Spotify', 'mais', 'mais', true]
const LISTS = [['playlists', 'Playlists'], ['recent', 'Ouvidas há pouco'], ['top', 'Mais ouvidas']]
const EVERY = 4000
let shownList = 'playlists'

export const clock = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`
const ask = (...request) => (direto.connected() ? direto.ask(...request) : askPc(...request))
const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))
export const actions = () => direto.connected() && iconButton('Conta do Spotify', 'more', account)
const lists = (list, value = '') => ask('POST', 'spotify/lista', { list, value })

function account() {
  const leave = async () => {
    panel.close()
    if (!(await confirm('Desconectar o Spotify?', 'O acesso guardado neste celular é apagado. O do computador não muda.', 'Desconectar'))) return
    await direto.disconnect()
    again()
  }
  const panel = sheet('Conta do Spotify', h('p', {}, 'A sua conta está conectada direto neste celular, sem passar pelo computador.'),
    button('Desconectar', leave, { kind: 'danger', class: 'btn btn-danger w-100' }))
}

/** Entrar com a conta neste celular, para não depender do computador. */
function signIn() {
  const client = input({ value: direto.ownClient, maxlength: 32, autocapitalize: 'off', autocomplete: 'off', spellcheck: false })
  const status = h('p', { class: 'dica', role: 'status' })
  let left = false
  const cancel = button('Cancelar', () => ponte.cancelSignIn(), { hidden: true, class: 'btn btn-secondary w-100 mt-2' })
  const enter = async () => {
    status.textContent = 'Aceite no site do Spotify, que abriu no navegador, e volte para cá.'
    cancel.hidden = false
    try {
      await direto.connect(client.value)
      if (!left) again()
      toast('Spotify conectado neste celular.')
    } finally {
      status.textContent = ''
      cancel.hidden = true
    }
  }
  const root = card(h('h2', {}, 'Conectar neste celular'),
    h('p', {}, 'Entre com a sua conta uma vez, e o Spotify funciona aqui sem o computador. Precisa de conta Premium, e o som sai pelo aplicativo do Spotify, que tem que estar instalado.'),
    !direto.ownClient && field('Client ID', client, 'Está na página do seu app em developer.spotify.com.'),
    button('Entrar com o Spotify', enter, { kind: 'primary', class: 'btn btn-primary w-100' }), cancel, status)
  return [root, () => { left = true }]
}

export function render(place) {
  if (!direto.connected()) {
    const [panel, leave] = signIn()
    const stop = chosen() && controls(place)
    place.append(panel)
    return () => {
      leave()
      stop?.()
    }
  }
  return controls(place)
}

function controls(place) {
  const root = h('div', {})
  place.append(root)
  let open = true
  let turn = 0
  let timer
  let player
  const act = async (action, more = {}) => {
    const mine = ++turn
    const state = await ask('POST', 'spotify', { action, ...more })
    if (open && mine === turn) player.show(state)
  }
  const poll = async () => {
    clearTimeout(timer)
    if (!open || document.hidden) return
    const mine = turn
    try {
      const state = await ask('GET', 'spotify')
      if (open && mine === turn) player.show(state)
    } catch { /* A próxima tentativa conta. Um toque mostra o problema. */ }
    if (open) timer = setTimeout(poll, EVERY)
  }
  ready(root, 'headphones', () => ask('GET', 'spotify'), (state) => {
    if (!open) return
    if (!state.connected) {
      return void root.replaceChildren(empty('headphones', 'Spotify não conectado', `Abra a página Spotify no Taskfy de ${chosen().name} e conecte a sua conta, ou conecte direto neste celular, logo abaixo.`))
    }
    player = build(act)
    root.replaceChildren(player.root, library(act), h('p', { class: 'dica text-center' }, 'Músicas, capas e listas fornecidas pelo ', h('a', { href: 'https://open.spotify.com', target: '_blank', rel: 'noopener' }, 'Spotify'), '.'))
    player.show(state)
    timer = setTimeout(poll, EVERY)
  }, direto.connected() && 'o Spotify')
  const tick = setInterval(() => document.hidden || player?.advance(), 1000)
  const seen = () => document.hidden || (player && poll())
  document.addEventListener('visibilitychange', seen)
  return () => {
    open = false
    clearTimeout(timer)
    clearInterval(tick)
    document.removeEventListener('visibilitychange', seen)
  }
}

function build(act) {
  let now = null
  let drawn = ''
  const art = h('div', { class: 'd-flex justify-content-center' })
  const name = h('p', { class: 'fs-5 fw-semibold text-center mb-0 mt-3' })
  const artist = h('p', { class: 'text-secondary text-center mb-0' })
  const time = h('p', { class: 'dica text-center mb-0' })
  const face = (on) => play.replaceChildren(icon(on ? 'pause' : 'play'))
  // O desenho muda no toque. Se o computador recusar, volta.
  const flip = (change, back, run) => { change(); return run().catch((error) => { back(); throw error }) }
  const play = iconButton('Tocar ou pausar', 'play', () => {
    const on = Boolean(now?.playing)
    return flip(() => face(!on), () => face(on), () => act(on ? 'pause' : 'play'))
  }, { class: 'btn btn-icone grande' })
  const heart = (on) => { like.replaceChildren(icon(on ? 'heart_full' : 'heart')); like.setAttribute('aria-pressed', String(on)) }
  const like = iconButton('Curtir', 'heart', () => {
    const on = now.liked
    return flip(() => heart(!on), () => heart(on), () => act('like', { uri: now.item.uri, value: !on }))
  })
  const shuffle = button('Ordem aleatória', () => act('shuffle', { value: !now.shuffle }), { class: 'opcao' })
  const device = button('', () => pickDevice(act), { icon: 'devices', class: 'btn btn-secondary w-100 mt-2' })
  const seek = slider('Posição na música', (value) => act('seek', { value: Math.round((now?.item?.duration ?? 0) * value / 100) }))
  const volume = slider('Volume do Spotify', (value) => act('volume', { value }))
  const link = h('a', { class: 'btn btn-secondary w-100 mt-2', target: '_blank', rel: 'noopener' }, 'Abrir no Spotify')
  const previous = iconButton('Música anterior', 'previous', () => act('previous'))
  const next = iconButton('Próxima música', 'next', () => act('next'))
  const sound = h('div', {}, h('p', { class: 'dica mb-0 mt-2' }, 'Volume'), volume.bar)
  const progress = () => {
    const total = now?.item?.duration ?? 0
    seek.set(total ? Math.min(100, now.position * 100 / total) : 0)
    time.textContent = total ? `${clock(Math.min(now.position, total))} de ${clock(total)}` : ''
  }
  return {
    root: card(art, name, artist, seek.bar, time, h('div', { class: 'controles' }, like, previous, play, next), h('div', { class: 'opcoes justify-content-center mt-3' }, shuffle), sound, device, link),
    advance() {
      if (!now?.playing || !now.item) return
      now.position += 1000
      progress()
    },
    show(state) {
      now = state.playing
      const item = now?.item
      name.textContent = item?.title ?? 'Nada tocando'
      artist.textContent = item?.detail ?? 'Toque em uma playlist para começar.'
      if ((item?.cover ?? '') !== drawn || !art.firstChild) {
        drawn = item?.cover ?? ''
        const picture = cover(drawn, undefined, 'headphones')
        picture.classList.add('disco')
        art.replaceChildren(picture)
      }
      face(Boolean(now?.playing))
      heart(Boolean(now?.liked))
      like.disabled = !item
      seek.bar.disabled = previous.disabled = next.disabled = !now
      shuffle.disabled = !now
      shuffle.setAttribute('aria-pressed', String(Boolean(now?.shuffle)))
      sound.hidden = now?.volume == null
      volume.set(now?.volume ?? 0)
      device.lastChild.textContent = now ? `Tocando em ${now.device}` : 'Escolher onde tocar'
      link.hidden = !item?.link
      if (item?.link) link.href = item.link
      progress()
    },
  }
}

async function pickDevice(act) {
  const { devices } = await lists('devices')
  const panel = sheet('Onde tocar', devices.length
    ? h('div', { class: 'lista' }, devices.map((item) => row({ name: 'devices', title: item.name, onclick: async () => {
      await act('move', { value: item.id })
      panel.close()
      toast(`Tocando em ${item.name}.`)
    } })))
    : h('p', {}, `Nenhum Spotify aberto. Abra o Spotify no aparelho em que quer ouvir. ${direto.connected() ? '' : 'Ao tocar uma música, o do computador abre sozinho.'}`))
}

/** As regras do Spotify não deixam cortar a capa. */
function square(...picture) {
  const place = cover(...picture)
  place.classList.add('quadrada')
  return place
}

const track = (item, start, act) => h('div', { class: 'janela' },
  row({ picture: square(item.cover, undefined, 'music'), title: item.title, detail: item.detail, onclick: start }),
  iconButton(`Pôr ${item.title} na fila`, 'plus', async () => { await act('queue', { uri: item.uri }); toast('Na fila.') }))

function library(act) {
  const list = h('div', {})
  const bar = h('div', {})
  let asked = 0
  const songs = (items) => {
    const uris = items.map((item) => item.uri)
    return items.length ? longList(items, (item) => track(item, () => act('play', { uris, start: item.uri }), act)) : h('p', { class: 'dica' }, 'Nenhuma música encontrada.')
  }
  const fetch = async (kind, value) => {
    const mine = ++asked
    list.replaceChildren(h('p', { class: 'esperando dica' }, h('span', { class: 'girando' }), 'Buscando…'))
    try {
      let { items } = await lists(kind, value)
      if (mine !== asked) return
      if (kind === 'playlists') {
        items = [{ uri: 'liked', title: 'Músicas curtidas', detail: '', cover: '' }, ...items]
        return void list.replaceChildren(longList(items, (item) => row({ picture: square(item.cover, undefined, item.uri === 'liked' ? 'heart' : 'music'), title: item.title, detail: item.detail, onclick: () => showPlaylist(item, act, songs) })))
      }
      list.replaceChildren(songs(items))
    } catch (error) {
      if (mine === asked) list.replaceChildren(h('p', { class: 'dica' }, error.message), button('Tentar de novo', () => fetch(kind, value)))
    }
  }
  const choose = (key) => {
    shownList = key
    search.value = ''
    bar.replaceChildren(chips('Listas', LISTS, key, choose))
    fetch(key)
  }
  const search = input({ type: 'search', placeholder: 'Procurar no Spotify', 'aria-label': 'Procurar no Spotify', enterkeyhint: 'search' })
  const root = h('div', {}, h('form', { class: 'mb-3', onsubmit: async () => {
    if (!search.value.trim()) return choose(shownList)
    search.blur()
    bar.replaceChildren(chips('Listas', LISTS, '', choose))
    await fetch('search', search.value.trim())
  } }, search), bar, list)
  choose(shownList)
  return root
}

async function showPlaylist(item, act, songs) {
  const { items } = await lists('tracks', item.uri)
  const whole = item.uri !== 'liked'
  const play = (start) => (whole ? act('play', { context: item.uri, start }) : act('play', { uris: items.map((song) => song.uri), start }))
  const { dialog } = sheet(item.title,
    items.length > 0 && button('Tocar tudo', () => play(), { kind: 'primary', icon: 'play', class: 'btn btn-primary w-100 mb-3' }),
    items.length ? h('div', { class: 'lista' }, items.map((song) => track(song, () => play(song.uri), act))) : songs([]))
  return dialog
}
