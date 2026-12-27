// Falar com o agente: apertar para falar, apertar de novo para enviar, e ouvir a resposta.
import { dizivel } from './dizivel.js'
import * as estado from './olho/estado.js'
import { ponte } from './ponte.js'
import { h, icon, warn } from './tela.js'
import * as voz from './voz/voz.js'

const LOOKS = { '': ['Falar', 'mic'], listening: ['Enviar fala', 'right'], thinking: ['Entendendo', 'mic'], speaking: ['Calar', 'stop'] }

// Quem chamou por voz já quer falar: a próxima conversa que abrir começa ouvindo.
const FRESH = 8000
let called = 0
export const listenNext = () => { called = Date.now() }

/** O botão de falar de uma conversa. `before` é o que já estava escrito, `show` escreve e `done` recebe se havia algo. */
export function falar({ before, show, note, done, agent = () => undefined }) {
  let state = ''
  let open = true
  let turn = 0
  let speech = 0
  const button = h('button', { type: 'button', class: 'btn btn-icone falar', hidden: !ponte.voice, onclick: press })
  const meter = h('div', { class: 'volume-voz', hidden: true, 'aria-hidden': 'true' }, h('span', {}))
  const go = (next) => {
    state = next
    const [label, name] = LOOKS[state]
    button.setAttribute('aria-label', label)
    button.replaceChildren(icon(name))
    button.disabled = state === 'thinking'
    button.classList.toggle('ativo', state === 'listening')
    meter.hidden = state !== 'listening'
    estado.show(state || 'idle', { agent: agent() })
    if (!open) return
    note(state === 'listening' ? 'Pode falar. Toque de novo para enviar.' : state === 'thinking' ? 'Entendendo o que você disse…' : '')
  }
  let started = ''
  const together = (text) => `${started} ${text}`.trim()

  const listener = ponte.onVoice((event) => {
    if (!open || state !== 'listening') return
    if (event.level !== undefined) {
      meter.firstChild.style.transform = `scaleX(${event.level / 100})`
      estado.level(event.level / 100)
    }
    if (event.partial) show(together(event.partial))
    // Quem fala sabe por onde a voz passa.
    if (event.listening && !event.local) note('Pode falar. O português não está baixado neste celular, então o serviço de voz dele pode usar a internet.')
  })

  function press() {
    if (state === 'listening') {
      go('thinking')
      ponte.stopHearing().catch(() => {})
    } else if (state === 'speaking') voz.hush()
    else if (!state) hear()
  }

  async function hear() {
    const mine = ++turn
    started = before()
    go('listening')
    try {
      const text = await ponte.hear()
      if (!open || mine !== turn) return
      go('')
      show(together(text))
      if (text) await done(started)
    } catch (error) {
      if (!open || mine !== turn) return
      if (state) {
        go('')
        show(started)
      }
      estado.show('error', { agent: agent() })
      warn(error.message)
    }
  }

  async function say(text) {
    const words = dizivel(text)
    if (!words || (state && state !== 'speaking')) return
    // Uma fala nova interrompe a anterior.
    const mine = ++speech
    go('speaking')
    await voz.say(words).catch(() => {})
    if (mine === speech && state === 'speaking') go('')
  }

  function close() {
    open = false
    if (state === 'listening' || state === 'thinking') ponte.stopHearing(true).catch(() => {})
    if (state === 'speaking') voz.hush()
    estado.show('idle')
    Promise.resolve(listener).then((item) => item?.remove())
  }

  go('')
  if (Date.now() - called < FRESH) {
    called = 0
    setTimeout(() => { if (open && !state) hear() })
  }
  return { button, meter, say, close }
}
