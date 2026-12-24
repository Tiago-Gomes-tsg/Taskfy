// As contas do globo que não dependem da tela.
import { position, turn, unit, EARTH_KM } from './ceu.js'
import { sample } from './fontes.js'

const RAD = Math.PI / 180
export const DISTANCE = 3.4 // Do olho ao centro, em raios da Terra.
const FOCAL = Math.sqrt(DISTANCE ** 2 - 1)

/** Direções para a direita, para cima e para o olho. */
export function axes({ lon, lat }) {
  const [a, b] = [lon * RAD, lat * RAD]
  return [
    [-Math.sin(a), Math.cos(a), 0],
    [-Math.sin(b) * Math.cos(a), -Math.sin(b) * Math.sin(a), Math.cos(b)],
    [Math.cos(b) * Math.cos(a), Math.cos(b) * Math.sin(a), Math.sin(b)],
  ]
}

export const radius = (eye, width, height) => 0.43 * Math.min(width, height) * eye.zoom

/** Diz onde cada ponto da esfera aparece na tela, ou nulo quando está atrás da Terra. */
export function projector(eye, width, height) {
  const [right, up, front] = axes(eye)
  const focal = radius(eye, width, height) * FOCAL
  return ([x, y, z]) => {
    const [a, b, c] = [right, up, front].map((axis) => axis[0] * x + axis[1] * y + axis[2] * z)
    const depth = DISTANCE - c
    const length = a * a + b * b + depth * depth
    const middle = -DISTANCE * depth
    const inside = middle * middle - length * (DISTANCE ** 2 - 1)
    if (inside > 0 && (-middle - Math.sqrt(inside)) / length < 0.9995) return null
    return [width / 2 + a * focal / depth, height / 2 - b * focal / depth]
  }
}

/** Longitude e latitude embaixo de um ponto da tela. */
export function ground(eye, x, y, width, height) {
  const focal = radius(eye, width, height) * FOCAL
  const ray = [(x - width / 2) / focal, (height / 2 - y) / focal, -1]
  const length = ray[0] ** 2 + ray[1] ** 2 + 1
  const inside = DISTANCE ** 2 - length * (DISTANCE ** 2 - 1)
  if (inside <= 0) return null
  const far = (DISTANCE - Math.sqrt(inside)) / length
  const v = [ray[0] * far, ray[1] * far, DISTANCE - far]
  const [right, up, front] = axes(eye)
  const w = [0, 1, 2].map((axis) => right[axis] * v[0] + up[axis] * v[1] + front[axis] * v[2])
  return [Math.atan2(w[1], w[0]) / RAD, Math.asin(Math.max(-1, Math.min(1, w[2]))) / RAD]
}

const EARTH_M = 6_371_000

/** Onde uma coisa está agora, e quanto anda por segundo. */
export function moving(item, when) {
  if (item.orbit) {
    const at = (moment) => turn(position(item.orbit, moment), moment).map((value) => value / EARTH_KM)
    const [here, later] = [at(when), at(when + 1)]
    const far = Math.hypot(...here)
    // Alguns satélites ficam muito além do olho.
    const shrink = far > 1.8 ? (1.8 + Math.log1p(far - 1.8) * 0.25) / far : 1
    return [here.map((value) => value * shrink), later.map((value, axis) => (value - here[axis]) * shrink)]
  }
  const start = unit(item.lon, item.lat)
  const lift = 1.0025 + (item.height ?? 0) * 0.0006
  if (!item.speed) return [start.map((value) => value * lift), [0, 0, 0]]
  const east = unit(item.lon + 90, 0)
  const north = unit(item.lon, item.lat + 90)
  const way = east.map((value, axis) => value * Math.sin(item.heading * RAD) + north[axis] * Math.cos(item.heading * RAD))
  const rate = item.speed / EARTH_M
  const angle = rate * Math.min(900, Math.max(0, when - item.when))
  return [
    start.map((value, axis) => (value * Math.cos(angle) + way[axis] * Math.sin(angle)) * lift),
    way.map((value, axis) => (value * Math.cos(angle) - start[axis] * Math.sin(angle)) * rate * lift),
  ]
}

/** O caminho mais curto entre dois lugares, um pouco acima do chão. */
export function curve(from, to, steps = 48) {
  const [a, b] = [unit(...from), unit(...to)]
  const angle = Math.acos(Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])))
  return Array.from({ length: steps }, (_, step) => {
    const t = step / (steps - 1)
    const [left, right] = angle < 1e-4 ? [1 - t, t] : [Math.sin((1 - t) * angle) / Math.sin(angle), Math.sin(t * angle) / Math.sin(angle)]
    return a.map((value, axis) => (value * left + b[axis] * right) * 1.004)
  })
}

/** Pares de pontos de uma linha, com a cor. Com `fade`, o começo é quase transparente. */
export function strip(path, [red, green, blue, alpha], fade = false) {
  const rows = path.map((point, index) => [...point, red, green, blue, fade ? alpha * (0.08 + 0.92 * index / (path.length - 1)) : alpha])
  return rows.slice(1).flatMap((row, index) => [...rows[index], ...row])
}

/** Caminhos do vento, em pares de pontos. A placa de vídeo passa uma luz por cada um. */
export function windLines(weather, eye, count = 900, steps = 18) {
  const near = eye.zoom >= 2.2
  const width = Math.min(75, 95 / eye.zoom)
  const reach = 0.016 * (near ? 2.2 / eye.zoom : 1) / RAD
  const lines = new Float32Array(count * (steps - 1) * 12)
  let end = 0
  for (let index = 0; index < count; index += 1) {
    let lat = near ? Math.max(-85, Math.min(85, eye.lat + (Math.random() * 2 - 1) * width)) : Math.asin(Math.random() * 1.96 - 0.98) / RAD
    let lon = near ? eye.lon + (Math.random() * 2 - 1) * width / Math.max(0.2, Math.cos(lat * RAD)) : Math.random() * 360
    const phase = Math.random()
    let before = null
    for (let step = 0; step < steps; step += 1) {
      const [east, north] = [sample(weather.east, lon, lat), sample(weather.north, lon, lat)]
      const speed = Math.hypot(east, north)
      const row = [...unit(lon, lat, 1.004), step / (steps - 1), phase, speed]
      if (before) {
        lines.set(before, end)
        lines.set(row, end + 6)
        end += 12
      }
      before = row
      // Um vento fraco ainda desenha uma linha curta, para o lugar calmo não ficar vazio.
      const gain = reach * (0.25 + speed / 12) / Math.max(speed, 0.5)
      lon += east * gain / Math.max(0.15, Math.cos(lat * RAD))
      lat = Math.max(-89, Math.min(89, lat + north * gain))
    }
  }
  return lines
}

/** A pintura do mapa, começando em 180° oeste. */
export function paint(weather, kind, scale) {
  const [columns, rows] = [180, 91]
  const pixels = new Uint8Array(rows * columns * 4)
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      const from = row * columns + (column + 90) % columns
      const value = kind === 'wind' ? Math.hypot(weather.east[from], weather.north[from]) * 3.6 : weather[kind][from]
      pixels.set(colorOf(scale, value), (row * columns + column) * 4)
    }
  }
  return { columns, rows, pixels }
}

function colorOf({ stops }, value) {
  const after = stops.findIndex(([limit]) => limit >= value)
  if (after <= 0) return stopColor(after < 0 ? stops.at(-1) : stops[0])
  const [low, high] = [stops[after - 1], stops[after]]
  const part = (value - low[0]) / (high[0] - low[0])
  return stopColor(low).map((from, index) => from + (stopColor(high)[index] - from) * part)
}
export const stopColor = ([, color, strength]) => [...color, strength * 255]

/** Quilômetros pelo chão entre dois lugares. */
export function distance([lon1, lat1], [lon2, lat2]) {
  const half = Math.sin((lat2 - lat1) * RAD / 2) ** 2 + Math.cos(lat1 * RAD) * Math.cos(lat2 * RAD) * Math.sin((lon2 - lon1) * RAD / 2) ** 2
  return 2 * 6371 * Math.asin(Math.sqrt(Math.min(1, half)))
}

export function direction([lon1, lat1], [lon2, lat2]) {
  const y = Math.sin((lon2 - lon1) * RAD) * Math.cos(lat2 * RAD)
  const x = Math.cos(lat1 * RAD) * Math.sin(lat2 * RAD) - Math.sin(lat1 * RAD) * Math.cos(lat2 * RAD) * Math.cos((lon2 - lon1) * RAD)
  return (Math.atan2(y, x) / RAD + 360) % 360
}
