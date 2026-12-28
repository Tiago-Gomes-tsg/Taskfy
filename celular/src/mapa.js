// O mapa das notas: um ponto para cada uma e uma linha para cada ligação, num plano ou num globo que gira.
// Segue taskfy/ui/components/note_map.py, e um teste compara as contas dos dois.

export const MOST = 300 // As mais ligadas entram primeiro.
const TURN = 0.1 // Quanto o globo gira sozinho em um segundo.
const REST = 6000 // Depois de um toque, ele espera isto para voltar a girar.
const FRAME = 50
const FAR = 4
const HIGH = 1.8
const EYE = 3.2
const TILT = 0.35
const NAMES = 60
const clamp = (value, low, high) => Math.min(high, Math.max(low, value))
const length = (point) => Math.hypot(...point)

/** Lugares entre -1 e 1, ou numa bola: os pontos se afastam uns dos outros e as linhas os aproximam. */
export function arrange(count, pairs, steps = 160, globe = false) {
  const size = globe ? 3 : 2
  let places = Array.from({ length: count }, (_, index) => {
    const [turn, part] = [index * 2.399963, (index + 0.5) / count]
    if (!globe) return [Math.cos(turn) * Math.sqrt(part), Math.sin(turn) * Math.sqrt(part)]
    const height = 1 - 2 * part
    const around = Math.sqrt(1 - height ** 2)
    return [Math.cos(turn) * around, height, Math.sin(turn) * around]
  })
  const near = (globe ? 2 : 1) / Math.sqrt(count)
  const hold = globe ? 0.3 : 0.5
  for (let step = 0; step < steps; step += 1) {
    const moves = places.map(() => new Array(size).fill(0))
    for (let one = 0; one < count; one += 1) {
      for (let other = one + 1; other < count; other += 1) {
        let square = 0
        for (let axis = 0; axis < size; axis += 1) square += (places[one][axis] - places[other][axis]) ** 2
        const push = near ** 2 / Math.max(square, 1e-6)
        for (let axis = 0; axis < size; axis += 1) {
          const part = (places[one][axis] - places[other][axis]) * push
          moves[one][axis] += part
          moves[other][axis] -= part
        }
      }
    }
    for (const [one, other] of pairs) {
      const line = places[one].map((value, axis) => value - places[other][axis])
      const pull = length(line) / near * hold
      line.forEach((value, axis) => { moves[one][axis] -= value * pull; moves[other][axis] += value * pull })
    }
    const most = 0.12 * (1 - step / steps) + 0.002
    places = places.map((place, index) => {
      const move = globe ? moves[index] : moves[index].map((value, axis) => value - place[axis] * near * 12)
      const long = Math.max(length(move), 1e-9)
      return place.map((value, axis) => value + move[axis] * Math.min(long, most) / long)
    })
    if (globe) {
      const mean = [0, 1, 2].map((axis) => places.reduce((sum, place) => sum + place[axis], 0) / count)
      places = places.map((place) => {
        const moved = place.map((value, axis) => value - mean[axis] / 2)
        const long = Math.max(length(moved), 1e-6)
        return moved.map((value) => value / long)
      })
    }
  }
  if (globe || !count) return places
  const middle = [0, 1].map((axis) => (Math.max(...places.map((place) => place[axis])) + Math.min(...places.map((place) => place[axis]))) / 2)
  places = places.map((place) => place.map((value, axis) => value - middle[axis]))
  const most = [0, 1].map((axis) => Math.max(1e-6, ...places.map((place) => Math.abs(place[axis]))))
  return places.map((place) => place.map((value, axis) => value / most[axis]))
}

/** A matriz do globo: para a direita, para baixo e para perto da pessoa. */
export function turned(yaw, pitch) {
  const [a, b, c, d] = [Math.cos(yaw), Math.sin(yaw), Math.cos(pitch), Math.sin(pitch)]
  return [[a, 0, b], [b * d, c, -a * d], [-b * c, d, a * c]]
}

/** Onde fica cada nome, em volta do ponto, sem cobrir outro nome nem outro ponto. Os que não cabem ficam de fora. */
export function placeNames(wanted, points, sides, height, room, always = new Set()) {
  const placed = new Map()
  const boxes = []
  for (const [index, x, y, size, width] of wanted) {
    const [gap, near] = [size + 3, size * 0.7 + 1]
    const inside = Math.min(Math.max(x - width / 2, 2), Math.max(2, room[0] - width - 2))
    const corners = [[inside, y + gap], [inside, y - gap - height], [x + gap, y - height / 2], [x - gap - width, y - height / 2],
      [x + near, y + near], [x - near - width, y + near], [x + near, y - near - height], [x - near - width, y - near - height]]
    const first = sides.get(index) ?? 0
    let best = null
    for (const side of [first, ...[...corners.keys()].filter((item) => item !== first)]) {
      const [left, top] = corners[side]
      if (boxes.some((box) => left < box[2] && box[0] < left + width && top < box[3] && box[1] < top + height)) continue
      let covered = 3 * (left < 2 || top < 2 || left + width > room[0] - 2 || top + height > room[1] - 2)
      for (const point of points) covered += Math.hypot(clamp(point[0], left, left + width) - point[0], clamp(point[1], top, top + height) - point[1]) < point[2]
      if (!best || covered < best[0]) best = [covered, side]
      if (!covered) break
    }
    if (!best || (best[0] && !always.has(index))) continue
    sides.set(index, best[1])
    const [left, top] = corners[best[1]]
    boxes.push([left, top, left + width, top + height])
    placed.set(index, [left, top])
  }
  return placed
}

/** O que desenhar: as notas, as linhas e os lugares de cada desenho. */
export function prepare(notes, pairs) {
  const links = notes.map(() => 0)
  for (const [one, other] of pairs) { links[one] += 1; links[other] += 1 }
  const chosen = [...notes.keys()].sort((a, b) => links[b] - links[a]).slice(0, MOST)
  const order = new Map(chosen.map((old, index) => [old, index]))
  const lines = pairs.filter(([one, other]) => order.has(one) && order.has(other)).map(([one, other]) => [order.get(one), order.get(other)])
  return { notes: chosen.map((index) => notes[index]), pairs: lines, leftOut: notes.length - chosen.length,
    tidy: { flat: arrange(chosen.length, lines), globe: arrange(chosen.length, lines, 160, true) } }
}

const rgb = (color) => [1, 3, 5].map((at) => parseInt(color.slice(at, at + 2), 16))
const mixed = (one, other, part) => one.map((value, index) => Math.round(value + (other[index] - value) * part))
const paint = (color, alpha = 1) => `rgb(${color.join(' ')} / ${alpha})`

/** As cores do tema. O fundo clareia nos temas escuros, para o mapa se destacar sem cansar a vista. */
function look() {
  const style = getComputedStyle(document.documentElement)
  const [text, muted, primary, accent, surface, back, line] = ['text', 'muted', 'primary', 'accent', 'surface-3', 'surface-2', 'line'].map((name) => rgb(style.getPropertyValue(`--${name}`).trim()))
  const light = ([r, g, b]) => 0.299 * r + 0.587 * g + 0.114 * b
  const ground = (least) => {
    let color = surface
    for (let part = 1; part < 13 && light(text) > 128 && light(color) < least; part += 1) color = mixed(surface, text, part * 0.03)
    return color
  }
  return { text, primary, accent, back, line, links: mixed(text, muted, 0.4), near: ground(82), far: ground(62) }
}

// Onde a pessoa deixou a vista. Fica aqui porque a tela pode ser desenhada de novo a qualquer mudança.
const view = { zoom: 1, move: [0, 0], free: false, yaw: 0.5, pitch: TILT, reach: 1, still: 0 }

/** Desenha no `canvas`. `state` guarda { deep, moved }, e `save` é chamado quando a pessoa muda algo dele. */
export function show(canvas, drawing, state, { special, name, choose, save }) {
  const pen = canvas.getContext('2d')
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
  const { notes, pairs, tidy } = drawing
  const near = notes.map(() => new Set())
  for (const [one, other] of pairs) { near[one].add(other); near[other].add(one) }
  const sizes = near.map((links) => Math.min(20, 5 + 2 * Math.sqrt(links.size)))
  const places = {}
  for (const kind of ['flat', 'globe']) places[kind] = tidy[kind].map((place, index) => state.moved[kind][notes[index].path] ?? place)
  const sides = new Map()
  const fingers = new Map()
  let [wide, high] = [0, 0]
  let held = null
  let dragged = false
  let animation = null
  let asked = 0
  let last = performance.now()
  let colors = look()

  const kind = () => (state.deep ? 'globe' : 'flat')
  const middle = () => [wide / 2, high / 2]
  const radius = () => Math.max(40, Math.min(wide, high) / 2 - 24) * view.reach
  const scale = () => [Math.max(40, wide / 2 - 30), Math.max(40, high / 2 - 34)]
  const touch = () => { view.still = performance.now() + REST }
  const draw = () => { asked ||= requestAnimationFrame(() => { asked = 0; drawNow() }) }

  /** O que mostra todos os pontos: o zoom e o lugar do plano, ou a distância do globo. */
  function fit() {
    if (state.deep) {
      const farthest = Math.max(1, ...places.globe.map(length))
      return [TILT, Math.sqrt(EYE ** 2 - farthest ** 2) / EYE / farthest * (farthest <= 1 ? 1.05 : 1)]
    }
    if (!notes.length) return [1, 0, 0]
    const spots = places.flat.map((place) => place.map((value, axis) => value * scale()[axis]))
    const [low, top] = [Math.min, Math.max].map((pick) => [0, 1].map((axis) => pick(...spots.map((spot) => spot[axis]))))
    const zoom = clamp(Math.min(...[wide - 70, high - 70].map((room, axis) => Math.max(room, 60) / Math.max(top[axis] - low[axis], 1))), 0.1, 1.6)
    return [zoom, ...[0, 1].map((axis) => -(low[axis] + top[axis]) / 2 * zoom)]
  }

  function project(points) {
    const rows = turned(view.yaw, view.pitch)
    const [far, center] = [radius(), middle()]
    return points.map((point) => {
      const [x, y, z] = rows.map((row) => row[0] * point[0] + row[1] * point[1] + row[2] * point[2])
      const depth = EYE / Math.max(EYE - z, 0.6) * far
      return [x * depth + center[0], y * depth + center[1], z]
    })
  }

  function screen() {
    if (state.deep) return project(places.globe)
    if (!view.free && !animation && held === null) {
      const [zoom, ...move] = fit()
      Object.assign(view, { zoom, move })
    }
    const [size, center] = [scale(), middle()]
    return places.flat.map((place) => [...[0, 1].map((axis) => place[axis] * size[axis] * view.zoom + center[axis] + view.move[axis]), 1])
  }

  /** Por mais longe que o plano seja levado, um ponto continua à vista. */
  function keepNear() {
    let best = null
    for (const spot of screen()) {
      const back = [wide, high].map((room, axis) => { const edge = Math.min(40, room / 4); return clamp(spot[axis], edge, room - edge) - spot[axis] })
      if (!best || length(back) < length(best)) best = back
    }
    if (best) view.move = view.move.map((value, axis) => value + best[axis])
  }

  function push(right, down) {
    if (state.deep) {
      view.yaw = (view.yaw + right / radius()) % (Math.PI * 2)
      view.pitch = clamp(view.pitch - down / radius(), -1.5, 1.5)
    } else {
      screen()
      view.move = [view.move[0] + right, view.move[1] + down]
      view.free = true
      keepNear()
    }
  }

  function closer(times, [x, y]) {
    if (state.deep) view.reach = clamp(view.reach * times, 0.3, 6)
    else {
      screen()
      const zoom = clamp(view.zoom * times, 0.1, 8)
      const away = [x - wide / 2, y - high / 2]
      view.move = away.map((value, axis) => value - (value - view.move[axis]) * zoom / view.zoom)
      Object.assign(view, { zoom, free: true })
      keepNear()
    }
  }

  function carry(index, right, down) {
    let place = places[kind()][index]
    if (state.deep) {
      const rows = turned(view.yaw, view.pitch)
      const depth = rows[2].reduce((sum, value, axis) => sum + value * place[axis], 0)
      const step = [right, down].map((value) => value / radius() * Math.max(EYE - depth, 0.6) / EYE)
      place = place.map((value, axis) => value + step[0] * rows[0][axis] + step[1] * rows[1][axis])
      const long = Math.max(1e-6, length(place))
      place = place.map((value) => value * Math.min(1, HIGH / long))
    } else place = [right, down].map((value, axis) => clamp(place[axis] + value / (scale()[axis] * view.zoom), -FAR, FAR))
    places[kind()][index] = place
  }

  function animate(step, done) {
    const start = performance.now()
    const finish = () => { cancelAnimationFrame(animation?.frame); animation = null; step(1); done?.(); draw() }
    if (calm) return finish()
    const move = (now) => {
      const part = clamp((now - start) / 350, 0, 1)
      if (part >= 1) return finish()
      step(1 - (1 - part) ** 3)
      drawNow()
      animation.frame = requestAnimationFrame(move)
    }
    animation = { finish, frame: requestAnimationFrame(move) }
  }
  const stop = () => { while (animation) animation.finish() }

  function center() {
    stop()
    touch()
    const start = state.deep ? [view.pitch, view.reach] : [view.zoom, ...view.move]
    const end = fit()
    animate((part) => {
      const [first, ...others] = start.map((value, index) => value + (end[index] - value) * part)
      if (state.deep) Object.assign(view, { pitch: first, reach: others[0] })
      else Object.assign(view, { zoom: first, move: others })
    }, () => { view.free = false })
  }

  function organize() {
    stop()
    touch()
    const [which, start] = [kind(), places[kind()]]
    state.moved[which] = {}
    animate((part) => { places[which] = start.map((place, index) => place.map((value, axis) => value + (tidy[which][index][axis] - value) * part)) }, center)
    save()
  }

  const strength = (depth) => (state.deep ? 0.35 + 0.65 * clamp((depth + 1) / 1.4, 0, 1) : 1)

  function drawGround() {
    const [x, y] = middle()
    const light = pen.createRadialGradient(x, y, 0, x, y, Math.max(wide, high) * 0.62)
    light.addColorStop(0, paint(colors.near))
    light.addColorStop(1, paint(colors.far))
    pen.fillStyle = light
    pen.fillRect(0, 0, wide, high)
    if (!state.deep) {
      let gap = 42 * view.zoom
      while (gap < 30) gap *= 2
      while (gap > 70) gap /= 2
      pen.fillStyle = paint(colors.text, 0.15)
      for (let left = ((x + view.move[0]) % gap + gap) % gap; left < wide; left += gap) {
        for (let top = ((y + view.move[1]) % gap + gap) % gap; top < high; top += gap) pen.fillRect(left - 1, top - 1, 2, 2)
      }
      return
    }
    const edge = radius() * EYE / Math.sqrt(EYE ** 2 - 1)
    const ball = pen.createRadialGradient(x - edge * 0.35, y - edge * 0.4, 0, x - edge * 0.35, y - edge * 0.4, edge * 1.5)
    for (const [place, alpha] of [[0, 0.18], [0.7, 0.08], [1, 0.03]]) ball.addColorStop(place, paint(colors.primary, alpha))
    pen.beginPath()
    pen.arc(x, y, edge, 0, Math.PI * 2)
    pen.fillStyle = ball
    pen.fill()
    pen.strokeStyle = paint(colors.primary, 0.47)
    pen.lineWidth = 1.2
    pen.stroke()
    const turn = Array.from({ length: 41 }, (_, index) => index / 40 * Math.PI * 2)
    const angle = (degrees) => degrees * Math.PI / 180
    const rings = [-60, -30, 0, 30, 60].map(angle).map((up) => turn.map((at) => [Math.cos(at) * Math.cos(up), Math.sin(up), Math.sin(at) * Math.cos(up)]))
    rings.push(...[0, 30, 60, 90, 120, 150].map(angle).map((side) => turn.map((at) => [Math.cos(at) * Math.cos(side), Math.sin(at), Math.cos(at) * Math.sin(side)])))
    const seen = rings.map(project)
    pen.lineWidth = 1
    for (const front of [false, true]) {
      pen.beginPath()
      for (const ring of seen) for (let at = 1; at < ring.length; at += 1) if (ring[at - 1][2] > 0 === front) { pen.moveTo(ring[at - 1][0], ring[at - 1][1]); pen.lineTo(ring[at][0], ring[at][1]) }
      pen.strokeStyle = paint(colors.text, front ? 0.17 : 0.06)
      pen.stroke()
    }
  }

  function drawLines(seen) {
    let bends = null
    if (state.deep) { // As linhas acompanham a bola, em vez de atravessá-la.
      bends = project(pairs.map(([one, other]) => {
        const [a, b] = [places.globe[one], places.globe[other]]
        const half = a.map((value, axis) => (value + b[axis]) / 2)
        const wanted = (length(a) + length(b)) / 2 * 1.04
        return half.map((value) => 2 * value * wanted / Math.max(length(half), 0.25) - value)
      }))
    }
    pairs.forEach(([one, other], index) => {
      const chosen = held === one || held === other
      pen.beginPath()
      pen.moveTo(seen[one][0], seen[one][1])
      if (bends) pen.quadraticCurveTo(bends[index][0], bends[index][1], seen[other][0], seen[other][1])
      else pen.lineTo(seen[other][0], seen[other][1])
      pen.strokeStyle = chosen ? paint(colors.primary, 0.95) : paint(colors.links, 0.5 * strength(Math.min(seen[one][2], seen[other][2])))
      pen.lineWidth = chosen ? 2.2 : 1.2
      pen.stroke()
    })
  }

  function drawNow() {
    if (!wide) return
    drawGround()
    const seen = screen()
    drawLines(seen)
    const shownSizes = sizes.map((size, index) => (state.deep ? Math.max(2.5, size * (0.8 + 0.2 * seen[index][2])) : size))
    for (const index of [...notes.keys()].sort((a, b) => seen[a][2] - seen[b][2])) {
      const alpha = strength(seen[index][2])
      pen.beginPath()
      pen.arc(seen[index][0], seen[index][1], shownSizes[index], 0, Math.PI * 2)
      pen.fillStyle = paint(special(notes[index]) ? colors.accent : colors.primary, alpha)
      pen.fill()
      pen.strokeStyle = paint(colors.text, index === held ? 1 : alpha * 0.45)
      pen.lineWidth = index === held ? 2.6 : 1
      pen.stroke()
    }
    drawNames(seen, shownSizes)
  }

  function drawNames(seen, shownSizes) {
    pen.font = '12px system-ui, Roboto, sans-serif'
    pen.textBaseline = 'middle'
    const rank = (index) => (index === held ? -1000 : 0) - near[index].size - (state.deep ? 4 * seen[index][2] : 0)
    const shown = [...notes.keys()].filter((index) => seen[index][2] > -0.1 && seen[index][0] > -40 && seen[index][0] < wide + 40 && seen[index][1] > -20 && seen[index][1] < high + 20)
    const wanted = shown.sort((a, b) => rank(a) - rank(b)).slice(0, NAMES).map((index) => {
      let text = name(notes[index])
      if (text.length > 24) text = `${text.slice(0, 23).trimEnd()}…`
      return { index, text, box: [index, seen[index][0], seen[index][1], shownSizes[index], pen.measureText(text).width + 10] }
    })
    const placed = placeNames(wanted.map((item) => item.box), seen.map((spot, index) => [spot[0], spot[1], shownSizes[index]]), sides, 18, [wide, high], new Set([held]))
    for (const { index, text, box } of wanted) {
      if (!placed.has(index)) continue
      const [left, top] = placed.get(index)
      const alpha = strength(seen[index][2])
      pen.fillStyle = paint(colors.back, 0.78 * alpha)
      pen.beginPath()
      pen.roundRect(left, top, box[4], 18, 5)
      pen.fill()
      pen.fillStyle = paint(colors.text, alpha)
      pen.fillText(text, left + 5, top + 9.5)
    }
  }

  // Dedos

  const where = (event) => { const box = canvas.getBoundingClientRect(); return [event.clientX - box.left, event.clientY - box.top] }
  function at([x, y]) {
    let best = null
    screen().forEach((spot, index) => {
      // O dedo é maior que o ponto. No globo, o da frente ganha.
      const away = Math.hypot(spot[0] - x, spot[1] - y) - sizes[index]
      if (away < 14 && (!best || away - spot[2] * 6 < best[0])) best = [away - spot[2] * 6, index]
    })
    return best?.[1] ?? null
  }
  canvas.addEventListener('pointerdown', (event) => {
    if (event.button) return
    stop()
    touch()
    canvas.setPointerCapture(event.pointerId)
    fingers.set(event.pointerId, where(event))
    if (fingers.size === 1) [held, dragged] = [at(where(event)), false]
    else drop()
    draw()
  })
  /** Solta o ponto, e guarda o lugar dele se foi arrastado. */
  function drop() {
    if (held !== null && dragged) {
      state.moved[kind()][notes[held].path] = places[kind()][held].map((value) => Math.round(value * 1e4) / 1e4)
      save()
    }
    held = null
    dragged = true // O que sobrar deste toque não abre uma nota.
  }
  canvas.addEventListener('pointermove', (event) => {
    const before = fingers.get(event.pointerId)
    if (!before) return
    const now = where(event)
    if (!dragged && Math.hypot(now[0] - before[0], now[1] - before[1]) < 8) return
    touch()
    if (fingers.size === 1) {
      dragged = true
      view.free = true
      if (held === null) push(now[0] - before[0], now[1] - before[1])
      else carry(held, now[0] - before[0], now[1] - before[1])
    } else {
      const other = [...fingers].find(([id]) => id !== event.pointerId)[1]
      const spread = (point) => Math.max(20, Math.hypot(point[0] - other[0], point[1] - other[1]))
      closer(spread(now) / spread(before), [(now[0] + other[0]) / 2, (now[1] + other[1]) / 2])
      if (!state.deep) push((now[0] - before[0]) / 2, (now[1] - before[1]) / 2)
    }
    fingers.set(event.pointerId, now)
    draw()
  })
  const lift = (event) => {
    if (!fingers.delete(event.pointerId) || fingers.size) return
    touch()
    const chosen = event.type === 'pointerup' && !dragged ? held : null
    drop()
    draw()
    if (chosen !== null) choose(notes[chosen])
  }
  canvas.addEventListener('pointerup', lift)
  canvas.addEventListener('pointercancel', lift)
  canvas.addEventListener('wheel', (event) => { event.preventDefault(); stop(); touch(); closer(1.0015 ** -event.deltaY, where(event)); draw() }, { passive: false })

  const size = new ResizeObserver(() => {
    const sharp = Math.min(2, devicePixelRatio || 1)
    ;[wide, high] = [canvas.clientWidth, canvas.clientHeight]
    Object.assign(canvas, { width: Math.round(wide * sharp), height: Math.round(high * sharp) })
    pen.setTransform(sharp, 0, 0, sharp, 0, 0)
    colors = look()
    drawNow()
  })
  size.observe(canvas)
  const timer = calm ? 0 : setInterval(() => {
    const now = performance.now()
    const passed = Math.min(0.2, (now - last) / 1000)
    last = now
    if (!state.deep || document.hidden || fingers.size || animation || now < view.still || document.querySelector('dialog[open]')) return
    view.yaw = (view.yaw + TURN * passed) % (Math.PI * 2)
    draw()
  }, FRAME)

  return {
    center, organize,
    use(deep) { stop(); state.deep = deep; sides.clear(); save(); draw() },
    leave() { size.disconnect(); clearInterval(timer); cancelAnimationFrame(asked); cancelAnimationFrame(animation?.frame) },
  }
}
