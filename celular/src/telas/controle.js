// Controla um computador do grupo. O computador só aceita se a pessoa liberou em Aparelhos.
import { fold } from '../adicionar.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import { ponte } from '../ponte.js'
import { button, card, chips, confirm, empty, h, icon, iconButton, input, row, sheet, toast, warn } from '../tela.js'

export const [title, tab, parent, still] = ['Controlar', 'mais', 'mais', true]
const POWER = {
  lock: ['Bloquear a tela', 'bloquear', 'shield'], sleep: ['Suspender', 'suspender', 'timer'],
  restart: ['Reiniciar', 'reiniciar', 'restore'], shutdown: ['Desligar', 'desligar', 'stop'],
}
// O computador que está vendo este celular, ou vazio.
let watcher = ''
let watched = () => {}
ponte.onScreen(({ on, name, reason }) => {
  watcher = on ? name : ''
  watched()
  if (reason) warn(reason)
})
const computers = () => conexao.peers().filter((peer) => peer.port)

export function chosen() {
  const all = computers()
  return all.find((peer) => peer.id === dados.get('controlled')) ?? all.find((peer) => conexao.isOnline(peer.id)) ?? all[0]
}

export function render(place) {
  const peer = chosen()
  if (!peer) {
    return void place.append(empty('devices', 'Nenhum computador conectado', 'Conecte um computador para ver e usar a tela dele e controlar a música, o volume e os programas dele por aqui.',
      button('Conectar um computador', () => { location.hash = '#/aparelhos' }, { kind: 'primary' })))
  }
  if (computers().length > 1) {
    place.append(chips('Computador', computers().map((item) => [item.id, item.name]), peer.id, async (id) => {
      await dados.set('controlled', id)
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    }))
  }
  place.append(button('Ver e usar a tela', () => { location.hash = `#/aovivo/${peer.id}` }, { icon: 'tv', kind: 'primary', class: 'btn btn-primary w-100 mb-3' }))
  let waiting
  let open = true
  let turn = 0
  const box = h('div', {}, h('p', { class: 'vazio', role: 'status' }, `Falando com ${peer.name}…`))
  place.append(box)
  const screen = build(peer, act)

  function show(state) {
    if (!screen.root.isConnected) box.replaceChildren(screen.root)
    screen.show(state)
  }
  function later(ms) {
    clearTimeout(waiting)
    if (open) waiting = setTimeout(update, ms)
  }
  async function act(action, value = null) {
    const mine = ++turn
    const state = await conexao.ask(peer.id, 'POST', '/controle', { action, value })
    if (open && mine === turn) show(state)
    later(1500)
  }
  async function update() {
    if (document.hidden) return
    const mine = turn
    try {
      const state = await conexao.ask(peer.id, 'GET', '/controle')
      // Uma resposta pedida antes do último toque mostraria o estado antigo.
      if (open && mine === turn) show(state)
      later(2000)
    } catch (error) {
      if (!open) return
      box.replaceChildren(empty('devices', peer.name, error.message, button('Tentar de novo', update)))
      later(10_000)
    }
  }
  const seen = () => document.hidden || update()
  document.addEventListener('visibilitychange', seen)
  update()
  return () => {
    open = false
    clearTimeout(waiting)
    document.removeEventListener('visibilitychange', seen)
  }
}

/** Uma barra que manda o valor quando o dedo para e não pula enquanto ele está nela. */
export function slider(label, send) {
  let busy = false
  let waiting
  const bar = h('input', { type: 'range', min: 0, max: 100, value: 0, 'aria-label': label })
  bar.addEventListener('input', () => {
    busy = true
    clearTimeout(waiting)
    waiting = setTimeout(async () => {
      try { await send(Number(bar.value)) } catch (error) { warn(error.message) } finally { busy = false }
    }, 200)
  })
  return { bar, set(value) { if (!busy) bar.value = value } }
}

function build(peer, act) {
  const song = h('p', { class: 'fs-5 fw-semibold text-center mb-0' })
  const face = (on) => play.replaceChildren(icon(on ? 'pause' : 'play'))
  let playing = false
  // O desenho muda no toque. A resposta do computador confirma ou corrige.
  const play = iconButton('Tocar ou pausar a música do Taskfy', 'play', () => {
    face(!playing)
    return act('music_toggle').catch((error) => { face(playing); throw error })
  }, { class: 'btn btn-icone grande' })
  const controls = [iconButton('Música anterior', 'previous', () => act('music_previous')), play, iconButton('Próxima música', 'next', () => act('music_next'))]
  const queue = button('Ver a fila', () => showQueue(peer, act), { icon: 'list', class: 'btn btn-secondary w-100' })
  const music = slider('Volume da música do Taskfy', (value) => act('music_volume', value))
  const sound = slider('Volume do computador', (value) => act('volume', value))
  const mute = h('input', { type: 'checkbox', class: 'form-check-input', onchange: () => act('mute', mute.checked).catch((error) => warn(error.message)) })
  const keys = h('div', { class: 'controles' }, iconButton('Anterior em outros programas', 'previous', () => act('media_previous')),
    iconButton('Tocar ou pausar em outros programas', 'play', () => act('media_toggle')), iconButton('Próxima em outros programas', 'next', () => act('media_next')))
  const outside = card(h('h2', {}, 'Som do computador'), sound.bar, h('label', { class: 'escolha' }, mute, 'Sem som'),
    h('p', { class: 'text-secondary mb-0 mt-2' }, 'Navegador, Spotify e outros programas'), keys)
  const programs = button('Abrir um programa', () => openProgram(peer, act), { icon: 'search', class: 'btn btn-secondary w-100 mb-3' })
  const windows = button('Janelas abertas', () => showWindows(peer), { icon: 'table', class: 'btn btn-secondary w-100 mb-2' })
  const mine = h('div', { class: 'mb-3' })
  watched = () => mine.replaceChildren(watcher
    ? button(`Parar de mostrar este celular a ${watcher}`, () => ponte.hideScreen(), { icon: 'stop', kind: 'danger', class: 'btn btn-danger w-100' })
    : button('Mostrar este celular', () => showMine(peer), { icon: 'phone', class: 'btn btn-secondary w-100' }))
  watched()
  ponte.screenState().then(({ name }) => {
    watcher = name
    watched()
  }).catch(() => {})
  const view = button('Ver uma imagem da tela', () => showScreen(peer), { icon: 'image', class: 'btn btn-secondary w-100 mb-3' })
  const shortcuts = h('div', { class: 'lista' }, [['routine', 'Rotinas', 'rotinas'], ['broadcast', 'Discord e OBS', 'transmissao'], ['lamp', 'Casa', 'casa'], ['gamepad', 'Jogos da Steam', 'jogos'], ['image', 'Papel de parede', 'papeis'], ['headphones', 'Spotify', 'spotify']].map(([name, title, page]) =>
    row({ name, title, onclick: () => { location.hash = `#/${page}` } })))
  const facts = h('p', { class: 'text-secondary', role: 'status' })
  const warning = h('div', { role: 'alert' })
  const power = h('div', { class: 'lista' })
  const root = h('div', {}, h('p', { class: 'mb-0 fw-semibold' }, peer.name), facts, warning,
    windows, view, mine, programs, shortcuts,
    card(h('h2', {}, 'Música do Taskfy'), song, h('div', { class: 'controles' }, controls), music.bar, queue),
    outside, h('h2', { class: 'secao' }, 'Energia'), power)
  let [drawn, warned] = ['', '']

  return {
    root,
    show(state) {
      const { battery } = state
      facts.textContent = [`Processador ${state.cpu}%`, `memória ${state.memory}%`,
        battery && `bateria ${battery.percent}%${battery.charging ? ', na tomada' : ''}`].filter(Boolean).join(' · ')
      song.textContent = state.music.title || 'Nenhuma música na fila deste computador'
      playing = state.music.playing
      face(playing)
      for (const control of [...controls, queue, music.bar]) control.disabled = !state.music.available
      music.set(state.music.volume)
      outside.hidden = !state.sound && !state.keys
      sound.bar.disabled = mute.disabled = !state.sound
      if (state.sound) {
        sound.set(state.sound.volume)
        mute.checked = state.sound.muted
      }
      keys.hidden = programs.hidden = !state.keys
      // Até o 2.20.0 o computador não conhece as janelas nem a tela.
      windows.hidden = view.hidden = shortcuts.hidden = !state.windows
      mine.hidden = !state.live
      // O aviso é lido em voz alta, então o texto não muda a cada segundo.
      const action = state.waiting?.action ?? ''
      if (action !== warned) {
        warned = action
        warning.replaceChildren(...(action ? [card(h('p', { class: 'fw-semibold' }, `${peer.name} vai ${POWER[action]?.[1] ?? 'parar'} em instantes.`),
          button('Cancelar', () => act('cancel'), { kind: 'primary', class: 'btn btn-primary w-100' }))] : []))
      }
      if (String(state.power) !== drawn) {
        drawn = String(state.power)
        power.replaceChildren(...state.power.filter((name) => POWER[name]).map((name) =>
          row({ name: POWER[name][2], title: POWER[name][0], onclick: () => askPower(peer, act, name) })))
      }
    },
  }
}

async function askPower(peer, act, action) {
  const [name, verb] = POWER[action]
  if (action !== 'lock') {
    const wait = action === 'sleep' ? '' : ' Haverá 30 segundos para cancelar.'
    if (!(await confirm(`${name} ${peer.name}?`, `Ele vai ${verb}.${wait} Depois disso, só alguém perto dele consegue ligar de novo.`, name))) return
  }
  await act(action)
  if (action === 'lock' || action === 'sleep') toast(`${peer.name} vai ${verb}.`)
}

/** As janelas abertas, atualizadas enquanto a lista está à vista. */
async function showWindows(peer) {
  let drawn = ''
  let turn = 0
  const list = h('div', { 'aria-live': 'polite' })
  const status = h('p', { class: 'dica', role: 'status' })
  const act = async (item, action, done) => {
    const mine = ++turn
    const answer = await conexao.ask(peer.id, 'POST', '/controle/janelas', { action, id: item.id })
    if (mine === turn) draw(answer.windows)
    status.textContent = answer.done ? done : `${item.program || item.title} continua aberto. Ele pode estar perguntando se quer salvar.`
  }
  const draw = (windows) => {
    if (JSON.stringify(windows) === drawn) return
    drawn = JSON.stringify(windows)
    list.replaceChildren(windows.length
      ? h('div', { class: 'lista' }, windows.map((item) => h('div', { class: 'janela' },
        row({ name: item.active ? 'star_full' : 'table', title: item.title, detail: [item.program, item.active ? 'na frente' : item.minimized && 'minimizada'].filter(Boolean).join(' · '),
          onclick: () => act(item, 'focus', `${item.title} está na frente.`) }),
        !item.minimized && iconButton(`Minimizar ${item.title}`, 'down', () => act(item, 'minimize', `${item.title} foi minimizada.`)),
        !item.own && iconButton(`Fechar ${item.title}`, 'close', () => act(item, 'close', `${item.title} foi fechada.`)))))
      : h('p', { class: 'dica' }, 'Nenhuma janela aberta.'))
  }
  draw((await conexao.ask(peer.id, 'GET', '/controle/janelas')).windows)
  const { dialog } = sheet(`Janelas de ${peer.name}`, h('p', { class: 'dica' }, 'Toque em uma janela para trazê-la para a frente.'), status, list)
  follow(dialog, 2500, async () => {
    const mine = turn
    const { windows } = await conexao.ask(peer.id, 'GET', '/controle/janelas')
    if (mine === turn) draw(windows)
  }, status)
}

/** O Android mostra a pergunta dele e, enquanto durar, um aviso com o botão Parar. */
async function showMine(peer) {
  const ready = await confirm(`Mostrar este celular em ${peer.name}?`, 'Tudo o que aparecer aqui vai para a página Tela remota do computador, como mensagens e senhas à mostra. O computador só vê, não toca. Para terminar, use Parar no aviso do Taskfy.', 'Mostrar')
  if (!ready) return
  if (await conexao.showScreen(peer.id)) toast(`${peer.name} está vendo este celular.`)
}

async function showScreen(peer) {
  let screen = 0
  let shown = 0
  const image = h('img', { class: 'imagem', alt: `Tela de ${peer.name}` })
  const status = h('p', { class: 'dica', role: 'status' })
  const bar = h('div', {})
  const load = async () => {
    const asked = screen
    const answer = await conexao.ask(peer.id, 'POST', '/controle/tela', { screen })
    if (asked !== screen) return
    image.src = `data:image/jpeg;base64,${answer.image}`
    if (shown !== answer.screens) {
      shown = answer.screens
      choose()
    }
  }
  const choose = () => bar.replaceChildren(...(shown > 1
    ? [chips('Tela', Array.from({ length: shown }, (_, index) => [index, `Tela ${index + 1}`]), screen, async (index) => { screen = index; choose(); await load() })] : []))
  await load()
  const { dialog } = sheet(`Tela de ${peer.name}`, bar, image, status)
  follow(dialog, 1000, load, status)
}

/** Repete enquanto o painel está aberto, sempre depois de a resposta anterior chegar. */
function follow(dialog, every, work, status) {
  let failed = false
  const again = async () => {
    if (!dialog.open) return
    try {
      if (!document.hidden) await work()
      if (failed) status.textContent = ''
      failed = false
    } catch (error) {
      failed = true
      status.textContent = error.message
    }
    setTimeout(again, failed ? 4000 : every)
  }
  setTimeout(again, every)
}

async function showQueue(peer, act) {
  const { tracks } = await conexao.ask(peer.id, 'GET', '/controle/fila')
  const panel = sheet('Fila do computador', h('div', { class: 'lista' }, tracks.map((name, index) =>
    row({ name: 'music', title: name, onclick: async () => { await act('music_play', index); panel.close() } }))))
}

async function openProgram(peer, act) {
  const { programs } = await conexao.ask(peer.id, 'GET', '/controle/programas')
  const list = h('div', {})
  const search = input({ type: 'search', placeholder: 'Procurar programa', 'aria-label': 'Procurar programa', class: 'form-control mb-3' })
  const draw = () => {
    const found = programs.filter((item) => fold(item.name).includes(fold(search.value)))
    list.replaceChildren(found.length
      ? h('div', { class: 'lista' }, found.map((item) => row({ name: 'play', title: item.name, onclick: async () => {
        await act('open', item.id)
        panel.close()
        toast(`Abrindo ${item.name} em ${peer.name}.`)
      } })))
      : h('p', { class: 'dica' }, 'Nenhum programa com este nome.'))
  }
  search.addEventListener('input', draw)
  const panel = sheet(`Abrir em ${peer.name}`, search, list)
  draw()
}
