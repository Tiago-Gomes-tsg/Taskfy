// Decide quando o olho se vira contra a pessoa, e fica longe do que não pode ser interrompido. No PC é taskfy/ui/threat/mode.py.
import * as companhia from '../companhia.js'
import * as dados from '../dados.js'
import * as estado from '../olho/estado.js'
import * as persona from '../persona.js'
import { h, iconButton, toast } from '../tela.js'
import * as som from './som.js'
import { show } from './tela.js'

// Minutos de uso entre duas aparições, em média, e o mínimo deles. No celular a pessoa fica menos tempo que no PC.
export const PACES = { rare: ['Raramente', 120, 30], normal: ['Às vezes', 45, 12], often: ['Toda hora', 12, 4] }
const LOOK = 2000
const AWAY = 90_000
// Telas em que um susto atrapalha.
export const BUSY = {
  foco: 'o Foco está aberto', revisar: 'você está revisando', cadernos: 'os Cadernos estão abertos', notas: 'as Notas estão abertas', leitor: 'você está lendo',
  conversa: 'a conversa com ela está aberta', agente: 'a conversa com ela está aberta', assistir: 'o vídeo está aberto',
  seguranca: 'a Segurança está aberta', camera: 'a Câmera está aberta', academia: 'a Academia está aberta', financas: 'Finanças está aberta', github: 'o GitHub está aberto',
  controle: 'você controla o computador', aparelhos: 'Aparelhos está aberto',
}

// Os jogos, com o nome e onde fica o recorde. Sem escolha, um deles é sorteado a cada vez.
export const GAMES = { ship: ['Nave', 'threatBest'], music: ['Música', 'threatBestMusic'] }

export const on = () => dados.get('threat') !== false
export const game = () => (GAMES[dados.get('threatGame')] ? dados.get('threatGame') : '')
export const pace = () => (PACES[dados.get('threatPace')] ? dados.get('threatPace') : 'normal')
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches
const page = () => location.hash.slice(2).split('/')[0]
const app = () => document.getElementById('app')

let showing = null
let starting = false
let due = false
let minutes = 0
let before = 0
let touched = 0
let chip
let closedFor = ''
let crowded = '' // A tela em que não há lugar para o aviso: ali ele vira uma faixa, sem cobrir nada.

/** O que a pessoa está fazendo que um susto estragaria. Vazio quando nada. */
export function reason(name = page()) {
  const focus = dados.get('focus')
  if (focus && !focus.paused_at) return 'a sessão de foco está contando'
  if (BUSY[name]) return BUSY[name]
  if (estado.now.state === 'speaking') return 'ela está falando'
  if (estado.now.state !== 'idle') return 'ela está trabalhando para você'
  return ''
}

/** Cada minuto de uso tem a mesma chance pequena, para ninguém adivinhar quando vem. */
export function chance(used, passed, [, average, fewest], luck = Math.random()) {
  return used >= fewest && luck < passed / (average - fewest)
}

function badMoment() {
  const writing = document.activeElement
  return Boolean(document.querySelector('dialog[open]') || (writing?.matches?.('input, textarea, [contenteditable]') && (writing.value ?? writing.textContent)))
}

function tell(why) {
  if (why !== closedFor) closedFor = ''
  const wanted = why && why !== closedFor
  chip.hidden = !wanted
  if (!wanted) return
  const text = `Modo ameaça desativado enquanto ${why}.`
  if (chip.firstChild.textContent !== text) chip.firstChild.textContent = text
  if (crowded !== location.hash) crowded = ''
  chip.classList.toggle('faixa', Boolean(crowded))
  if (crowded) return
  const box = app().getBoundingClientRect()
  const area = new DOMRect(box.left + 8, box.top + 8, box.width - 16, box.height - 16)
  const covered = companhia.covers(app(), area)
  // O olho já tem o lugar dele.
  const eye = document.getElementById('olho')?.getBoundingClientRect()
  if (eye?.width) {
    covered.grid.forEach((_, at) => {
      const [x, y] = [area.left + (at % covered.columns) * 12, area.top + Math.floor(at / covered.columns) * 12]
      if (x + 12 > eye.left && x < eye.right && y + 12 > eye.top && y < eye.bottom) covered.grid[at] = companhia.CONTROL
    })
  }
  const found = companhia.best(covered, { width: chip.offsetWidth, height: chip.offsetHeight }, [0, area.height - chip.offsetHeight])
  if (found.cost >= companhia.TEXT * 2) {
    crowded = location.hash
    chip.classList.add('faixa')
    chip.style.transform = ''
    return
  }
  chip.style.transform = `translate(${area.left + found.x}px, ${area.top + found.y}px)`
}

function look() {
  const now = performance.now()
  const passed = Math.min(10, (now - before) / 1000) / 60
  before = now
  if (document.hidden) return
  if (showing) {
    if ([...document.querySelectorAll('dialog[open]')].some((dialog) => dialog !== showing.dialog)) showing.close()
    return
  }
  if (!on() || calm()) {
    due = false
    return tell('')
  }
  const why = reason()
  tell(document.querySelector('dialog[open]') ? '' : why)
  if (why || now - touched > AWAY) return
  minutes += passed
  if (chance(minutes, passed, PACES[pace()])) due = true
  if (due && !badMoment()) call()
}

/** Chama o modo. `asked` quando foi a pessoa que pediu. */
export async function call(asked = false) {
  if (showing || starting) return
  starting = true
  try {
    await som.prepare()
  } finally {
    starting = false
  }
  // Os sons levaram um instante, e a pessoa pode ter começado outra coisa.
  if (document.hidden || document.querySelector('dialog[open]') || (!asked && (reason() || badMoment()))) {
    due = !asked
    return som.rest()
  }
  due = false
  minutes = 0
  chip.hidden = true
  const eye = document.getElementById('olho')?.getBoundingClientRect()
  const start = eye?.width ? [eye.x + eye.width / 2, eye.y + eye.height / 2, eye.width] : [innerWidth - 60, innerHeight - 110, 100]
  const kind = game() || (Math.random() < 0.5 ? 'ship' : 'music')
  const record = GAMES[kind][1]
  const old = Number(dados.get(record) ?? 0)
  document.body.classList.add('ameacada')
  showing = show({
    kind, name: persona.name(), best: old, start,
    closed(best) {
      showing = null
      before = performance.now()
      document.body.classList.remove('ameacada')
      companhia.settings.review()
      if (best > old) dados.set(record, best)
      if (!asked) toast(`${persona.name()} voltou ao normal.`, 'Não aparecer mais', () => dados.set('threat', false))
    },
  })
  return showing
}

export function start() {
  chip = h('div', { id: 'pausada', role: 'status', hidden: true }, h('span', {}), iconButton('Fechar aviso', 'close', () => {
    closedFor = reason()
    chip.hidden = true
  }))
  document.getElementById('player').before(chip)
  minutes = Number(dados.get('threatMinutes') ?? 0)
  before = touched = performance.now()
  for (const kind of ['pointerdown', 'keydown', 'scroll']) document.addEventListener(kind, () => { touched = performance.now() }, { capture: true, passive: true })
  // O Android fecha o aplicativo sem avisar: o tempo de uso fica guardado.
  document.addEventListener('visibilitychange', () => {
    before = performance.now()
    if (document.hidden && !showing) dados.set('threatMinutes', minutes)
  })
  // Um aviso de verdade aparece por cima e o jogo espera. Um painel de verdade, ou um pedido dela, fecha o jogo.
  document.getElementById('toast').addEventListener('toggle', (event) => event.newState === 'open' && showing?.pause('Aviso do Taskfy'))
  new MutationObserver(() => showing && document.querySelector('#sheet dialog') && showing.close()).observe(document.getElementById('sheet'), { childList: true })
  estado.watch(() => estado.now.state === 'waiting' && showing?.close())
  window.addEventListener('hashchange', () => setTimeout(look, 400))
  let looking = setInterval(look, LOOK)
  document.addEventListener('visibilitychange', () => {
    clearInterval(looking)
    looking = document.hidden ? null : setInterval(look, LOOK)
  })
}
