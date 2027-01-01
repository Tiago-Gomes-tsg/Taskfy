// A página ampliada do leitor: dois dedos aproximam, um dedo leva para qualquer lado, dois toques vão e voltam.
export const MOST = 6
const TWICE = 2.5 // Quanto os dois toques aproximam.
const SLACK = 10
const TAP = 300

/** Sem deixar vazio nas bordas. O que cabe inteiro fica no meio. */
const inside = (room, size, wanted) => (size <= room ? (room - size) / 2 : Math.min(0, Math.max(room - size, wanted)))
export function settle({ scale, x, y }, page, box) {
  return { scale, x: inside(box.width, page.width * scale, x), y: inside(box.height, page.height * scale, y) }
}

/** Aproxima `times` vezes, com o ponto debaixo dos dedos parado no lugar. */
export function around(view, times, x, y) {
  const scale = Math.min(MOST, Math.max(1, view.scale * times))
  const real = scale / view.scale
  return { scale, x: x - (x - view.x) * real, y: y - (y - view.y) * real }
}

/**
 * `sheet`: onde a página está. `area()`: o pedaço da tela que a página ampliada ocupa. `turn(1 ou -1)`: passar o dedo
 * para o lado sem aproximar. `tap()`: um toque só. Devolve `reset()`, que volta ao tamanho normal, e `close()`.
 */
export function createLens(sheet, { area, turn, tap }) {
  const scroller = document.getElementById('app')
  let page = null // A página, e o tamanho dela sem aproximar. Só existe com ela ampliada.
  let box = null
  let view = null
  let pair = null
  let start = null // O toque de um dedo só: { x, y, time, moved }.
  let last = null
  let speed = [0, 0]
  let tapped = null
  let gliding = 0
  let single = 0

  const draw = () => {
    view = settle(view, page, box)
    page.node.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`
  }
  const stop = () => { cancelAnimationFrame(gliding); gliding = 0 }

  function open() {
    const node = sheet.firstElementChild
    if (page || !node) return Boolean(page)
    const { left, top, width, height } = node.getBoundingClientRect()
    if (!width || !height) return false
    box = area()
    page = { node, width, height, style: node.style.cssText }
    view = { scale: 1, x: left - box.left, y: top - box.top }
    // O lugar da página continua ocupado, para a tela não pular.
    sheet.parentElement.style.height = `${sheet.offsetHeight}px`
    sheet.classList.add('perto')
    Object.assign(sheet.style, { left: `${box.left}px`, top: `${box.top}px`, width: `${box.width}px`, height: `${box.height}px` })
    Object.assign(node.style, { width: `${width}px`, height: `${height}px` })
    return true
  }

  function reset() {
    stop()
    pair = null
    if (!page) return
    const { node, style } = page
    const top = box.top + view.y
    page = null
    sheet.classList.remove('perto')
    Object.assign(sheet.style, { left: '', top: '', width: '', height: '' })
    sheet.parentElement.style.height = ''
    node.style.cssText = style
    // Continua na altura em que estava.
    if (node.isConnected) scroller.scrollTop += node.getBoundingClientRect().top - top
  }

  const measure = ([a, b]) => ({ distance: Math.max(1, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY)), x: (a.clientX + b.clientX) / 2, y: (a.clientY + b.clientY) / 2 })
  const zoom = (times, x, y) => { view = around(view, times, x - box.left, y - box.top) }

  function glide() {
    let before = performance.now()
    const step = (now) => {
      const passed = Math.min(40, now - before)
      before = now
      const { x, y } = view
      view = { ...view, x: x + speed[0] * passed, y: y + speed[1] * passed }
      draw()
      speed = speed.map((value) => value * 0.996 ** passed)
      gliding = Math.hypot(...speed) > 0.03 && (view.x !== x || view.y !== y) ? requestAnimationFrame(step) : 0
    }
    gliding = requestAnimationFrame(step)
  }

  function down(event) {
    const running = gliding > 0
    stop()
    clearTimeout(single)
    const [touch] = event.touches
    if (event.touches.length === 1) {
      start = { x: touch.clientX, y: touch.clientY, time: event.timeStamp, moved: running } // Parar o embalo não é um toque.
      last = { x: touch.clientX, y: touch.clientY, time: event.timeStamp }
      speed = [0, 0]
      return
    }
    if (event.cancelable) event.preventDefault()
    start = tapped = null
    if (open()) pair = measure(event.touches)
  }

  function move(event) {
    const [touch] = event.touches
    if (page && event.cancelable) event.preventDefault()
    if (pair && event.touches.length > 1) {
      const now = measure(event.touches)
      view = { ...view, x: view.x + now.x - pair.x, y: view.y + now.y - pair.y }
      zoom(now.distance / pair.distance, now.x, now.y)
      pair = now
      return void draw()
    }
    if (start && Math.hypot(touch.clientX - start.x, touch.clientY - start.y) > SLACK) start.moved = true
    if (!page || !last || (start && !start.moved)) return
    const [dx, dy, passed] = [touch.clientX - last.x, touch.clientY - last.y, Math.max(1, event.timeStamp - last.time)]
    speed = [dx, dy].map((value, side) => speed[side] * 0.4 + (value / passed) * 0.6)
    last = { x: touch.clientX, y: touch.clientY, time: event.timeStamp }
    view = { ...view, x: view.x + dx, y: view.y + dy }
    draw()
  }

  function up(event) {
    const [left] = event.touches
    if (left) {
      // Sobrou um dedo da pinça: ele passa a levar a página.
      if (event.touches.length === 1) [pair, start, last, speed] = [null, null, { x: left.clientX, y: left.clientY, time: event.timeStamp }, [0, 0]]
      else if (pair) pair = measure(event.touches)
      return
    }
    pair = null
    const [touch] = event.changedTouches
    const [from, was] = [start, tapped]
    start = tapped = null
    if (page && view.scale < 1.05) return void reset()
    if (from && !from.moved && event.timeStamp - from.time < TAP) {
      if (!was || event.timeStamp - was.time > TAP || Math.hypot(touch.clientX - was.x, touch.clientY - was.y) > 40) {
        tapped = { x: touch.clientX, y: touch.clientY, time: event.timeStamp }
        single = setTimeout(tap, TAP)
      } else if (page) reset()
      else if (open()) {
        zoom(TWICE, touch.clientX, touch.clientY)
        draw()
      }
      return
    }
    if (page) {
      if (last && event.timeStamp - last.time < 60) glide()
      return
    }
    if (!from) return
    const [x, y] = [touch.clientX - from.x, touch.clientY - from.y]
    if (Math.abs(x) > 60 && Math.abs(x) > Math.abs(y) * 2) turn(x < 0 ? 1 : -1)
  }

  function cancel() {
    pair = start = last = tapped = null
    if (page && view.scale < 1.05) reset()
  }

  sheet.addEventListener('touchstart', down, { passive: false })
  sheet.addEventListener('touchmove', move, { passive: false })
  sheet.addEventListener('touchend', up)
  sheet.addEventListener('touchcancel', cancel)
  // Mostrar as barras do Android pode mudar só a altura. Nesse caso, a página fica ampliada onde está.
  const resized = () => {
    const now = page && area()
    if (!now) return
    if (Math.abs(now.width - box.width) > 1) return void reset()
    box = now
    Object.assign(sheet.style, { top: `${box.top}px`, height: `${box.height}px` })
    draw()
  }
  window.addEventListener('resize', resized)
  return { reset, close() { stop(); clearTimeout(single); window.removeEventListener('resize', resized) } }
}
