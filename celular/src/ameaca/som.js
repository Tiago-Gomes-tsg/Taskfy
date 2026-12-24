// Os sons do modo ameaça, feitos aqui com as receitas do PC (taskfy/ui/threat/sounds.py, copiadas para sons.json).
import * as dados from '../dados.js'
import * as voz from '../voz/voz.js'
import { RATE, render } from './sintese.js'
import RECIPES from './sons.json' with { type: 'json' }

export { RATE }
export const USUAL_VOLUME = 45
export const volume = () => Math.max(0, Math.min(100, Number(dados.get('threatVolume') ?? USUAL_VOLUME)))

/** Um som, de -1 a 1. */
export const make = (name) => render(RECIPES[name])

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

/** Por onde sai o som, para a música. */
export const output = () => ({ context, out })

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

/** A voz dela quando é uma ameaça. */
export function say(text) {
  if (noise.loud && !noise.quiet) voz.say(text, { threat: true, volume: noise.loud }).catch(() => {})
}

const hush = () => noise.loud && voz.hush()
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
