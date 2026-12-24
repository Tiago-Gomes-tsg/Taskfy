// O que as telas que usam um programa do computador têm em comum.
import * as conexao from './conexao.js'
import { chosen } from './telas/controle.js'
import { button, empty, h, icon, loading } from './tela.js'

/** Fala com o computador escolhido em Controlar. */
export async function ask(method, path, data) {
  try {
    return await conexao.ask(chosen().id, method, `/controle/${path}`, data)
  } catch (error) {
    if (error.status === 404) throw new Error(`Atualize o Taskfy em ${chosen().name} para usar isto pelo celular.`, { cause: error })
    throw error
  }
}

/** Busca, mostra que está buscando e oferece tentar de novo. `draw` recebe a resposta. `who` é outro que responde no lugar do computador. */
export async function ready(place, name, load, draw, who = '') {
  if (!who && !chosen()) {
    return void place.replaceChildren(empty('devices', 'Nenhum computador conectado', 'Conecte o computador para usar os programas dele por aqui.',
      button('Conectar um computador', () => { location.hash = '#/aparelhos' }, { kind: 'primary' })))
  }
  place.replaceChildren(loading(`Falando com ${who || chosen().name}…`))
  try {
    draw(await load())
  } catch (error) {
    place.replaceChildren(empty(name, 'Não abriu', error.message, button('Tentar de novo', () => ready(place, name, load, draw, who))))
  }
}

// As figuras vêm do computador em grupos, só quando chegam perto da tela, e ficam guardadas enquanto o aplicativo está aberto.
const pictures = new Map()
const waiting = new Map()
const about = new WeakMap()
let sending = 0

function fill(place, key) {
  if (pictures.get(key)) place.replaceChildren(h('img', { alt: '', src: `data:image/jpeg;base64,${pictures.get(key)}` }))
}

async function send(kind) {
  const all = waiting.get(kind)
  while (all.size) {
    const group = [...all].slice(0, 12)
    for (const [id] of group) all.delete(id)
    try {
      const answer = await ask('POST', 'figuras', { kind, ids: group.map(([id]) => id) })
      for (const [id, place] of group) {
        const key = `${chosen()?.id}/${kind}/${id}`
        pictures.set(key, answer.pictures[id] ?? '')
        fill(place, key)
      }
    } catch { /* A figura é só um enfeite: o nome continua na tela. */ }
  }
}

const near = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver((entries) => {
  for (const { isIntersecting, target } of entries) {
    if (!isIntersecting) continue
    near.unobserve(target)
    const { kind, id } = about.get(target)
    if (!waiting.has(kind)) waiting.set(kind, new Map())
    waiting.get(kind).set(id, target)
  }
  clearTimeout(sending)
  sending = setTimeout(() => { for (const kind of waiting.keys()) send(kind) }, 60)
}, { rootMargin: '300px' })

export function picture(kind, id, name, props = {}) {
  const place = h('span', { class: 'capa', 'aria-hidden': 'true', ...props }, icon(name))
  const key = `${chosen()?.id}/${kind}/${id}`
  if (pictures.has(key)) fill(place, key)
  else {
    about.set(place, { kind, id: String(id) })
    near?.observe(place)
  }
  return place
}
