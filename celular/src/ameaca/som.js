// Os sons do modo ameaça, feitos aqui com as receitas do PC (taskfy/ui/threat/sounds.py, copiadas para sons.json).
import * as dados from '../dados.js'
import { ponte } from '../ponte.js'
import RECIPES from './sons.json' with { type: 'json' }

export const RATE = 22050
export const USUAL_VOLUME = 45
export const volume = () => Math.max(0, Math.min(100, Number(dados.get('threatVolume') ?? USUAL_VOLUME)))
const { cos, floor, max, min, PI, round, sin, tanh } = Math

/** Tira o que está acima de uma frequência, com suavidade. */
function low(sound, hertz) {
  const wide = Math.tan((PI * min(hertz, RATE * 0.45)) / RATE)
  const all = 1 / (1 + Math.SQRT2 * wide + wide * wide)
  const [a, b, c] = [wide * wide * all, 2 * (wide * wide - 1) * all, (1 - Math.SQRT2 * wide + wide * wide) * all]
  let x1 = 0
  let x2 = 0
  let y1 = 0
  let y2 = 0
  const out = new Float32Array(sound.length)
  for (let at = 0; at < sound.length; at += 1) {
    const x = sound[at]
    const y = a * (x + 2 * x1 + x2) - b * y1 - c * y2
    x2 = x1
    x1 = x
    y2 = y1
    y1 = y
    out[at] = y
  }
  return out
}

/** Um som, de -1 a 1. */
export function make(name) {
  const recipe = RECIPES[name]
  const seam = recipe.loop ? 0.6 : 0
  let total = new Float32Array(round((recipe.long + seam) * RATE))
  for (const layer of recipe.layers) {
    const start = round((layer.at ?? 0) * RATE)
    const count = min(total.length - start, round(((layer.long ?? recipe.long) + seam) * RATE))
    let turns = 0
    let sound = new Float32Array(count)
    const [first, last] = layer.hz ?? [1, 1]
    const { wave, metal } = layer
    const slide = (last / first) ** (1 / count)
    let step = first / RATE
    for (let at = 0; at < count; at += 1) {
      if (wave === 'noise') {
        sound[at] = Math.random() * 2 - 1
        continue
      }
      const part = at / count
      turns += step
      step *= slide
      const bent = metal ? turns + (metal[1] * (1 - part) * sin(2 * PI * turns * metal[0])) / (2 * PI) : turns
      sound[at] = wave === 'sine' ? sin(2 * PI * bent) : 2 * (bent - floor(bent)) - 1
    }
    if (layer.below) sound = low(sound, layer.below)
    if (layer.above) {
      const deep = low(sound, layer.above)
      sound = sound.map((value, at) => value - deep[at])
    }
    for (let at = 0; at < count; at += 1) {
      const time = at / RATE
      let gain = layer.gain
      if (layer.tremble) gain *= 1 - layer.tremble[1] * (0.5 + 0.5 * cos(2 * PI * layer.tremble[0] * time))
      if (layer.grow) gain *= min(1, time / layer.grow) ** 2
      if (layer.fall) gain *= (1 - at / count) ** layer.fall
      if (!seam) gain *= min(1, min(time, (count - 1 - at) / RATE) / 0.004)
      total[start + at] += sound[at] * gain
    }
  }
  if (seam) {
    // O fim se mistura com o começo, para repetir sem estalo.
    const edge = round(seam * RATE)
    const tail = total.length - edge
    for (let at = 0; at < edge; at += 1) total[at] = (total[at] * at) / edge + total[tail + at] * (1 - at / edge)
    total = total.slice(0, tail)
  }
  if (recipe.drive) total = total.map((value) => tanh(value * recipe.drive))
  const peak = total.reduce((most, value) => max(most, Math.abs(value)), 1e-6)
  return total.map((value) => (value / peak) * recipe.loud)
}

let context
let out
const buffers = new Map()
const playing = new Set()
export const noise = { quiet: false, loud: 0 }

/** Faz os sons na primeira vez, um de cada vez, para a tela não travar. */
export async function prepare() {
  noise.loud = volume() / 100
  noise.quiet = false
  if (!noise.loud) return
  try {
    context ??= new AudioContext()
    if (!out) {
      out = context.createGain()
      out.connect(context.destination)
    }
    out.gain.value = noise.loud
    for (const name of Object.keys(RECIPES)) {
      if (buffers.has(name)) continue
      const data = make(name)
      const buffer = context.createBuffer(1, data.length, RATE)
      buffer.copyToChannel(data, 0)
      buffers.set(name, buffer)
      await new Promise((resolve) => { setTimeout(resolve) })
    }
    // Sem esperar: um navegador que ainda não foi tocado nunca responde.
    context.resume()
  } catch { /* Sem saída de som, o jogo continua mudo. */ }
}

export function beQuiet(quiet) {
  noise.quiet = quiet
  if (out) out.gain.value = quiet ? 0 : noise.loud
  if (quiet) hush()
}

export function play(name) {
  if (!noise.loud || !buffers.has(name)) return
  if (RECIPES[name].loop && [...playing].some((one) => one.name === name)) return
  const source = context.createBufferSource()
  source.buffer = buffers.get(name)
  source.loop = Boolean(RECIPES[name].loop)
  source.connect(out)
  const one = { name, source }
  source.onended = () => playing.delete(one)
  playing.add(one)
  source.start()
}

/** A mesma voz dela, grave e devagar. */
export function say(text) {
  if (ponte.voice && noise.loud && !noise.quiet) ponte.say(text, dados.get('voice') ?? '', { pitch: 0.45, rate: 0.75, volume: noise.loud }).catch(() => {})
}

const hush = () => ponte.voice && noise.loud && ponte.hush().catch(() => {})
export function stop() {
  for (const { source } of playing) source.stop()
  playing.clear()
  hush()
}
/** Terminou. O celular pode desligar a saída de som. */
export function rest() {
  stop()
  context?.suspend().catch(() => {})
}
