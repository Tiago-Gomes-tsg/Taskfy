// A tela de um computador, ao vivo, e o mouse, o teclado e o som dele. O protocolo está em docs/conexao-entre-aparelhos.md.
import * as conexao from './conexao.js'
import { joinEvents } from './toques.js'

const PATH = '/controle/ao-vivo'
const OVER = [401, 403, 404, 409, 410]
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

/** O tamanho do cabeçalho em 4 bytes, o cabeçalho em JSON e os pedaços da imagem. */
export function unpack(buffer) {
  const size = new DataView(buffer).getUint32(0)
  return { header: JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, size))), body: buffer.slice(4 + size) }
}

/**
 * Abre a tela do computador `id`. `onImage(cabeçalho, corpo)` pode ser uma promessa: a próxima imagem só é pedida
 * depois dela, e uma rede lenta recebe menos imagens em vez de imagens atrasadas.
 */
export async function open(id, { onImage, onSound, onProblem, onEnd }) {
  let line
  try {
    line = await conexao.direct(id, `${PATH}/abrir`)
  } catch (error) {
    if (error.status === 404) throw new Error('O Taskfy do computador é antigo e não mostra a tela ao vivo. Atualize-o.')
    throw error
  }
  const { session, control, screens, rate } = line.answer
  let on = true
  let hearing = false
  let sending = false
  let waiting = []
  const live = { control, screens, rate, screen: 0, kind: 'even' }

  function finish(error) {
    if (!on) return
    on = false
    hearing = false
    onEnd(error)
  }

  async function look() {
    let seen = 0
    let missed = 0
    while (on) {
      try {
        const reply = unpack(await line.get(`${PATH}/quadro?session=${session}&screen=${live.screen}&kind=${live.kind}&seen=${seen}`))
        if (!on) return
        missed = 0
        // Um pedaço que não abriu faz a tela inteira vir de novo.
        seen = (await onImage(reply.header, reply.body)) === false ? 0 : reply.header.number
      } catch (error) {
        missed += 1
        if (OVER.includes(error.status) || missed > 3) return finish(error)
        seen = 0
        await pause(500)
      }
    }
  }

  async function flush() {
    if (sending) return
    sending = true
    try {
      while (on && waiting.length) {
        const { screen } = waiting[0]
        const other = waiting.findIndex((item) => item.screen !== screen)
        const group = joinEvents((other < 0 ? waiting : waiting.slice(0, other)).map((item) => item.event)).slice(0, 150)
        waiting = other < 0 ? [] : waiting.slice(other)
        // Um clique que talvez tenha chegado não é repetido.
        await line.post(`${PATH}/mao`, { session, screen, events: group })
      }
    } catch (error) {
      waiting = []
      if (on) onProblem(error)
    } finally {
      sending = false
    }
  }

  async function listen() {
    let seen = 0
    let told = false
    while (on && hearing) {
      try {
        const { header, body } = unpack(await line.get(`${PATH}/som?session=${session}&seen=${seen}`))
        if (header.failed && !told) onProblem(new Error('O computador não tem uma saída de som para ouvir.'))
        told ||= header.failed
        seen = header.last
        if (on && hearing && body.byteLength) onSound(new Int16Array(body))
      } catch { await pause(1000) }
    }
  }

  look()
  return Object.assign(live, {
    touch(...events) {
      if (!on || !control) return
      waiting.push(...events.map((event) => ({ event, screen: live.screen })))
      flush()
    },
    hear(wanted) {
      if (wanted === hearing) return
      hearing = wanted
      if (wanted) listen()
    },
    /** Sem `text`, devolve o texto copiado no computador. */
    clipboard: async (text) => (await line.post(`${PATH}/copiar`, text === undefined ? { session } : { session, text })).text,
    close() {
      if (!on) return
      on = false
      hearing = false
      line.post(`${PATH}/fechar`, { session }).catch(() => {})
    },
  })
}

/** Toca o som que chega em pedaços, sem deixar o atraso crescer. */
export function speaker(rate) {
  const context = new AudioContext()
  let next = 0
  context.resume()
  return {
    play(samples) {
      const count = samples.length >> 1
      if (!count) return
      const now = context.currentTime
      if (next < now) next = now + 0.08
      if (next > now + 0.6) return
      const piece = context.createBuffer(2, count, rate)
      for (const side of [0, 1]) {
        const channel = piece.getChannelData(side)
        for (let index = 0; index < count; index += 1) channel[index] = samples[index * 2 + side] / 32768
      }
      const source = context.createBufferSource()
      source.buffer = piece
      source.connect(context.destination)
      source.start(next)
      next += piece.duration
    },
    close: () => context.close(),
  }
}
