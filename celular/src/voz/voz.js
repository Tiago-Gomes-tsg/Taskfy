// A voz dela, feita aqui e tocada aos pedaços. Não usa a voz do Android nem as configurações de fala do aparelho.
import * as dados from '../dados.js'
import * as estado from '../olho/estado.js'
import { pieces, RATE, speak, tone } from './robo.js'

export const USUAL = { speed: 100, pitch: 50, robot: 60 }
const LIMITS = { speed: [50, 200], pitch: [0, 100], robot: [0, 100] }

/** Como a voz está. É um registro só, igual em todos os aparelhos. */
export function settings() {
  const saved = dados.list('voice')[0] ?? {}
  return Object.fromEntries(Object.entries(LIMITS).map(([key, [low, high]]) => {
    const value = Number(saved[key] ?? USUAL[key])
    return [key, Number.isFinite(value) ? Math.round(Math.max(low, Math.min(high, value))) : USUAL[key]]
  }))
}

export const save = async (changes) => dados.save(await dados.uidOf('voice'), 'voice', { ...settings(), ...changes })

let worker
let asked = 0
const waiting = new Map()

function make(marks, how) {
  if (typeof Worker === 'undefined') return Promise.resolve(speak(marks, how))
  if (!worker) {
    worker = new Worker(new URL('./oficina.js', import.meta.url), { type: 'module' })
    worker.onmessage = ({ data }) => {
      waiting.get(data.id)?.resolve(data.sound)
      waiting.delete(data.id)
    }
    worker.onerror = () => {
      for (const { reject } of waiting.values()) reject(new Error('A voz não pôde ser feita neste celular.'))
      waiting.clear()
      worker.terminate()
      worker = null
    }
  }
  const id = ++asked
  return new Promise((resolve, reject) => {
    waiting.set(id, { resolve, reject })
    worker.postMessage({ id, marks, how })
  })
}

let context
let turn = 0
let stopNow = () => {}

/** Fala o texto. Termina quando ela se cala, e devolve se falou até o fim. Uma fala nova interrompe a anterior. */
export async function say(text, { threat = false, volume = 1 } = {}) {
  hush()
  const mine = ++turn
  const how = tone({ ...settings(), threat })
  const parts = pieces(text)
  if (!parts.length) return false
  context ??= new AudioContext()
  // Sem esperar: um navegador que ainda não foi tocado nunca responde.
  context.resume().catch(() => {})
  const gain = context.createGain()
  const meter = context.createAnalyser()
  meter.fftSize = 512
  gain.gain.value = volume
  gain.connect(meter)
  meter.connect(context.destination)
  const playing = new Set()
  const heard = new Float32Array(meter.fftSize)
  const watching = setInterval(() => {
    meter.getFloatTimeDomainData(heard)
    if (playing.size && volume) estado.level(heard.reduce((most, value) => Math.max(most, Math.abs(value)), 0) / volume / 0.75)
  }, 50)
  let silence = () => {}
  const silenced = new Promise((resolve) => { silence = () => resolve(false) })
  stopNow = () => {
    for (const source of playing) source.stop()
    silence()
  }
  const all = (async () => {
    let at = 0
    let last = Promise.resolve()
    for (const marks of parts) {
      const sound = await make(marks, how)
      if (mine !== turn) return false
      const buffer = context.createBuffer(1, sound.length, RATE)
      buffer.copyToChannel(sound, 0)
      const source = context.createBufferSource()
      source.buffer = buffer
      source.connect(gain)
      playing.add(source)
      last = new Promise((resolve) => { source.onended = () => { playing.delete(source); resolve() } })
      at = Math.max(at, context.currentTime + 0.03)
      source.start(at)
      at += buffer.duration
    }
    await last
    return mine === turn
  })()
  try {
    return await Promise.race([all, silenced])
  } finally {
    clearInterval(watching)
    gain.disconnect()
    meter.disconnect()
    // Calada, ela não segura a saída de som do celular.
    if (mine === turn) context.suspend().catch(() => {})
  }
}

export function hush() {
  turn += 1
  stopNow()
  stopNow = () => {}
}
