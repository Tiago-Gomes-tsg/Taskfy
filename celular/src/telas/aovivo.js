// A tela do computador na mão: ver, tocar, digitar, ampliar e ouvir.
import { open, speaker } from '../aovivo.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import { ponte } from '../ponte.js'
import { button, chips, h, icon, row, sheet, toast, warn } from '../tela.js'
import { createTouches, fit, typed } from '../toques.js'

const peerOf = (id) => conexao.peers().find((peer) => peer.id === id)
export const title = (id) => peerOf(id)?.name ?? 'Tela do computador'
export const [tab, parent, full, still] = ['mais', 'controle', true, true]

const KINDS = [['fast', 'Mais rápida'], ['even', 'Equilibrada'], ['sharp', 'Mais nítida']]
const NOTES = {
  locked: 'O computador está bloqueado ou mostra um pedido de administrador. O Windows não deixa ver nem tocar nessa tela.',
  administrator: 'A janela da frente foi aberta como administrador e ignora os toques daqui.',
  failed: 'O computador não conseguiu mostrar a tela. Volte e tente de novo.',
}
const KEYS = [['Esc', 'Escape'], ['Tab', 'Tab'], ['Apagar', 'Backspace'], ['Del', 'Delete'], ['←', 'Left', 'Esquerda'], ['↑', 'Up', 'Para cima'], ['↓', 'Down', 'Para baixo'], ['→', 'Right', 'Direita'], ['Enter', 'Enter'], ['Home', 'Home'], ['End', 'End'], ['PgUp', 'PageUp', 'Página para cima'], ['PgDn', 'PageDown', 'Página para baixo']]
const EXTRAS = [['ctrl', 'Ctrl'], ['alt', 'Alt'], ['shift', 'Shift'], ['win', 'Win']]
const SHORTCUTS = [
  ['Copiar', 'C', ['ctrl']], ['Colar', 'V', ['ctrl']], ['Desfazer', 'Z', ['ctrl']], ['Trocar de janela', 'Tab', ['alt']], ['Fechar a janela', 'F4', ['alt']],
  ['Mostrar a área de trabalho', 'D', ['win']], ['Menu Iniciar', 'Win', []], ['Gerenciador de Tarefas', 'Escape', ['ctrl', 'shift']], ['Atualizar a página', 'F5', []],
]
const MOST_ZOOM = 6

export async function render(place, id) {
  const peer = peerOf(id)
  if (!peer) throw new Error('Este computador não está mais conectado.')
  let live = null
  let here = true
  let image = { width: 16, height: 9 }
  let cursor = { x: 0.5, y: 0.5 }
  let shown = null
  let sound = null
  let hearing = false
  let mode = dados.get('live-mode', 'touch')
  let kind = dados.get('live-kind', 'even')
  let screen = 0
  const view = { zoom: 1, left: 0, top: 0 }
  const extras = new Set()

  const canvas = h('canvas', { class: 'aovivo-imagem', role: 'img', 'aria-label': `Tela de ${peer.name}` })
  const brush = canvas.getContext('2d', { alpha: false })
  const arrow = h('span', { class: 'aovivo-seta', 'aria-hidden': 'true', hidden: true })
  const note = h('p', { class: 'aovivo-nota', role: 'status' }, `Abrindo a tela de ${peer.name}…`)
  const stage = h('div', { class: 'aovivo-palco' }, canvas, arrow, note)
  const say = (...content) => {
    note.replaceChildren(...content)
    note.hidden = !content.length
  }

  // A imagem

  let box = { width: 1, height: 1 }
  let area = { left: 0, top: 0, width: 1, height: 1 }
  function settle() {
    area = fit(box, image, view)
    Object.assign(view, { left: area.left, top: area.top })
    canvas.style.transform = `translate(${area.left}px, ${area.top}px) scale(${area.width / image.width})`
    point()
  }
  function point() {
    arrow.hidden = !shown
    if (shown) arrow.style.transform = `translate(${area.left + shown.x * area.width}px, ${area.top + shown.y * area.height}px)`
  }
  function zoomAt(times, x, y) {
    const zoom = Math.min(MOST_ZOOM, Math.max(1, view.zoom * times))
    const real = zoom / view.zoom
    Object.assign(view, { zoom, left: x - (x - area.left) * real, top: y - (y - area.top) * real })
    settle()
  }
  function pan(dx, dy) {
    view.left += dx
    view.top += dy
    settle()
  }
  /** Com zoom, a vista acompanha a seta. */
  function follow() {
    if (view.zoom === 1 || mode !== 'mouse') return
    const [x, y] = [area.left + shown.x * area.width, area.top + shown.y * area.height]
    const edge = 48
    pan(Math.max(0, edge - x) - Math.max(0, x - box.width + edge), Math.max(0, edge - y) - Math.max(0, y - box.height + edge))
  }

  async function draw(header, body) {
    if (header.width) {
      const same = canvas.width === header.width && canvas.height === header.height && screen === header.screen
      let start = 0
      const pieces = header.parts.map(([x, y, , , size]) => {
        const piece = new Blob([body.slice(start, start + size)], { type: 'image/jpeg' })
        start += size
        return createImageBitmap(piece).then((bitmap) => ({ x, y, bitmap }))
      })
      let ready
      try { ready = await Promise.all(pieces) } catch { return false }
      if (!here) return true
      if (!same) {
        // Um tamanho novo apaga o desenho. Sem a tela inteira, ela é pedida de novo.
        if (canvas.width !== header.width || canvas.height !== header.height) Object.assign(canvas, { width: header.width, height: header.height })
        image = { width: header.width, height: header.height }
        screen = header.screen
        settle()
      }
      for (const { x, y, bitmap } of ready) {
        brush.drawImage(bitmap, x, y)
        bitmap.close()
      }
    }
    if (!touches.busy()) {
      shown = header.cursor ? { x: header.cursor[0], y: header.cursor[1] } : null
      if (shown) cursor = shown
      point()
    }
    const text = NOTES[header.note] ?? ''
    if (note.textContent !== text) say(...(text ? [text] : []))
    if (live && live.screens.length !== header.screens.length) {
      live.screens = header.screens
      dress()
    }
    return true
  }

  // Os dedos

  const touches = createTouches({
    area: () => area, zoom: zoomAt, pan, zoomed: () => view.zoom > 1.01, mode: () => mode,
    send: (events) => live?.touch(...events),
    cursor: { get: () => cursor, set: (point_) => { cursor = shown = point_; point(); follow() } },
    held: () => navigator.vibrate?.(25),
    extra: () => ({ with: takeExtras() }),
  })
  const where = (event) => {
    const { left, top } = stage.getBoundingClientRect()
    return [event.clientX - left, event.clientY - top]
  }
  stage.addEventListener('pointerdown', (event) => {
    if (event.target.closest('button')) return
    event.preventDefault()
    stage.setPointerCapture(event.pointerId)
    touches.down(event.pointerId, ...where(event), event.timeStamp)
  })
  stage.addEventListener('pointermove', (event) => touches.move(event.pointerId, ...where(event)))
  stage.addEventListener('pointerup', (event) => touches.up(event.pointerId, event.timeStamp))
  stage.addEventListener('pointercancel', () => touches.cancel())
  stage.addEventListener('contextmenu', (event) => event.preventDefault())

  // O teclado

  const field = h('input', { class: 'form-control', type: 'text', 'aria-label': `Escrever em ${peer.name}`, placeholder: 'O que você escrever vai para o computador', autocomplete: 'off', autocapitalize: 'off', autocorrect: 'off', spellcheck: 'false', enterkeyhint: 'enter' })
  let written = ''
  const press = (key, more = []) => live?.touch({ do: 'key', key, with: [...new Set([...takeExtras(), ...more])] })
  const clear = () => { field.value = written = '' }
  field.addEventListener('input', () => {
    const { erase, text } = typed(written, field.value)
    if (extras.size && text.length === 1) {
      press(text)
      clear()
      return
    }
    written = field.value
    const events = Array.from({ length: Math.min(erase, 100) }, () => ({ do: 'key', key: 'Backspace', with: [] }))
    if (text) events.push({ do: 'text', text })
    if (events.length) live?.touch(...events)
    // Um campo cheio deixa o corretor do celular lento.
    if (written.length > 200 && /\s$/.test(written)) clear()
  })
  field.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      press('Enter')
      clear()
    } else if (event.key === 'Backspace' && !field.value) press('Backspace')
  })
  const extraButtons = EXTRAS.map(([key, text]) => h('button', { type: 'button', class: 'tecla', 'aria-pressed': 'false', 'data-extra': key, onclick: () => {
    if (!extras.delete(key)) extras.add(key)
    showExtras()
  } }, text))
  const showExtras = () => extraButtons.forEach((item) => item.setAttribute('aria-pressed', String(extras.has(item.dataset.extra))))
  /** Ctrl, Alt, Shift e Win valem para a próxima tecla ou clique. */
  function takeExtras() {
    const taken = [...extras]
    extras.clear()
    showExtras()
    return taken
  }
  // O toque em uma tecla não fecha o teclado do celular.
  const keep = { onpointerdown: (event) => event.preventDefault() }
  const keyboard = h('div', { class: 'aovivo-teclado', hidden: true }, field,
    h('div', { class: 'teclas', role: 'group', 'aria-label': 'Teclas do computador', ...keep }, extraButtons,
      KEYS.map(([text, key, label]) => h('button', { type: 'button', class: 'tecla', 'aria-label': label, onclick: () => { press(key); clear() } }, text))))

  // A barra

  const tool = (name, text, onclick, more = {}) => h('button', { type: 'button', class: 'ferramenta', onclick, ...more }, icon(name, 22), h('span', {}, text))
  const modeButton = tool('phone', 'Toque', () => {
    mode = mode === 'touch' ? 'mouse' : 'touch'
    dados.set('live-mode', mode)
    dress()
    toast(mode === 'mouse' ? 'Mouse: o dedo empurra a seta e o toque clica onde ela está.' : 'Toque: o clique é onde você tocar.')
  })
  const keyButton = tool('edit', 'Teclado', () => {
    keyboard.hidden = !keyboard.hidden
    keyButton.setAttribute('aria-pressed', String(!keyboard.hidden))
    if (!keyboard.hidden) field.focus()
  }, { 'aria-pressed': 'false' })
  const screenButton = tool('tv', 'Tela 1', () => {
    live.screen = (live.screen + 1) % live.screens.length
    Object.assign(view, { zoom: 1, left: 0, top: 0 })
    dress()
  })
  const fullButton = tool('image', 'Tela cheia', async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen()
      else await document.documentElement.requestFullscreen()
    } catch { warn('Este celular não deixou abrir em tela cheia.') }
  })
  const bar = h('div', { class: 'aovivo-barra', role: 'toolbar', 'aria-label': 'Controles da tela' }, modeButton, keyButton, screenButton, fullButton, tool('more', 'Mais', more))

  function dress() {
    const can = live?.control
    modeButton.hidden = keyButton.hidden = !can
    if (!can) keyboard.hidden = true
    modeButton.lastChild.textContent = mode === 'mouse' ? 'Mouse' : 'Toque'
    screenButton.hidden = !live || live.screens.length < 2
    screenButton.lastChild.textContent = `Tela ${(live?.screen ?? 0) + 1}`
  }

  function more() {
    const listen = h('input', { type: 'checkbox', class: 'form-check-input', checked: hearing, onchange: () => setSound(listen.checked) })
    const quality = h('div', {})
    const choose = () => quality.replaceChildren(chips('Qualidade da imagem', KINDS, kind, async (key) => {
      kind = key
      if (live) live.kind = key
      choose()
      await dados.set('live-kind', key)
    }))
    choose()
    const content = [h('h3', { class: 'secao' }, 'Imagem'), quality, h('label', { class: 'escolha' }, listen, 'Ouvir o som do computador')]
    if (live?.control) {
      content.push(h('h3', { class: 'secao' }, 'Texto copiado'),
        h('div', { class: 'acoes' },
          button('Trazer de lá', async () => {
            const text = await live.clipboard()
            if (!text) return warn('Não há texto copiado no computador.')
            await navigator.clipboard.writeText(text)
            toast('Pronto para colar neste celular.')
          }, { icon: 'download' }),
          button('Enviar texto', () => { panel.close(); sendText() }, { icon: 'upload' })),
        h('h3', { class: 'secao' }, 'Atalhos'),
        h('div', { class: 'lista' }, SHORTCUTS.map(([name, key, extra]) => row({ title: name, detail: [...extra.map((item) => EXTRAS.find(([value]) => value === item)[1]), key === 'Escape' ? 'Esc' : key].join(' + '), onclick: () => { press(key, extra); panel.close() } }))),
        h('h3', { class: 'secao' }, 'Como usar'),
        h('ul', { class: 'dica' }, ['Um toque clica, e dois seguidos abrem.', 'Segure para clicar com o botão direito.', 'Segure e arraste para mover coisas.', 'Dois dedos na mesma direção rolam a página.', 'Abra ou feche dois dedos para o zoom.'].map((text) => h('li', {}, text))))
    }
    const panel = sheet('Mais', ...content)
  }

  function sendText() {
    const text = h('textarea', { class: 'form-control mb-3', rows: 5, 'aria-label': 'Texto para o computador', placeholder: 'Cole ou escreva aqui' })
    const panel = sheet(`Enviar texto a ${peer.name}`, text, button('Deixar pronto para colar', async () => {
      if (!text.value) return
      await live.clipboard(text.value)
      panel.close()
      toast('No computador, use Colar.')
    }, { kind: 'primary', class: 'btn btn-primary w-100' }))
  }

  function setSound(on) {
    hearing = on
    if (on && live) sound ??= speaker(live.rate)
    live?.hear(on)
    if (!on) {
      sound?.close()
      sound = null
    }
  }

  // Abrir, cair e voltar

  let turn = 0
  async function begin() {
    const mine = ++turn
    say(`Abrindo a tela de ${peer.name}…`)
    try {
      const opened = await open(id, {
        onImage: draw, onSound: (samples) => sound?.play(samples), onProblem: (error) => warn(error.message),
        onEnd: (error) => mine === turn && stopped(error),
      })
      if (!here || mine !== turn || document.hidden) return opened.close()
      live = opened
      Object.assign(live, { kind, screen: Math.min(screen, live.screens.length - 1) })
      ponte.awake(true)
      if (hearing) setSound(true)
      dress()
    } catch (error) {
      if (here && mine === turn) stopped(error)
    }
  }
  function stopped(error) {
    live = null
    ponte.awake(false)
    if (!here) return
    // Uma imagem parada pareceria a tela de agora.
    brush.fillRect(0, 0, canvas.width, canvas.height)
    shown = null
    point()
    dress()
    say(h('span', {}, error.message), button('Tentar de novo', begin, { kind: 'primary' }))
  }
  function pauseHere() {
    turn += 1
    touches.cancel()
    live?.close()
    live = null
    ponte.awake(false)
  }
  const seen = () => (document.hidden ? pauseHere() : begin())
  document.addEventListener('visibilitychange', seen)
  const watcher = new ResizeObserver(([{ contentRect }]) => {
    box = { width: Math.max(1, contentRect.width), height: Math.max(1, contentRect.height) }
    settle()
  })
  watcher.observe(stage)
  const fullscreen = () => {
    document.body.classList.toggle('deitada', Boolean(document.fullscreenElement))
    fullButton.lastChild.textContent = document.fullscreenElement ? 'Sair' : 'Tela cheia'
  }
  document.addEventListener('fullscreenchange', fullscreen)

  place.append(h('div', { class: 'aovivo' }, stage, keyboard, bar))
  dress()
  begin()
  return () => {
    here = false
    pauseHere()
    sound?.close()
    watcher.disconnect()
    document.removeEventListener('visibilitychange', seen)
    document.removeEventListener('fullscreenchange', fullscreen)
    document.body.classList.remove('deitada')
    if (document.fullscreenElement) document.exitFullscreen()
  }
}
