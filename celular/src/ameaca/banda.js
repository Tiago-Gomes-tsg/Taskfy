// Toca as músicas do jogo. A melodia fica separada do resto, porque se cala quando a pessoa erra. No PC é taskfy/ui/threat/band.py.
import * as som from './som.js'

const { max } = Math

/** Um trabalhador por música: enquanto ninguém joga, nada fica na memória. */
function make(song) {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('./oficina.js', import.meta.url), { type: 'module' })
    worker.onmessage = ({ data }) => {
      worker.terminate()
      resolve(data)
    }
    worker.onerror = (error) => {
      worker.terminate()
      reject(error)
    }
    worker.postMessage(song)
  })
}

const made = { name: '', buffers: null }
let playing = null

/** Deixa a música pronta. Só a última fica guardada: cada uma ocupa alguns megabytes. */
export async function prepare(song) {
  const { context } = som.output()
  if (!context || !som.noise.loud || made.name === song.name) return
  try {
    const parts = await make(song)
    made.buffers = parts.map((data) => {
      const buffer = context.createBuffer(1, data.length, som.RATE)
      buffer.copyToChannel(data, 0)
      return buffer
    })
    made.name = song.name
  } catch { /* Sem memória para a música, o jogo continua mudo. */ }
}

/** Toca a partir de um momento, que pode ser antes do começo. */
export function start(song, at) {
  stop()
  const { context, out } = som.output()
  if (made.name !== song.name || !som.noise.loud || context?.state !== 'running') return
  const when = context.currentTime + 0.05
  const voice = context.createGain()
  voice.connect(out)
  const sources = made.buffers.map((buffer, index) => {
    const source = context.createBufferSource()
    source.buffer = buffer
    source.connect(index ? voice : out)
    source.start(when + max(0, -at), max(0, at))
    return source
  })
  playing = { context, voice, sources, zero: when - at }
}

export function stop() {
  for (const source of playing?.sources ?? []) source.stop()
  playing?.voice.disconnect()
  playing = null
}

export function melody(on) {
  playing?.voice.gain.setTargetAtTime(on ? 1 : 0, playing.context.currentTime, 0.012)
}

/** O momento da música que está saindo agora. */
export function heard() {
  if (playing?.context.state !== 'running') return null
  return playing.context.currentTime - playing.zero - (playing.context.outputLatency || playing.context.baseLatency || 0)
}
