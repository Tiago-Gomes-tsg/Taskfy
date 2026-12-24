// O cartão do resumo do dia, na tela Hoje, e a voz que conta o resumo.
import * as dados from '../dados.js'
import * as google from '../google.js'
import * as fontes from '../mundo/fontes.js'
import * as estado from '../olho/estado.js'
import * as resumo from '../resumo.js'
import { button, h, icon, iconButton, input, row, sheet, toast, warn } from '../tela.js'
import { dayKey } from '../tempo.js'
import * as voz from '../voz/voz.js'
import { isPlaying } from './musica.js'

const PLACES = { tasks: ['tasks', 'tarefas'], agenda: ['calendar', 'agenda'], mail: ['gmail', 'agenda'], bills: ['wallet', 'financas/contas'], gym: ['dumbbell', 'academia'], weather: ['globe', 'mundo'], study: ['cards', 'estudar'] }
const PATIENCE = 6000 // Quanto a fala espera pela internet.
const RETRY = 60_000
let problem = ''
let failed = 0
let looking = null
let googleProblems = {}
let googleFailed = 0
let asking = null
let speaking = false
let turn = 0
let draw = () => {}

const today = () => dayKey(new Date())
const isAloud = () => dados.get('briefing_aloud', true)

/** Uma busca de cada vez. O erro fica no cartão, e não vira um aviso por cima da tela. */
function look() {
  if (looking || Date.now() - failed < RETRY) return looking
  const mine = resumo.lookWeather().then(() => { problem = '' }, (error) => { problem = error.message; failed = Date.now() })
    .finally(() => { looking = null; draw() })
  looking = mine
  return mine
}

function lookGoogle() {
  if (asking || !google.connected() || Date.now() - googleFailed < RETRY) return asking
  const mine = google.look().then((problems) => {
    googleProblems = problems
    googleFailed = Object.keys(problems).length ? Date.now() : 0
  }, () => { googleFailed = Date.now() }).finally(() => { asking = null; draw() })
  asking = mine
  return mine
}
const seen = () => google.day(googleProblems)

async function tell() {
  const mine = ++turn
  speaking = true
  draw()
  try {
    estado.show('speaking', { source: 'briefing' })
    await voz.say(resumo.speech(await resumo.lines({ google: seen() })))
  } finally {
    if (mine === turn) {
      speaking = false
      estado.show('idle', { source: 'briefing' })
    }
    draw()
  }
}

export function hush() {
  turn += 1
  if (!speaking) return
  speaking = false
  estado.show('idle', { source: 'briefing' })
  voz.hush()
  draw()
}

/** Na primeira vez do dia em que a tela Hoje aparece, o resumo é contado sozinho. */
async function openDay() {
  const quiet = () => !isAloud() || document.hidden || isPlaying() || speaking || dados.get('briefing_told') === today()
    || document.querySelector('.ameaca') // O jogo está aberto: o resumo fica para a próxima vez.
    || !['', '#/', '#/hoje'].includes(location.hash)
  if (quiet()) return
  const mine = ++turn
  await Promise.race([Promise.all([look(), lookGoogle()]), new Promise((resolve) => setTimeout(resolve, PATIENCE))])
  // Quem saiu da tela, ou pediu para ouvir antes, não ouve de novo.
  if (mine !== turn || quiet()) return
  await dados.set('briefing_told', today())
  tell().catch(() => {}) // O botão Ouvir conta o motivo.
}

/** Põe o cartão na tela. Devolve o que fazer quando a tela sai. */
export function resumoCard(place, redraw) {
  if (dados.get('briefing_hidden') === today()) {
    place.append(button('Resumo do dia', async () => { await dados.set('briefing_hidden', ''); redraw() }, { icon: 'list', class: 'btn btn-secondary w-100 mb-3' }))
    return () => {}
  }
  const list = h('div', { class: 'resumo-linhas' })
  const hear = h('button', { type: 'button', class: 'btn btn-secondary', onclick: () => (speaking ? hush() : tell().catch((error) => warn(error.message))) })
  const aloud = h('input', { type: 'checkbox', class: 'form-check-input', checked: isAloud(), onchange: (event) => dados.set('briefing_aloud', event.target.checked) })
  place.append(h('section', { class: 'cartao resumo' },
    h('header', {}, h('h2', {}, 'Resumo do dia'), hear,
      iconButton('Guardar o resumo até amanhã', 'close', async () => { hush(); await dados.set('briefing_hidden', today()); redraw() })),
    list, h('label', { class: 'escolha' }, aloud, 'Falar ao abrir')))
  let open = true
  const mine = async () => {
    hear.replaceChildren(icon(speaking ? 'stop' : 'play', 20), speaking ? 'Calar' : 'Ouvir')
    const all = await resumo.lines({ problem, google: seen() })
    if (!open) return
    list.replaceChildren(...all.map(({ key, text }) => {
      const [name, page] = PLACES[key]
      return h('button', { type: 'button', class: 'linha', onclick: () => { if (key === 'weather' && !resumo.home()) askCity(); else location.hash = `#/${page}` } },
        h('span', { class: 'linha-icone' }, icon(name)), h('span', { class: 'linha-texto' }, text))
    }))
  }
  draw = mine
  const hidden = () => document.hidden && hush()
  document.addEventListener('visibilitychange', hidden)
  look()
  lookGoogle()
  openDay()
  return mine().then(() => () => {
    open = false
    document.removeEventListener('visibilitychange', hidden)
    if (draw === mine) draw = () => {}
    if (!['', '#/', '#/hoje'].includes(location.hash)) hush()
  })
}

function askCity() {
  const name = input({ type: 'search', placeholder: 'Como Recife', 'aria-label': 'Nome da cidade', enterkeyhint: 'search' })
  const results = h('div', { 'aria-live': 'polite' })
  const { close } = sheet('A sua cidade',
    h('p', { class: 'dica' }, 'Serve para o tempo no resumo do dia e no globo. Só a posição aproximada da cidade vai para a Open-Meteo, que faz a previsão.'),
    h('form', { class: 'd-flex gap-2 mb-3', onsubmit: async () => {
      const found = await fontes.places(name.value)
      results.replaceChildren(found.length
        ? h('div', { class: 'lista' }, found.map((item) => row({ name: 'globe', title: item.name, detail: item.area, onclick: async () => {
          await resumo.setHome({ name: item.name, lon: item.lon, lat: item.lat })
          failed = 0
          close()
          toast(`${item.name} é a sua cidade.`)
          draw()
          look()
        } })))
        : h('p', { class: 'vazio' }, 'Nenhuma cidade com esse nome.'))
    } }, name, h('button', { class: 'btn btn-primary' }, 'Procurar')), results)
  name.focus()
}
