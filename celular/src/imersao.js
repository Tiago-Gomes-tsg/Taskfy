// A tela cheia da leitura: as barras do Android e os botões do leitor somem. Um toque mostra, e sem uso elas somem de novo.
import { arrive } from './companhia.js'
import * as dados from './dados.js'
import { ponte } from './ponte.js'
import { toast } from './tela.js'

const IDLE = 3500
const body = document.body
let on = false
let hidden = false
let timer = 0
const reading = () => location.hash.startsWith('#/leitor/')

function set(next) {
  clearTimeout(timer)
  if (!next) timer = setTimeout(() => set(true), IDLE)
  if (hidden === next) return
  hidden = next
  body.classList.toggle('imersa', hidden)
  ponte.fullscreen(hidden)
  arrive() // O olho sai de cima dos botões que voltaram.
}

export const show = () => on && set(false)
export const toggle = () => on && set(!hidden)
/** Mexer na tela com as barras à vista começa a contagem de novo. */
const touched = () => on && !hidden && set(false)

function click(event) {
  if (event.target.closest('button, a, input, select, .topo, .passar') || String(getSelection())) return
  // Em uma página pronta, quem cuida do dedo é a lupa, que espera para ver se vem um segundo toque.
  if (event.pointerType === 'touch' && event.target.closest('.pagina')) return
  toggle()
}

/** Chamada com o livro já aberto. De um capítulo para o seguinte, tudo continua como está. */
export function start() {
  if (on || !reading()) return
  on = true
  body.classList.add('lendo')
  const app = document.getElementById('app')
  app.addEventListener('click', click)
  app.addEventListener('scroll', touched, { passive: true })
  for (const name of ['pointerdown', 'keydown', 'focusin']) document.addEventListener(name, touched)
  set(true)
  if (dados.get('immersed')) return
  dados.set('immersed', true)
  toast('Toque na página para mostrar ou esconder os botões.')
}

export function stop() {
  if (!on) return
  on = false
  const app = document.getElementById('app')
  app.removeEventListener('click', click)
  app.removeEventListener('scroll', touched)
  for (const name of ['pointerdown', 'keydown', 'focusin']) document.removeEventListener(name, touched)
  clearTimeout(timer)
  hidden = false
  body.classList.remove('lendo', 'imersa')
  ponte.fullscreen(false)
}

window.addEventListener('hashchange', () => reading() || stop())
