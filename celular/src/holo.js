// O fundo do tema Holograma: uma caverna de letras, desenhada uma vez por tamanho. As contas são as de taskfy/ui/holo/shell.py.
import { RAMP } from './olho/desenho.js'
import { move } from './tela.js'

const LINE = 13
const STRENGTH = 0.13 // Fraco, porque há texto por cima.
let kept = ''

export function cave(columns, rows) {
  const { abs, floor, max, sin } = Math
  const turn = (value) => value - floor(value)
  const light = new Float32Array(columns * rows)
  const horizon = rows * 0.74
  for (let x = 0; x < columns; x += 1) {
    const rock = 0.5 + 0.5 * sin(x * 0.071 + 1.3) * sin(x * 0.023 + 0.4)
    const points = abs(sin(x * 0.29 + 2 * sin(x * 0.05))) ** 5
    const middle = abs(x - columns / 2) / (columns / 2)
    const deep = rows * (0.05 + (0.12 + 0.2 * middle) * rock + 0.16 * points * (0.3 + 0.7 * middle))
    for (let y = 0; y < rows; y += 1) {
      const near = (y - horizon) / (rows - horizon)
      let value = y < deep ? (y >= deep - 1 ? 0.95 : 0.25 + (0.5 * y) / max(deep, 1)) : 0
      if (near > 0.02) {
        const along = abs(turn(((x - columns / 2) / columns / near) * 5 + 0.5) - 0.5) < 0.05 / near
        const across = abs(turn(0.9 / near + 0.5) - 0.5) < 0.09 / near
        if (along || across) value = 0.25 + 0.5 * near
      }
      light[y * columns + x] = value
    }
  }
  return light
}

function draw() {
  const root = document.documentElement
  const color = getComputedStyle(root).getPropertyValue('--primary').trim()
  const wanted = `${innerWidth} ${screen.height} ${color}`
  if (wanted === kept) return
  kept = wanted
  const ratio = Math.min(2, devicePixelRatio || 1)
  // A altura da tela inteira: abrir o teclado não redesenha nada.
  const [width, height, wide] = [innerWidth, Math.max(innerHeight, screen.height), LINE * 0.6]
  const canvas = document.createElement('canvas')
  canvas.width = width * ratio
  canvas.height = height * ratio
  const pen = canvas.getContext('2d')
  pen.scale(ratio, ratio)
  pen.font = `${LINE}px monospace`
  pen.fillStyle = color
  const [columns, rows] = [Math.ceil(width / wide), Math.ceil(height / LINE)]
  cave(columns, rows).forEach((value, at) => {
    if (value < 0.02) return
    pen.globalAlpha = (0.3 + 0.7 * value) * STRENGTH
    pen.fillText(RAMP[Math.min(RAMP.length - 1, Math.floor(value * RAMP.length))], (at % columns) * wide, (Math.floor(at / columns) + 1) * LINE)
  })
  root.style.setProperty('--caverna', `url(${canvas.toDataURL()})`)
}

let turning = false
/** Liga ou desliga o que só este tema tem. `show` mostra a luz que varre a tela quando ele é ligado. */
export function use(wanted, show) {
  const root = document.documentElement
  const was = root.dataset.holo !== undefined
  if (!wanted) {
    delete root.dataset.holo
    return
  }
  root.dataset.holo = ''
  draw()
  if (!turning) {
    turning = true
    window.addEventListener('resize', () => root.dataset.holo !== undefined && draw())
  }
  if (!show || was) return
  const light = document.createElement('div')
  light.className = 'varredura'
  document.body.append(light)
  const moving = move(light, [{ transform: 'translateY(-100%)' }, { transform: 'translateY(100vh)' }], 620)
  if (moving?.finished) moving.finished.finally(() => light.remove())
  else light.remove()
}
