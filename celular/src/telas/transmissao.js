// O microfone do Discord, as cenas e a gravação do OBS, no computador escolhido.
import { ask, ready } from '../pc.js'
import { button, card, chips, h, toast } from '../tela.js'
import { chosen } from './controle.js'

export const [title, tab, parent, still] = ['Discord e OBS', 'mais', 'mais', true]
const two = (value) => String(value).padStart(2, '0')
export const clock = (seconds) => `${seconds >= 3600 ? `${Math.floor(seconds / 3600)}:` : ''}${two(Math.floor(seconds / 60) % 60)}:${two(seconds % 60)}`

export function render(place) {
  const root = h('div', {})
  place.append(root)
  let [open, waiting, turn, drawn] = [true, 0, 0, '']
  const time = h('span', {})
  const show = (state) => {
    time.textContent = clock(state.obs.seconds)
    // Só o tempo mudou: redesenhar tiraria o foco dos botões.
    const now = JSON.stringify({ ...state, obs: { ...state.obs, seconds: 0 } })
    if (now === drawn) return
    drawn = now
    root.replaceChildren(discord(state.discord, act), obs(state.obs, act, time))
  }
  const later = () => {
    clearTimeout(waiting)
    if (open) waiting = setTimeout(update, 3000)
  }
  async function act(data) {
    const mine = ++turn
    const state = await ask('POST', 'transmissao', data)
    if (open && mine === turn) show(state)
  }
  async function update() {
    const mine = turn
    if (!document.hidden) {
      try {
        const state = await ask('GET', 'transmissao')
        if (open && mine === turn) show(state)
      } catch { /* A próxima tentativa conta se voltou. */ }
    }
    later()
  }
  ready(root, 'broadcast', () => ask('GET', 'transmissao'), (state) => {
    if (!open) return
    show(state)
    later()
  })
  return () => {
    open = false
    clearTimeout(waiting)
  }
}

const connect = (name, why) => card(h('h2', {}, name), h('p', {}, why),
  h('p', { class: 'text-secondary mb-0' }, `Em ${chosen().name}, abra o Taskfy em Conexão, Discord e OBS. Os passos estão lá, e a senha fica só no computador.`))

function discord(state, act) {
  if (!state.configured) return connect('Discord', state.problem || 'Para ligar e desligar o microfone por aqui, conecte o Discord no computador.')
  if (!state.open) return card(h('h2', {}, 'Discord'), h('p', { class: 'mb-0' }, state.problem))
  return card(h('h2', {}, 'Discord'),
    h('p', { class: 'fw-semibold', role: 'status' }, state.deaf ? 'Você está sem áudio e sem microfone.' : `Microfone ${state.muted ? 'desligado' : 'ligado'}.`),
    button(state.muted ? 'Ligar microfone' : 'Desligar microfone', () => act({ action: 'mic_mute', value: !state.muted }), { icon: 'mic', kind: 'primary', class: 'btn btn-primary w-100' }))
}

function obs(state, act, time) {
  if (!state.configured) return connect('OBS', 'Para trocar de cena e gravar por aqui, conecte o OBS no computador.')
  if (!state.open) return card(h('h2', {}, 'OBS'), h('p', { class: 'mb-0' }, state.problem))
  const on = state.recording
  return card(h('h2', {}, 'OBS'),
    on ? h('p', { class: 'gravando', role: 'status' }, state.paused ? 'Gravação pausada ' : 'Gravando ', time) : h('p', { class: 'text-secondary', role: 'status' }, 'Sem gravar. Quando começar, um aviso vermelho aparece na tela do computador.'),
    button(on ? 'Parar gravação' : 'Gravar', async () => {
      await act({ action: 'record', value: !on })
      toast(on ? 'A gravação parou. O vídeo está no computador.' : 'O OBS está gravando.')
    }, { icon: on ? 'stop' : 'record', class: `btn btn-${on ? 'secondary' : 'primary'} w-100 mb-3` }),
    chips('Cena', state.scenes.map((name) => [name, name]), state.scene, (name) => act({ action: 'scene', value: name })),
    state.mics.map((item) => button(`${item.muted ? 'Ligar' : 'Desligar'} ${item.name} no OBS`, () => act({ action: 'obs_mute', name: item.name, value: !item.muted }), { icon: 'mic', class: 'btn btn-secondary w-100 mt-2' })))
}
