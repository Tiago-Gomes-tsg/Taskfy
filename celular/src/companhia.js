// O olho que acompanha a pessoa por todas as telas, sem cobrir botões. A ideia é a de taskfy/ui/components/companion.py.
import * as dados from './dados.js'
import * as estado from './olho/estado.js'
import { eye } from './olho/olho.js'
import * as persona from './persona.js'
import { h } from './tela.js'

const STEP = 12
const EDGE = 8
const DETOUR = 3 // Quantos pixels ele anda a mais para cobrir um ponto a menos.
export const [CONTROL, TEXT, DRAWING, CARD] = [100_000, 40, 10, 1]
const SIZES = [{ width: 112, height: 56, line: 5 }, { width: 84, height: 44, line: 4 }]
const TALKING = { width: 150, height: 76, line: 5, caption: 22 }
const PRESSED = 'button, a, input, select, textarea, summary, label, [role=button], [role=checkbox], [contenteditable], audio'
const DRAWN = 'canvas, video, img, svg, progress, .capa, .barra'
// Ficam por cima do que rola: o que está atrás deles não conta.
const FIXED = '.topo, .escrever, .passar, .instalar'

let place
let caption
let drawn
let home
let size
let accepted = 0
let settling
let checking
let held = null
let spot = null // Onde ele está. Nulo antes da primeira vez.

export const visible = () => dados.get('eye') !== false

/** Quanto custa cobrir cada quadrado de uma área da tela. */
export function covers(root, area) {
  const [columns, rows] = [Math.ceil(area.width / STEP), Math.ceil(area.height / STEP)]
  const grid = new Float64Array(columns * rows)
  const fill = (box, cost, replace = false) => {
    const [left, right] = [Math.max(0, Math.floor((box.left - area.left) / STEP)), Math.min(columns, Math.ceil((box.right - area.left) / STEP))]
    const [top, bottom] = [Math.max(0, Math.floor((box.top - area.top) / STEP)), Math.min(rows, Math.ceil((box.bottom - area.top) / STEP))]
    for (let row = top; row < bottom; row += 1) {
      for (let column = left; column < right; column += 1) {
        const at = row * columns + column
        grid[at] = replace ? cost : Math.max(grid[at], cost)
      }
    }
  }
  const apart = (box) => box.bottom <= area.top || box.top >= area.bottom || box.right <= area.left || box.left >= area.right
  const range = document.createRange()
  const look = (node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      if (!node.data.trim()) return
      range.selectNodeContents(node)
      for (const box of range.getClientRects()) fill(box, TEXT)
      return
    }
    if (node.nodeType !== Node.ELEMENT_NODE || node.hidden || node.matches(FIXED)) return
    const box = node.getBoundingClientRect()
    if ((box.width || box.height) && apart(box)) return
    if (node.matches(PRESSED)) return fill(box, CONTROL)
    if (node.matches(DRAWN)) fill(box, DRAWING)
    else if (node.matches('.cartao, .lista')) fill(box, CARD)
    node.childNodes.forEach(look)
  }
  root.childNodes.forEach(look)
  for (const bar of root.querySelectorAll(FIXED)) {
    fill(bar.getBoundingClientRect(), 0, true)
    bar.childNodes.forEach(look)
  }
  return { grid, columns, rows }
}

/** O lugar mais perto de casa que cobre menos coisa. */
export function best({ grid, columns, rows }, { width, height }, [homeX, homeY]) {
  const [wide, tall] = [Math.ceil(width / STEP), Math.ceil(height / STEP)]
  // Somas, para qualquer retângulo ser quatro números.
  const sums = new Float64Array((columns + 1) * (rows + 1))
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      sums[(row + 1) * (columns + 1) + column + 1] = grid[row * columns + column] + sums[row * (columns + 1) + column + 1]
        + sums[(row + 1) * (columns + 1) + column] - sums[row * (columns + 1) + column]
    }
  }
  const at = (row, column) => sums[row * (columns + 1) + column]
  let found = { x: 0, y: 0, cost: Infinity, score: Infinity }
  for (let row = 0; row + tall <= rows; row += 1) {
    for (let column = 0; column + wide <= columns; column += 1) {
      const cost = at(row + tall, column + wide) - at(row, column + wide) - at(row + tall, column) + at(row, column)
      const score = cost * DETOUR + Math.hypot(column * STEP - homeX, row * STEP - homeY)
      if (score < found.score) found = { x: column * STEP, y: row * STEP, cost, score }
    }
  }
  return found
}

const app = () => document.getElementById('app')
function area() {
  const box = app().getBoundingClientRect()
  return new DOMRect(box.left + EDGE, box.top + EDGE, box.width - 2 * EDGE, box.height - 2 * EDGE)
}
const talking = () => estado.now.state === 'waiting' || (estado.now.source === 'voice' && estado.now.state !== 'idle')

function wear(next) {
  if (size === next) return
  size = next
  drawn.fit(size)
  place.style.width = `${size.width}px`
  place.style.height = `${size.height + (size.caption ?? 0)}px`
  caption.hidden = !size.caption
}

function through(wanted) {
  place.classList.toggle('apagado', wanted)
}

function go({ x, y }) {
  // Na primeira vez ele aparece no lugar, em vez de vir andando do canto da tela.
  if (!spot) {
    place.classList.add('levando')
    setTimeout(() => place.classList.remove('levando'), 60)
  }
  spot = { x, y }
  place.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`
}

function find() {
  if (held || place.hidden) return
  const where = area()
  if (where.width < 150 || where.height < 120) return
  const covered = covers(app(), where)
  let found
  for (const next of [...(talking() ? [TALKING] : []), ...SIZES]) {
    const whole = { width: next.width, height: next.height + (next.caption ?? 0) }
    found = best(covered, whole, [home[0] * (where.width - whole.width), home[1] * (where.height - whole.height)])
    wear(next)
    if (found.cost < CONTROL) break
  }
  accepted = found.cost
  through(found.cost >= CONTROL)
  go({ x: where.left + found.x, y: where.top + found.y })
}

function review() {
  const { state } = estado.now
  // Uma tela que já mostra o olho grande não precisa de outro.
  place.hidden = !(visible() || talking()) || Boolean(app().querySelector('.olho-grande'))
  const text = `${persona.name()}: ${estado.TEXTS[state]}`
  place.setAttribute('aria-label', `${text}. Abrir a conversa`)
  caption.textContent = state === 'waiting' ? 'Sua vez' : estado.TEXTS[state]
  place.classList.toggle('chamando', talking())
  if (place.hidden) return
  find()
  drawn.wake()
}

/** Outra tela abriu, ou a mesma foi redesenhada. */
export function arrive() {
  if (!place) return
  if (app().querySelector('.olho-grande')) place.hidden = true
  clearTimeout(settling)
  // Espera a entrada da tela terminar, para medir as coisas no lugar.
  settling = setTimeout(review, 170)
}

function check() {
  if (document.hidden || place.hidden || !spot || held || document.querySelector('dialog[open]')) return
  if (app().querySelector('.olho-grande')) return review()
  const box = new DOMRect(spot.x, spot.y, size.width, size.height + (size.caption ?? 0))
  const cost = covers(app(), box).grid.reduce((sum, value) => sum + value, 0)
  if (place.classList.contains('apagado') || cost > accepted + CARD * 40) find()
}

function open() {
  const { where, state } = estado.now
  location.hash = state !== 'idle' && where ? where : '#/agente'
}

function listen() {
  let start
  let moved = false
  place.addEventListener('pointerdown', (event) => {
    held = { x: event.clientX - spot.x, y: event.clientY - spot.y }
    start = [event.clientX, event.clientY]
    moved = false
    place.setPointerCapture(event.pointerId)
  })
  place.addEventListener('pointermove', (event) => {
    if (!held || (!moved && Math.hypot(event.clientX - start[0], event.clientY - start[1]) < 10)) return
    moved = true
    place.classList.add('levando')
    const where = area()
    go({
      x: Math.max(where.left, Math.min(where.right - place.offsetWidth, event.clientX - held.x)),
      y: Math.max(where.top, Math.min(where.bottom - place.offsetHeight, event.clientY - held.y)),
    })
  })
  const end = () => {
    held = null
    place.classList.remove('levando')
    if (!moved) return
    const where = area()
    home = [(spot.x - where.left) / Math.max(1, where.width - place.offsetWidth), (spot.y - where.top) / Math.max(1, where.height - place.offsetHeight)]
    dados.set('eyePlace', home)
    find()
  }
  place.addEventListener('pointerup', end)
  place.addEventListener('pointercancel', end)
  // Arrastar termina em um clique, que não é para abrir a conversa.
  place.addEventListener('click', () => (moved ? (moved = false) : open()))
  // Enquanto a tela rola, os botões passam por baixo dele e continuam podendo ser tocados.
  let resting
  app().addEventListener('scroll', () => {
    if (place.hidden) return
    through(true)
    clearTimeout(resting)
    resting = setTimeout(find, 180)
  }, { passive: true })
  window.addEventListener('resize', arrive)
  document.addEventListener('visibilitychange', () => {
    watch()
    document.hidden || review()
  })
}

/** Com o aplicativo fora da frente, nenhum relógio dele acorda o processador. */
function watch() {
  clearInterval(checking)
  checking = document.hidden ? null : setInterval(check, 900)
}

export function start() {
  drawn = eye(SIZES[0])
  caption = h('span', { hidden: true })
  place = h('button', { type: 'button', id: 'olho', hidden: true }, drawn.canvas, caption)
  home = dados.get('eyePlace') ?? [1, 1]
  document.body.append(place)
  wear(SIZES[0])
  listen()
  estado.watch(review)
  watch()
  arrive()
}

export const settings = {
  async show(wanted) {
    await dados.set('eye', wanted)
    review()
  },
  async goHome() {
    home = [1, 1]
    await dados.set('eyePlace', home)
    review()
  },
  review: () => place && review(),
}
