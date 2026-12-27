// A tela de um computador, ao vivo, e o mouse, o teclado e o som dele. O protocolo está em docs/conexao-entre-aparelhos.md.
import * as conexao from './conexao.js'
import { keyFor, sign } from './assinatura.js'
import { joinEvents } from './toques.js'

const PATH = '/controle/ao-vivo'
const OVER = [401, 403, 404, 409]
const RETURN = 120_000
// Nos dados móveis: até 6 imagens por segundo, no menor tamanho, se a pessoa não escolheu outro.
const SAVING_GAP = 160
const LOOK = 5000 // O acesso completo esquece, depois de um tempo, um aparelho que não diz nada.
const ENVELOPE = 900 // O pedido, os cabeçalhos e a proteção em volta de cada resposta.
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

/** O tamanho do cabeçalho em 4 bytes, o cabeçalho em JSON e os pedaços da imagem. */
export function unpack(buffer) {
  const size = new DataView(buffer).getUint32(0)
  return { header: JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, size))), body: buffer.slice(4 + size) }
}

/** Escolhe o tamanho da imagem pelo tempo que a rede leva com ela. As regras são as de taskfy/ui/screen_watch.py. */
export function createPace() {
  const order = ['fast', 'even', 'sharp']
  let [at, good, bad, until, rest] = [1, 0, 0, 0, 30_000]
  return {
    get kind() { return order[at] },
    /** Quantos milissegundos levaram `size` bytes. Um pedaço pequeno não diz nada da rede. */
    saw(time, size, now) {
      if (size < 20_000) return
      bad = time > 150 ? bad + 1 : 0
      good = time < 50 ? good + (size > 60_000 ? 6 : 1) : 0
      if (bad >= 3 && at > 0) {
        at -= 1
        until = now + rest
        rest = Math.min(240_000, rest * 2)
        good = bad = 0
      } else if (good >= 6 && at < order.length - 1 && now >= until) {
        at += 1
        good = bad = 0
      }
    },
  }
}

/** Espera quem está no computador aceitar. Um computador antigo não sabe perguntar, e então vale a primeira recusa. */
async function askThere(id, refused, { onAsk, wanted }) {
  for (let told = false; wanted();) {
    let state
    try { ({ state } = await conexao.ask(id, 'POST', `${PATH}/pedir`, {})) } catch (error) { throw error.status === 404 ? refused : error }
    if (state === 'allowed') return
    if (!told) onAsk()
    told = true
  }
  throw new Error('Pedido cancelado.')
}

/**
 * Abre a tela do computador `id`. `onImage(cabeçalho, corpo)` pode ser uma promessa: a próxima imagem só é pedida
 * depois dela, e uma rede lenta recebe menos imagens em vez de imagens atrasadas. Se a conexão cai, volta sozinha:
 * `onLost` e depois `onBack`. `onAsk`: alguém precisa aceitar no computador, enquanto `wanted()` for verdade.
 */
export async function open(id, { onImage, onSound, onProblem, onEnd, onLost = () => {}, onBack = () => {}, onAsk = () => {}, wanted = () => true, onCopied = () => {} }) {
  let line
  // Sem uma chave, tudo funciona menos o acesso completo.
  const key = await keyFor(id).catch(() => null)
  const enter = async () => { line = await conexao.direct(id, `${PATH}/abrir`, key ? { key: key.point } : {}) }
  try {
    await enter().catch(async (error) => {
      if (error.status !== 403) throw error
      await askThere(id, error, { onAsk, wanted })
      await enter()
    })
  } catch (error) {
    if (error.status === 404) throw new Error('O Taskfy do computador é antigo e não mostra a tela ao vivo. Atualize-o.')
    throw error
  }
  let { session } = line.answer
  let on = true
  let up = true
  let hearing = false
  let sending = false
  let waiting = []
  let full = '' // O que assinar junto com cada toque. Vazio quando não há acesso completo.
  let looked = 0
  const pace = createPace()
  const live = { control: line.answer.control, screens: line.answer.screens, rate: line.answer.rate, can: line.answer.can ?? [], screen: 0, kind: 'auto', saving: false, used: 0 }

  function finish(error) {
    if (!on) return
    on = up = false
    hearing = false
    onEnd(error)
  }

  /** A conexão caiu. Uma recusa, como quando alguém clica em Encerrar, aparece ao abrir de novo. */
  async function comeBack(error) {
    up = false
    waiting = []
    onLost()
    const since = Date.now()
    for (let last = error; on;) {
      if (OVER.includes(last.status) || Date.now() - since > RETURN) return finish(last)
      await pause(Math.min(4000, 500 + (Date.now() - since) / 4))
      if (!on) return
      try {
        await enter()
        if (!on) return line.post(`${PATH}/fechar`, { session: line.answer.session, back: true }).catch(() => {})
        ;({ session } = line.answer)
        Object.assign(live, { control: line.answer.control, screens: line.answer.screens })
        up = true
        return onBack()
      } catch (failure) { last = failure }
    }
  }

  async function look() {
    let seen = 0
    let missed = 0
    let copied = 0
    while (on) {
      const began = performance.now()
      try {
        const kind = live.kind === 'auto' ? (live.saving ? 'fast' : pace.kind) : live.kind
        const data = await line.get(`${PATH}/quadro?session=${session}&screen=${live.screen}&kind=${kind}&seen=${seen}`)
        live.used += data.byteLength + ENVELOPE
        const reply = unpack(data)
        if (!on) return
        const now = performance.now()
        if (reply.header.spent !== undefined) pace.saw(now - began - reply.header.spent, reply.body.byteLength, now)
        missed = 0
        full = reply.header.full ?? ''
        if (full && now - looked > LOOK) {
          looked = now
          live.touch({ do: 'look' })
        }
        if ((reply.header.copied ?? 0) !== copied) {
          copied = reply.header.copied
          onCopied()
        }
        // Um pedaço que não abriu faz a tela inteira vir de novo.
        seen = (await onImage(reply.header, reply.body)) === false ? 0 : reply.header.number
        const left = began + SAVING_GAP - performance.now()
        if (live.saving && left > 0) await pause(left)
      } catch (error) {
        if (!on) return
        missed += 1
        seen = 0
        if (OVER.includes(error.status)) return finish(error)
        if (error.status === 410 || missed > 1) {
          await comeBack(error)
          missed = copied = 0
        } else await pause(300)
      }
    }
  }

  async function flush() {
    if (sending) return
    sending = true
    try {
      while (up && waiting.length) {
        const { screen } = waiting[0]
        const other = waiting.findIndex((item) => item.screen !== screen)
        const group = joinEvents((other < 0 ? waiting : waiting.slice(0, other)).map((item) => item.event)).slice(0, 150)
        waiting = other < 0 ? [] : waiting.slice(other)
        // Um clique que talvez tenha chegado não é repetido.
        const data = { screen, events: group }
        await line.post(`${PATH}/mao`, { session, ...(full && key ? { signed: await sign(key, full, JSON.stringify(data)) } : data) })
      }
    } catch (error) {
      // O que subiu no pedido perdido ficaria apertado lá.
      waiting = up && live.can.includes('hold') ? [{ event: { do: 'free' }, screen: live.screen }] : []
      if (up && error.status && error.status !== 410) onProblem(error)
    } finally {
      sending = false
    }
  }

  async function listen() {
    let seen = 0
    let told = false
    while (on && hearing) {
      try {
        const data = await line.get(`${PATH}/som?session=${session}&seen=${seen}`)
        live.used += data.byteLength + ENVELOPE
        const { header, body } = unpack(data)
        if (header.failed && !told) onProblem(new Error('O computador não tem uma saída de som para ouvir.'))
        told ||= header.failed
        seen = header.last
        if (on && hearing && body.byteLength) onSound(new Int16Array(body))
      } catch {
        seen = 0
        await pause(1000)
      }
    }
  }

  look()
  return Object.assign(live, {
    touch(...events) {
      // Um toque sobre uma imagem parada não pode chegar depois.
      if (!up || !live.control) return
      waiting.push(...events.map((event) => ({ event, screen: live.screen })))
      flush()
    },
    hear(wantedNow) {
      if (wantedNow === hearing) return
      hearing = wantedNow
      if (wantedNow) listen()
    },
    /** O que está copiado no computador: `text`, `image` ou `files`. */
    copied: () => line.post(`${PATH}/copiar`, { session }),
    /** Deixa pronto para colar no computador: `text`, `image` em base64 ou `files`, com os que acabaram de chegar lá. */
    give: (content) => line.post(`${PATH}/copiar`, { session, ...content }),
    /** `back`: a pessoa só saiu do aplicativo e pode voltar sem pedir de novo. */
    close(back = false) {
      if (!on) return
      const open = up
      on = up = false
      hearing = false
      if (open) line.post(`${PATH}/fechar`, { session, back }).catch(() => {})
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
