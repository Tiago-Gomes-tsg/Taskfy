// Os dedos sobre a tela do computador viram mouse. Sem nada do navegador, para os testes rodarem sozinhos.
const HOLD = 450
const SLACK = 10
const TAP = 350
const WHEEL = 42 // Quantos pixels do dedo valem um passo da rodinha.
const FASTER = 1.5

const between = (value) => Math.min(1, Math.max(0, value))
const round = (value) => Math.round(value * 1e5) / 1e5

/**
 * `area()`: onde a imagem está, em pixels da tela do celular. `send(eventos)`, `zoom(vezes, x, y)`, `pan(x, y)`,
 * `zoomed()`, `mode()`: 'touch' (o toque é no lugar) ou 'mouse' (o dedo empurra a seta), `cursor`: { get, set },
 * `held()`: avisa que segurou.
 */
export function createTouches({ area, send, zoom, pan, zoomed, mode, cursor, held, extra = () => ({}) }) {
  const fingers = new Map()
  let start = null
  let pair = null
  let state = 'none' // none, wait, held, drag, scroll, pan, move, two
  let timer = 0

  const at = (x, y) => {
    const { left, top, width, height } = area()
    return { x: round(between((x - left) / width)), y: round(between((y - top) / height)) }
  }
  const spot = () => (mode() === 'mouse' ? cursor.get() : at(start.x, start.y))
  const place = (point) => {
    cursor.set(point)
    return point
  }
  const push = (dx, dy) => {
    const { width, height } = area()
    const now = cursor.get()
    return place({ x: round(between(now.x + (dx * FASTER) / width)), y: round(between(now.y + (dy * FASTER) / height)) })
  }
  const measure = () => {
    const [a, b] = [...fingers.values()]
    return { distance: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
  }
  const turn = (dx, dy) => ({ do: 'wheel', x: round(-dx / WHEEL), y: round(-dy / WHEEL) })

  function letGo() {
    clearTimeout(timer)
    if (state === 'drag') send([{ do: 'up', ...cursor.get() }])
  }

  return {
    down(id, x, y, time) {
      fingers.set(id, { x, y })
      if (fingers.size === 1) {
        start = { x, y, time }
        state = 'wait'
        timer = setTimeout(() => {
          state = 'held'
          held()
        }, HOLD)
      } else if (fingers.size === 2) {
        letGo()
        state = 'two'
        pair = { ...measure(), kind: '', time, begin: measure() }
      }
    },

    move(id, x, y) {
      const before = fingers.get(id)
      if (!before) return
      fingers.set(id, { x, y })
      const [dx, dy] = [x - before.x, y - before.y]
      if (state === 'two') {
        if (fingers.size !== 2) return
        const now = measure()
        if (!pair.kind) {
          if (Math.abs(now.distance - pair.begin.distance) > 24) pair.kind = 'zoom'
          else if (Math.hypot(now.x - pair.begin.x, now.y - pair.begin.y) > 14) pair.kind = 'scroll'
          else return
        }
        if (pair.kind === 'zoom') {
          zoom(now.distance / Math.max(1, pair.distance), now.x, now.y)
          pan(now.x - pair.x, now.y - pair.y)
        } else send([turn(now.x - pair.x, now.y - pair.y)])
        pair = { ...pair, ...now }
        return
      }
      if (state === 'wait' || state === 'held') {
        if (Math.hypot(x - start.x, y - start.y) < SLACK) {
          // O passo pequeno conta quando o movimento começar.
          fingers.set(id, before)
          return
        }
        clearTimeout(timer)
        if (state === 'held') {
          state = 'drag'
          send([{ do: 'down', ...place(spot()) }])
        } else if (mode() === 'mouse') state = 'move'
        else if (zoomed()) state = 'pan'
        else {
          state = 'scroll'
          send([{ do: 'move', ...place(spot()) }])
        }
      }
      if (state === 'drag') send([{ do: 'move', ...(mode() === 'mouse' ? push(dx, dy) : place(at(x, y))) }])
      else if (state === 'move') send([{ do: 'move', ...push(dx, dy) }])
      else if (state === 'pan') pan(dx, dy)
      else if (state === 'scroll') send([turn(dx, dy)])
    },

    up(id, time) {
      if (!fingers.delete(id)) return
      if (state === 'two') {
        if (fingers.size) return
        if (!pair.kind && time - pair.time < TAP) send([{ do: 'click', button: 'right', ...place(spot()), ...extra() }])
      } else {
        const was = state
        letGo()
        if (was === 'held') send([{ do: 'click', button: 'right', ...place(spot()), ...extra() }])
        else if (was === 'wait') send([{ do: 'click', button: 'left', ...place(spot()), ...extra() }])
      }
      if (!fingers.size) state = 'none'
    },

    /** O sistema tomou os dedos, por exemplo para voltar uma tela. */
    cancel() {
      letGo()
      fingers.clear()
      state = 'none'
    },
    busy: () => fingers.size > 0,
  }
}

/** O que mudou em um campo de texto, para repetir no computador: quantas letras apagar e o que escrever. */
export function typed(before, now) {
  const [old, fresh] = [[...before], [...now]]
  let same = 0
  while (same < old.length && same < fresh.length && old[same] === fresh[same]) same += 1
  return { erase: old.length - same, text: fresh.slice(same).join('') }
}

/** Um movimento seguido de outro não diz nada, e os passos da rodinha se somam. */
export function joinEvents(events) {
  const joined = []
  for (const event of events) {
    const last = joined.at(-1)
    if (last && last.do === 'move' && event.do === 'move') joined[joined.length - 1] = event
    else if (last && last.do === 'wheel' && event.do === 'wheel') joined[joined.length - 1] = { ...event, x: round(last.x + event.x), y: round(last.y + event.y) }
    else joined.push(event)
  }
  return joined
}

/** Onde a imagem fica: inteira e no meio, ou ampliada sem deixar vazio nas bordas. */
export function fit(box, image, view) {
  const scale = Math.min(box.width / image.width, box.height / image.height) * view.zoom
  const [width, height] = [image.width * scale, image.height * scale]
  const inside = (room, size, wanted) => (size <= room ? (room - size) / 2 : Math.min(0, Math.max(room - size, wanted)))
  return { left: inside(box.width, width, view.left), top: inside(box.height, height, view.top), width, height }
}
