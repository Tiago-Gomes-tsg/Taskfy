// Um olho desenhado em um canvas. Pisca, olha em volta e para o toque, e descansa quando ninguém o vê.
import { h } from '../tela.js'
import { drawing, POSES, toward, variationFor } from './desenho.js'
import * as estado from './estado.js'

const FRAME = { idle: 220, waiting: 125, error: 125, listening: 66, thinking: 100, speaking: 66 }
const QUICK = 40
const BLINK = 240
const TOUCH = 2500
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches
const between = (low, high) => low + Math.random() * (high - low)

let touch = { x: 0, y: 0, at: -TOUCH }
if (typeof document !== 'undefined') document.addEventListener('pointerdown', ({ clientX, clientY }) => { touch = { x: clientX, y: clientY, at: performance.now() } }, { capture: true, passive: true })

const channels = (text) => {
  const [, hex] = /^#([0-9a-f]{6})$/i.exec(text.trim()) ?? [, 'ff79a8']
  return [0, 2, 4].map((at) => parseInt(hex.slice(at, at + 2), 16))
}
const mix = (one, other, part) => one.map((value, index) => value + (other[index] - value) * part)

/** `line` é a altura de uma letra na tela. */
export function eye({ width, height, line }) {
  const canvas = h('canvas', { 'aria-hidden': 'true' })
  const pen = canvas.getContext('2d')
  let picture
  let cell
  let pose
  let gaze = [0, 0]
  let goal = [0, 0]
  let lookAt = 0
  let blinkAt = performance.now() + between(1000, 3000)
  let blinking = -BLINK
  let turned = 0
  let before = performance.now()
  let timer
  let spent = 0

  function fit(size) {
    ({ width, height, line } = size)
    // Mais nítido que isto a vista não percebe, e custa bateria.
    const ratio = Math.min(3, devicePixelRatio || 1)
    const tall = Math.max(5, Math.round(line * ratio))
    cell = [Math.max(3, Math.round(tall * 0.55)), tall]
    const rows = Math.floor((height * ratio) / cell[1])
    const columns = Math.min(Math.floor((width * ratio) / cell[0]), Math.round(((rows * cell[1]) / cell[0]) * 2.15))
    picture = drawing(columns, rows, cell)
    canvas.width = columns * cell[0]
    canvas.height = rows * cell[1]
    canvas.style = `width:${canvas.width / ratio}px;height:${canvas.height / ratio}px`
    wake()
  }

  function look(now, passed) {
    const { state } = estado.now
    if (['idle', 'speaking', 'waiting'].includes(state) && now - touch.at < TOUCH) {
      const box = canvas.getBoundingClientRect()
      const [x, y] = [touch.x - box.x - box.width / 2, touch.y - box.y - box.height / 2]
      goal = [Math.max(-1, Math.min(1, x / 180)) * 0.62, Math.max(-1, Math.min(1, -y / 260)) * 0.26]
      lookAt = now + 1000
    } else if (now > lookAt) {
      const center = ['listening', 'waiting'].includes(state) || Math.random() < 0.35
      goal = center ? [0, 0] : [between(-0.6, 0.6), state === 'thinking' ? between(0.02, 0.22) : between(-0.18, 0.18)]
      lookAt = now + (state === 'thinking' ? between(700, 1600) : between(1600, 4500))
    }
    const part = 1 - Math.exp(-passed * 0.013)
    const steps = goal.map((value, axis) => (value - gaze[axis]) * part)
    gaze = gaze.map((value, axis) => value + steps[axis])
    if (now > blinkAt) {
      blinking = now
      blinkAt = now + (Math.random() < 0.18 ? 320 : between(2600, 6500))
    }
    return steps.some((step) => Math.abs(step) > 0.012) || now - blinking < BLINK
  }

  function lid(now) {
    const part = (now - blinking) / BLINK
    return part < 0 || part >= 1 ? 1 : Math.abs(part - 0.42) / (part < 0.42 ? 0.42 : 0.58)
  }

  function voice(clock) {
    if (performance.now() - estado.now.heard < 600) return estado.now.level
    if (estado.now.state !== 'speaking') return 0.12
    return 0.35 + 0.3 * Math.abs(Math.sin(clock * 5.1) * Math.sin(clock * 1.7)) + 0.2 * Math.abs(Math.sin(clock * 9.3))
  }

  function paint(still) {
    const started = performance.now()
    const { state, agent } = estado.now
    const variation = variationFor(agent)
    pose = still || !pose ? POSES[state] : toward(pose, POSES[state], 0.22)
    const clock = still ? 1 : (started / 1000) % 1000
    const { light, signs, warm } = picture.draw(pose, variation, clock, turned, still ? [0, 0] : gaze, still ? 1 : lid(started), still ? 0.5 : voice(clock))
    const style = getComputedStyle(document.documentElement)
    const token = (name) => channels(style.getPropertyValue(`--${name}`))
    const onLight = document.documentElement.dataset.bsTheme === 'light'
    let main = mix(token(variation[2]), channels('#B79CFF'), variation[3])
    let second = token(variation[2] === 'secondary' ? 'primary' : 'secondary')
    if (state === 'error') main = second = token('danger')
    else if (state === 'waiting') second = token('text')
    // Em um tema claro as letras são tinta em vez de luz.
    const inks = [0, 1, 2, 3, 4].map((step) => `rgb(${mix(main, second, step / 4).map((value) => Math.round(value * (onLight ? 0.5 : 1))).join(' ')})`)
    const [wide, tall] = cell
    pen.clearRect(0, 0, canvas.width, canvas.height)
    pen.font = `bold ${tall}px monospace`
    pen.textAlign = 'center'
    pen.textBaseline = 'middle'
    const haze = picture.plain ? 0.32 : 0.06
    for (let at = 0; at < light.length; at += 1) {
      if (light[at] < 0.02) continue
      const x = (at % picture.columns) * wide
      const y = Math.floor(at / picture.columns) * tall
      pen.fillStyle = inks[Math.round(warm[at] * 4)]
      pen.globalAlpha = light[at] * haze
      pen.fillRect(x, y, wide, tall)
      pen.globalAlpha = onLight ? 0.5 + 0.5 * light[at] : 0.3 + 0.7 * light[at]
      if (signs[at] !== ' ') pen.fillText(signs[at], x + wide / 2, y + tall / 2)
    }
    spent += (performance.now() - started - spent) * 0.2
  }

  function tick() {
    const now = performance.now()
    const passed = Math.min(300, now - before)
    before = now
    // Escondido, coberto pela troca de tela ou com o aplicativo fora da frente, ele não gasta bateria.
    if (document.hidden || !canvas.isConnected || !canvas.offsetParent) return (timer = null)
    const quick = look(now, passed)
    turned = (turned + (pose?.spin ?? 0) * (passed / 1000)) % 628.3185
    paint(false)
    timer = setTimeout(() => requestAnimationFrame(tick), Math.max(quick ? QUICK : FRAME[estado.now.state], spent * 10))
  }

  function wake() {
    clearTimeout(timer)
    timer = null
    if (!canvas.isConnected) return
    if (calm()) paint(true)
    else {
      before = performance.now()
      timer = setTimeout(tick)
    }
  }

  fit({ width, height, line })
  return { canvas, fit, wake, spent: () => spent, awake: () => timer !== null }
}

/** O olho grande de uma tela, que acorda sozinho quando a tela aparece. */
export function bigEye() {
  const drawn = eye({ width: 280, height: 140, line: 6 })
  const place = h('div', { class: 'olho-grande' }, drawn.canvas)
  const seen = () => (place.isConnected ? document.hidden || drawn.wake() : stop())
  const stop = () => {
    document.removeEventListener('visibilitychange', seen)
    unwatch()
  }
  const unwatch = estado.watch(seen)
  document.addEventListener('visibilitychange', seen)
  setTimeout(() => drawn.wake(), 200)
  return place
}
