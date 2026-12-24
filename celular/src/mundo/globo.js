// O globo na tela. Ele só desenha quando algo muda: parado, sem vento ligado, é um quadro por segundo ou nenhum.
import desenho from '../mundo.json'
import { sun, unit, wrap } from './ceu.js'
import { axes, DISTANCE, ground, moving, projector, radius, windLines } from './contas.js'

const files = import.meta.glob('../../../taskfy/resources/world/*', { query: '?url', import: 'default', eager: true })
const fileUrl = (name) => Object.entries(files).find(([path]) => path.endsWith(`/${name}`))[1]

const ORDER = ['events', 'quakes', 'ships', 'launches', 'planes', 'satellites']
const PICK = ['launches', 'satellites', 'planes', 'ships', 'quakes', 'events']
const MOVES = ['planes', 'ships', 'satellites']
const MAX_ZOOM = 16
const SHARP = 1.5 // Mais pontos por pixel gastam bateria e quase não aparecem.
const LIVELY = 50
const CALM = 1000
const QUIET = 180_000 // Sem toque por este tempo, o vento e o giro param.
const clamp = (value, low, high) => Math.min(high, Math.max(low, value))
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** O mapa que vem com o aplicativo (Natural Earth, domínio público). */
let atlas
export function loadAtlas() {
  atlas ??= readAtlas().catch((error) => { atlas = null; throw error })
  return atlas
}

async function readAtlas() {
  const picture = async (name) => createImageBitmap(await (await fetch(fileUrl(name))).blob(), { colorSpaceConversion: 'none' })
  const [{ default: JSZip }, land, names, packed] = await Promise.all([
    import('jszip'), picture('land.png'),
    fetch(fileUrl('names.json')).then((reply) => reply.json()),
    fetch(fileUrl('lines.npz')).then((reply) => reply.arrayBuffer()),
  ])
  const zip = await JSZip.loadAsync(packed)
  const lines = async (name) => {
    const data = await zip.file(`${name}.npy`).async('arraybuffer')
    // O formato do NumPy: 10 bytes, o cabeçalho e os números, em centésimos de grau.
    const degrees = new Int16Array(data.slice(10 + new DataView(data).getUint16(8, true)))
    const points = new Float32Array(degrees.length / 2 * 3)
    for (let index = 0; index < degrees.length / 2; index += 1) {
      points.set(unit(degrees[index * 2] / 100, degrees[index * 2 + 1] / 100, 1.0008), index * 3)
    }
    return points
  }
  const labels = [
    ...names.countries.map(([name, lon, lat, rank]) => ({ name, place: unit(lon, lat), zoom: 1.9 + rank * 0.45, city: false })),
    ...names.cities.map(([name, lon, lat, people]) => ({ name, lon, lat, place: unit(lon, lat), city: true, zoom: people > 6000 ? 3.2 : people > 2000 ? 4.5 : people > 700 ? 6.5 : 9 })),
  ]
  let numbers
  const country = async (longitude, latitude) => {
    if (!numbers) {
      const image = await picture('countries.png')
      const pen = new OffscreenCanvas(image.width, image.height).getContext('2d', { willReadFrequently: true })
      pen.drawImage(image, 0, 0)
      const { data } = pen.getImageData(0, 0, image.width, image.height)
      numbers = { width: image.width, height: image.height, data: Uint8Array.from({ length: data.length / 4 }, (_, index) => data[index * 4]) }
    }
    const row = clamp(Math.floor((90 - latitude) / 180 * numbers.height), 0, numbers.height - 1)
    const column = Math.floor((longitude + 180) / 360 * numbers.width) % numbers.width
    return names.countries[numbers.data[row * numbers.width + column] - 1]?.[0] ?? ''
  }
  return { land, labels, coast: await lines('coast'), borders: await lines('borders'), lights: lightsOf(names.cities), country }
}

/** À noite, a luz de cada cidade cresce com quem mora nela. */
function lightsOf(cities) {
  const lights = new Uint8Array(1024 * 512)
  const add = (x, y, power) => {
    const at = y * 1024 + (x + 1024) % 1024
    lights[at] = Math.max(lights[at], power * 255)
  }
  for (const [, lon, lat, people] of cities) {
    const [x, y] = [Math.floor((lon + 180) / 360 * 1024) % 1024, clamp(Math.floor((90 - lat) / 180 * 512), 1, 510)]
    const power = Math.min(1, 0.25 + Math.sqrt(people / 9000))
    add(x, y, power)
    if (people > 1500) for (const [dx, dy] of [[0, 1], [1, 0], [0, -1], [-1, 0]]) add(x + dx, y + dy, power * 0.55)
  }
  return lights
}

/** Guarda na placa de vídeo o que o globo precisa. */
class Painter {
  constructor(canvas, map) {
    const gl = canvas.getContext('webgl2', { alpha: false, antialias: true, powerPreference: 'low-power' })
    if (!gl) throw new Error('Este celular não conseguiu desenhar o globo.')
    this.gl = gl
    this.batches = {}
    this.textures = {}
    const code = desenho.shaders
    this.body = this.program(code.BODY_VERTEX, code.BODY)
    this.line = this.program(code.CAMERA + code.LINE_VERTEX, code.INK)
    this.wind = this.program(code.CAMERA + code.WIND_VERTEX, code.WIND)
    this.point = this.program(code.CAMERA + code.POINT_VERTEX, code.POINT)
    this.empty = gl.createVertexArray()
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1)
    this.texture('land', () => gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, gl.RED, gl.UNSIGNED_BYTE, map.land))
    this.texture('lights', () => gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, 1024, 512, 0, gl.RED, gl.UNSIGNED_BYTE, map.lights))
    this.field({ columns: 1, rows: 1, pixels: new Uint8Array(4) })
    this.upload('coast', map.coast, [3])
    this.upload('borders', map.borders, [3])
  }

  program(vertex, fragment) {
    const { gl } = this
    const program = gl.createProgram()
    for (const [kind, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const shader = gl.createShader(kind)
      gl.shaderSource(shader, `#version 300 es\nprecision highp float; precision highp int; precision highp sampler2D;\n${source}`)
      gl.compileShader(shader)
      gl.attachShader(program, shader)
    }
    gl.linkProgram(program)
    if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) {
      console.error(gl.getProgramInfoLog(program), ...gl.getAttachedShaders(program).map((shader) => gl.getShaderInfoLog(shader)))
      throw new Error('Este celular não conseguiu desenhar o globo.')
    }
    const places = {}
    return { program, at: (name) => (places[name] ??= gl.getUniformLocation(program, name)) }
  }

  texture(name, fill) {
    const { gl } = this
    this.textures[name] ??= gl.createTexture()
    gl.bindTexture(gl.TEXTURE_2D, this.textures[name])
    fill()
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
  }

  field({ columns, rows, pixels }) {
    const { gl } = this
    this.texture('field', () => gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, columns, rows, 0, gl.RGBA, gl.UNSIGNED_BYTE, pixels))
  }

  /** `parts` diz quantos números vão para cada entrada do desenho. */
  upload(name, numbers, parts, born = 0) {
    const { gl } = this
    const stride = parts.reduce((sum, width) => sum + width)
    let batch = this.batches[name]
    if (!batch) {
      batch = this.batches[name] = { array: gl.createVertexArray(), buffer: gl.createBuffer() }
      gl.bindVertexArray(batch.array)
      gl.bindBuffer(gl.ARRAY_BUFFER, batch.buffer)
      let offset = 0
      parts.forEach((width, index) => {
        gl.enableVertexAttribArray(index)
        gl.vertexAttribPointer(index, width, gl.FLOAT, false, stride * 4, offset * 4)
        offset += width
      })
      gl.bindVertexArray(null)
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, batch.buffer)
    gl.bufferData(gl.ARRAY_BUFFER, numbers, gl.DYNAMIC_DRAW)
    Object.assign(batch, { count: numbers.length / stride, born })
  }

  draw(name, mode) {
    const batch = this.batches[name]
    if (!batch?.count) return
    this.gl.bindVertexArray(batch.array)
    this.gl.drawArrays(mode, 0, batch.count)
  }

  frame(eye, scene) {
    const { gl } = this
    const [width, height] = [gl.drawingBufferWidth, gl.drawingBufferHeight]
    const size = radius(eye, width, height)
    const view = [0, 1, 2].flatMap((column) => [...axes(eye).map((row) => row[column]), 0]).concat(0, 0, 0, 1)
    const use = ({ program, at }) => {
      gl.useProgram(program)
      gl.uniformMatrix4fv(at('view'), false, view)
      gl.uniform2f(at('size'), width, height)
      gl.uniform1f(at('focal'), size * Math.sqrt(DISTANCE ** 2 - 1))
      gl.uniform1f(at('now'), scene.clock % 3600)
      return at
    }
    gl.viewport(0, 0, width, height)
    gl.disable(gl.BLEND)
    let at = use(this.body)
    gl.uniform1f(at('radius'), size)
    gl.uniform3f(at('sun'), ...scene.sun)
    gl.uniform1f(at('paint'), scene.paint ? 1 : 0)
    // Os pontos ficam mais ou menos à mesma distância na tela em qualquer aproximação.
    let spacing = 1.5
    while (spacing > 0.3 && spacing * Math.PI / 180 * size > 14) spacing /= 2
    gl.uniform1f(at('spacing'), spacing)
    ;['land', 'field', 'lights'].forEach((name, index) => {
      gl.activeTexture(gl.TEXTURE0 + index)
      gl.bindTexture(gl.TEXTURE_2D, this.textures[name])
      gl.uniform1i(at(name), index)
    })
    gl.activeTexture(gl.TEXTURE0)
    gl.bindVertexArray(this.empty)
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)

    gl.enable(gl.BLEND)
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA)
    at = use(this.line)
    gl.uniform1f(at('own'), 0)
    gl.uniform1f(at('far_side'), eye.zoom < 2 ? 0.1 : 0)
    gl.uniform4f(at('shade'), 0.35, 0.9, 1, 0.62)
    this.draw('coast', gl.LINES)
    gl.uniform1f(at('far_side'), 0)
    gl.uniform4f(at('shade'), 0.35, 0.8, 1, eye.zoom < 2 ? 0.24 : 0.42)
    this.draw('borders', gl.LINES)
    if (scene.wind) {
      at = use(this.wind)
      gl.uniform1f(at('strength'), 0.75)
      this.draw('wind', gl.LINES)
    }
    at = use(this.line)
    gl.uniform1f(at('own'), 1)
    gl.uniform1f(at('far_side'), 0.18)
    this.draw('lines', gl.LINES)
    at = use(this.point)
    gl.uniform1f(at('grow'), clamp(0.85 * eye.zoom ** 0.3, 0.75, 1.6))
    for (const name of scene.layers) {
      gl.uniform1f(at('since'), scene.now - (this.batches[name]?.born ?? 0))
      this.draw(name, gl.POINTS)
    }
    gl.bindVertexArray(null)
  }
}

export class Globe {
  /** `on`: picked(camada, id), ground(lon, lat), moved(). */
  constructor(on) {
    this.on = on
    this.eye = { lon: -52, lat: -12, zoom: 1 }
    this.layers = {}
    this.lines = new Float32Array()
    this.selected = null
    this.pin = null
    this.home = null
    this.following = false
    this.spinning = false
    this.weather = null
    this.picture = null
    this.clock = 0
    this.speed = [0, 0]
    this.fingers = new Map()
    this.touched = performance.now()
    this.canvas = document.createElement('canvas')
    this.names = document.createElement('canvas')
    this.names.tabIndex = 0
    this.names.setAttribute('role', 'application')
    this.names.setAttribute('aria-label', 'Globo. As setas giram, mais e menos aproximam, Enter escolhe o centro.')
    this.canvas.addEventListener('webglcontextlost', (event) => { event.preventDefault(); this.painter = null })
    this.canvas.addEventListener('webglcontextrestored', () => this.start(this.map))
    this.sizes = new ResizeObserver(() => this.resize())
    this.wake = () => { if (!document.hidden) this.want() }
    document.addEventListener('visibilitychange', this.wake)
    this.gestures()
  }

  start(map) {
    this.map = map
    this.painter = new Painter(this.canvas, map)
    this.windFor = ''
    if (this.picture) this.painter.field(this.picture)
    this.painter.upload('lines', this.lines, [3, 4])
    for (const key of Object.keys(this.layers)) this.send(key)
    this.sizes.observe(this.names)
    this.resize()
  }

  close() {
    this.closed = true
    cancelAnimationFrame(this.waiting)
    clearTimeout(this.later)
    this.sizes.disconnect()
    document.removeEventListener('visibilitychange', this.wake)
    // Devolve a memória da placa de vídeo na hora.
    this.painter?.gl.getExtension('WEBGL_lose_context')?.loseContext()
    this.painter = null
  }

  resize() {
    const { clientWidth: width, clientHeight: height } = this.names
    if (!width || !height) return
    Object.assign(this, { width, height })
    const sharp = Math.min(SHARP, devicePixelRatio)
    Object.assign(this.canvas, { width: Math.round(width * sharp), height: Math.round(height * sharp) })
    Object.assign(this.names, { width: Math.round(width * devicePixelRatio), height: Math.round(height * devicePixelRatio) })
    // Mudar o tamanho apaga o desenho. Refaz antes de a tela piscar.
    this.draw()
    this.want()
  }

  // Dados

  setLayer(key, items) {
    if (items) this.layers[key] = { items, places: [], born: 0 }
    else delete this.layers[key]
    if (this.selected?.key === key && !this.find(key, this.selected.id)) this.clear()
    if (items) this.send(key)
    this.want()
  }

  find(key, id) {
    return this.layers[key]?.items.find((item) => item.id === id)
  }

  setPicture(picture) {
    this.picture = picture
    if (picture) this.painter?.field(picture)
    this.want()
  }

  setWind(weather) {
    this.weather = weather
    this.windFor = ''
    this.want()
  }

  setLines(numbers) {
    this.lines = new Float32Array(numbers)
    this.painter?.upload('lines', this.lines, [3, 4])
    this.want()
  }

  select(key, id) {
    this.selected = { key, id }
    this.pin = null
    this.want()
  }

  clear() {
    Object.assign(this, { selected: null, pin: null, following: false })
    this.setLines([])
  }

  /** O lugar exato de cada coisa. Até a próxima conta, tudo segue reto. */
  send(key) {
    const layer = this.layers[key]
    const look = desenho.looks[key]
    const now = Date.now() / 1000
    const sharp = Math.min(SHARP, devicePixelRatio)
    layer.places = layer.items.map((item) => moving(item, now))
    layer.born = now
    const numbers = new Float32Array(layer.items.length * 12)
    layer.items.forEach((item, index) => {
      const pixels = (look.pixels[0] + (look.pixels[1] - look.pixels[0]) * item.size) * sharp
      const color = look.colors[item.kind] ?? look.colors[0]
      numbers.set([...layer.places[index][0], ...layer.places[index][1], ...color, 0.95, pixels, look.shape], index * 12)
    })
    this.painter?.upload(key, numbers, [3, 3, 4, 2], now)
  }

  at(key, index) {
    const layer = this.layers[key]
    const [place, motion] = layer.places[index]
    const passed = Date.now() / 1000 - layer.born
    const moved = place.map((value, axis) => value + motion[axis] * passed)
    const scale = Math.hypot(...place) / Math.hypot(...moved)
    return moved.map((value) => value * scale)
  }

  where(key, id) {
    const [x, y, z] = this.at(key, this.layers[key].items.findIndex((item) => item.id === id))
    return [Math.atan2(y, x) * 180 / Math.PI, Math.atan2(z, Math.hypot(x, y)) * 180 / Math.PI]
  }

  // Movimento

  flyTo(lon, lat, zoom = this.eye.zoom) {
    this.touched = performance.now()
    this.speed = [0, 0]
    this.goal = { lon, lat: clamp(lat, -85, 85), zoom: clamp(zoom, 0.75, MAX_ZOOM) }
    if (reduced()) {
      this.eye = this.goal
      this.goal = null
      this.on.moved()
    }
    this.want()
  }

  zoomBy(factor) {
    const { lon, lat, zoom } = this.goal ?? this.eye
    this.flyTo(lon, lat, zoom * factor)
  }

  turn(lon, lat) {
    this.eye.lon = wrap(this.eye.lon + lon)
    this.eye.lat = clamp(this.eye.lat + lat, -85, 85)
  }

  /** Anda um pouco. Devolve se o olho está em movimento. */
  advance(passed) {
    const { eye } = this
    if (this.following && this.selected && !this.fingers.size) {
      const [lon, lat] = this.where(this.selected.key, this.selected.id)
      const zoom = this.goal?.zoom ?? eye.zoom
      // Seguir algo que anda devagar não precisa de um quadro novo a cada instante.
      if (this.goal || Math.hypot(wrap(lon - eye.lon), lat - eye.lat) * eye.zoom > 0.05) this.goal = { lon, lat: clamp(lat, -85, 85), zoom }
    }
    if (this.goal) {
      const part = 1 - Math.exp(-passed * 4.5)
      const lon = wrap(this.goal.lon - eye.lon)
      const lat = this.goal.lat - eye.lat
      this.turn(lon * part, lat * part)
      eye.zoom *= (this.goal.zoom / eye.zoom) ** part
      if ((Math.abs(lon) + Math.abs(lat)) * eye.zoom < 0.05 && Math.abs(this.goal.zoom / eye.zoom - 1) < 0.004) this.goal = null
      return true
    }
    if (this.fingers.size) return true
    if (Math.abs(this.speed[0]) + Math.abs(this.speed[1]) > 0.8 / eye.zoom) {
      this.turn(this.speed[0] * passed, this.speed[1] * passed)
      this.speed = this.speed.map((value) => value * Math.exp(-passed * 3.2))
      return true
    }
    return false
  }

  want() {
    if (this.waiting || this.closed) return
    clearTimeout(this.later)
    this.waiting = requestAnimationFrame((time) => {
      this.waiting = 0
      this.tick(time)
    })
  }

  tick(time) {
    if (document.hidden || !this.painter) return
    const passed = Math.min(0.1, (time - (this.last ?? time)) / 1000)
    this.last = time
    const moves = this.advance(passed)
    const awake = time - this.touched < QUIET && !reduced()
    const spins = this.spinning && awake && !moves && this.eye.zoom < 2 && !this.selected && !this.pin && time - this.touched > 3000
    if (spins) this.turn(2.4 * passed, 0)
    const lively = awake && (spins || this.weather)
    // O brilho e as ondas só andam quando o globo já está sendo desenhado por outro motivo.
    if (moves || lively) this.clock += passed
    this.draw(moves)
    if (moves) return this.want()
    if (this.moved) {
      this.moved = false
      this.on.moved()
    }
    const waits = lively || (this.spinning && awake)
    if (waits || MOVES.some((key) => this.layers[key]?.items.length)) this.later = setTimeout(() => this.want(), lively ? LIVELY : CALM)
  }

  draw(moves = false) {
    if (!this.painter || !this.width) return
    this.moved ||= moves
    const now = Date.now() / 1000
    for (const key of MOVES) if (this.layers[key] && now - this.layers[key].born > (key === 'satellites' ? 5 : 30)) this.send(key)
    if (this.weather) {
      const { lon, lat, zoom } = this.eye
      const step = Math.max(1, 24 / zoom)
      const wanted = zoom < 2.2 ? 'all' : [lon / step, lat / step, Math.log2(zoom) * 2].map(Math.round).join()
      if (!this.windFor || (wanted !== this.windFor && !moves)) {
        this.painter.upload('wind', windLines(this.weather, this.eye), [3, 3])
        this.windFor = wanted
      }
    }
    this.painter.frame(this.eye, {
      now, clock: this.clock, sun: sun(now), paint: this.picture, wind: this.weather, layers: ORDER.filter((key) => this.layers[key]),
    })
    this.write()
  }

  // Nomes e marcas

  write() {
    const pen = this.names.getContext('2d')
    pen.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0)
    pen.clearRect(0, 0, this.width, this.height)
    pen.textBaseline = 'middle'
    const project = projector(this.eye, this.width, this.height)
    const text = (words, x, y, color, font) => {
      pen.font = font
      pen.lineWidth = 3
      pen.strokeStyle = 'rgb(2 8 16 / .8)'
      pen.strokeText(words, x, y)
      pen.fillStyle = color
      pen.fillText(words, x, y)
    }
    const used = []
    for (const label of this.map.labels) {
      if (label.zoom > this.eye.zoom || used.length >= 30 || label.name === this.home?.name) continue
      const spot = project(label.place)
      if (!spot || spot[0] < 0 || spot[1] < 12 || spot[0] > this.width || spot[1] > this.height) continue
      const width = label.name.length * 7 + 8
      const left = label.city ? spot[0] : spot[0] - width / 2
      if (used.some(([x, y, wide]) => Math.abs(y - spot[1]) < 17 && left < x + wide && x < left + width)) continue
      used.push([left, spot[1], width])
      if (label.city) {
        pen.fillStyle = 'rgb(255 215 150)'
        pen.fillRect(spot[0] - 1.5, spot[1] - 1.5, 3, 3)
        text(label.name, spot[0] + 6, spot[1], 'rgb(240 230 210)', '12px system-ui')
      } else text(label.name, left, spot[1], 'rgb(165 222 245)', '600 13px system-ui')
    }
    const line = (points, color, width) => {
      pen.strokeStyle = color
      pen.lineWidth = width
      pen.beginPath()
      for (const [x1, y1, x2, y2] of points) { pen.moveTo(x1, y1); pen.lineTo(x2, y2) }
      pen.stroke()
    }
    const home = this.home && project(unit(this.home.lon, this.home.lat, 1.002))
    if (home) {
      pen.strokeStyle = '#fff'
      pen.lineWidth = 1.8
      pen.beginPath()
      pen.arc(...home, 5, 0, 7)
      pen.stroke()
      text(this.home.name, home[0] + 10, home[1], '#fff', '600 13px system-ui')
    }
    const pin = this.pin && project(unit(...this.pin, 1.002))
    if (pin) line([[0, 1], [1, 0], [0, -1], [-1, 0]].map(([x, y]) => [pin[0] + x * 5, pin[1] + y * 5, pin[0] + x * 13, pin[1] + y * 13]), 'rgb(110 220 255)', 2)
    const index = this.selected ? this.layers[this.selected.key].items.findIndex((item) => item.id === this.selected.id) : -1
    const spot = index >= 0 && project(this.at(this.selected.key, index))
    if (spot) {
      line([[1, 1], [1, -1], [-1, 1], [-1, -1]].flatMap(([x, y]) => {
        const corner = [spot[0] + x * 14, spot[1] + y * 14]
        return [[...corner, corner[0] - x * 6, corner[1]], [...corner, corner[0], corner[1] - y * 6]]
      }), '#fff', 2)
      text(this.layers[this.selected.key].items[index].name, spot[0] + 20, spot[1], '#fff', '600 14px system-ui')
    }
  }

  // Dedos e teclado

  nearest(x, y) {
    const project = projector(this.eye, this.width, this.height)
    let best = null
    for (const key of PICK) {
      const layer = this.layers[key]
      if (!layer) continue
      let found = null
      for (let index = 0; index < layer.items.length; index += 1) {
        const spot = project(this.at(key, index))
        const away = spot ? Math.hypot(spot[0] - x, spot[1] - y) : 99
        if (away < 24 && away < (found?.away ?? 99)) found = { key, id: layer.items[index].id, away }
      }
      // As camadas com menos coisas ganham das cheias.
      if (found && (!best || found.away < best.away - 6)) best = found
    }
    return best
  }

  tap(x, y) {
    const found = this.nearest(x, y)
    if (found) return this.on.picked(found.key, found.id)
    const place = ground(this.eye, x, y, this.width, this.height)
    if (place) this.on.ground(...place)
  }

  gestures() {
    const target = this.names
    let start = null
    let tapped = { time: 0 }
    const spot = (event) => { const box = target.getBoundingClientRect(); return [event.clientX - box.left, event.clientY - box.top] }
    const spread = () => { const [a, b] = [...this.fingers.values()]; return b ? Math.hypot(a[0] - b[0], a[1] - b[1]) : 0 }
    const middle = () => {
      const all = [...this.fingers.values()]
      return [0, 1].map((axis) => all.reduce((sum, finger) => sum + finger[axis], 0) / all.length)
    }
    target.addEventListener('pointerdown', (event) => {
      if (!this.map) return
      target.setPointerCapture(event.pointerId)
      this.fingers.set(event.pointerId, spot(event))
      if (this.fingers.size === 1) start = { spot: spot(event), time: event.timeStamp, drag: false }
      else start.drag = true
      Object.assign(this, { goal: null, speed: [0, 0], touched: performance.now() })
      this.dragged = event.timeStamp
    })
    target.addEventListener('pointermove', (event) => {
      if (!this.fingers.has(event.pointerId)) return
      const [before, wide] = [middle(), spread()]
      this.fingers.set(event.pointerId, spot(event))
      const after = middle()
      if (!start.drag) {
        if (Math.hypot(after[0] - start.spot[0], after[1] - start.spot[1]) < 8) return
        start.drag = true
        this.following = false
      }
      const scale = 0.74 / radius(this.eye, this.width, this.height) * 180 / Math.PI
      const lon = -(after[0] - before[0]) * scale / Math.max(0.3, Math.cos(this.eye.lat * Math.PI / 180))
      const lat = (after[1] - before[1]) * scale
      this.turn(lon, lat)
      if (wide && spread()) this.eye.zoom = clamp(this.eye.zoom * spread() / wide, 0.75, MAX_ZOOM)
      const passed = Math.max(0.008, (event.timeStamp - this.dragged) / 1000)
      this.speed = [this.speed[0] * 0.6 + lon / passed * 0.4, this.speed[1] * 0.6 + lat / passed * 0.4]
      this.dragged = event.timeStamp
      this.want()
    })
    const end = (event) => {
      if (!this.fingers.delete(event.pointerId) || this.fingers.size) return
      this.touched = performance.now()
      if (start.drag) {
        const limit = 140 / this.eye.zoom
        // Um dedo que parou antes de soltar não joga o globo.
        this.speed = event.type === 'pointerup' && event.timeStamp - this.dragged < 90 && !reduced() ? this.speed.map((value) => clamp(value, -limit, limit)) : [0, 0]
        this.moved = true
        return this.want()
      }
      if (event.type !== 'pointerup' || event.timeStamp - start.time > 600) return
      const [x, y] = spot(event)
      if (event.timeStamp - tapped.time < 320 && Math.hypot(x - tapped.x, y - tapped.y) < 30) {
        clearTimeout(tapped.run)
        tapped = { time: 0 }
        const place = ground(this.eye, x, y, this.width, this.height)
        if (place) this.flyTo(...place, this.eye.zoom * 2.2)
      } else tapped = { time: event.timeStamp, x, y, run: setTimeout(() => !this.closed && this.tap(x, y), 260) }
    }
    target.addEventListener('pointerup', end)
    target.addEventListener('pointercancel', end)
    target.addEventListener('wheel', (event) => { event.preventDefault(); this.zoomBy(1.22 ** (-event.deltaY / 120)) }, { passive: false })
    target.addEventListener('keydown', (event) => {
      const step = 12 / this.eye.zoom
      const way = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] }[event.key]
      const { lon, lat } = this.goal ?? this.eye
      if (way) { this.following = false; this.flyTo(wrap(lon + way[0]), lat + way[1], this.goal?.zoom) }
      else if (event.key === '+' || event.key === '=') this.zoomBy(1.4)
      else if (event.key === '-') this.zoomBy(1 / 1.4)
      else if (event.key === 'Enter') this.tap(this.width / 2, this.height / 2)
      else return
      event.preventDefault()
    })
  }
}
