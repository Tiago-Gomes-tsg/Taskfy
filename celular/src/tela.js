// Peças pequenas usadas por todas as telas.
import { ponte } from './ponte.js'

const files = import.meta.glob('../../taskfy/resources/svg/*.svg', { query: '?raw', import: 'default', eager: true })
const icons = Object.fromEntries(Object.entries(files).map(([path, svg]) => [path.split('/').pop().slice(0, -4), svg]))

/** Cria um elemento. Textos entram como texto, nunca como HTML. */
export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag)
  for (const [name, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue
    if (name === 'onsubmit') element.addEventListener('submit', guarded(value))
    else if (name.startsWith('on')) element.addEventListener(name.slice(2), value)
    else if (['value', 'checked', 'textContent', 'style'].includes(name)) element[name] = value
    else element.setAttribute(name, value === true ? '' : value)
  }
  element.append(...children.flat(3).filter((child) => child !== null && child !== undefined && child !== false))
  return element
}

const drawn = new Map()
export function icon(name, size = 24) {
  const key = `${name} ${size}`
  if (!drawn.has(key)) {
    const holder = h('span', { class: 'icone', 'aria-hidden': 'true', style: `--lado:${size}px` })
    holder.innerHTML = icons[name] ?? ''
    drawn.set(key, holder)
  }
  // Copiar é bem mais rápido que ler o desenho de novo em cada linha.
  return drawn.get(key).cloneNode(true)
}

export const button = (text, onclick, { icon: name, kind = 'secondary', ...props } = {}) =>
  h('button', { type: 'button', class: `btn btn-${kind}`, onclick: guarded(onclick), ...props }, name && icon(name, 20), text)

export const iconButton = (label, name, onclick, props = {}) =>
  h('button', { type: 'button', class: 'btn btn-icone', 'aria-label': label, onclick: guarded(onclick), ...props }, icon(name))

const working = new WeakSet()

/** Mostra que o botão está trabalhando, impede dois toques e conta o que deu errado. */
function guarded(action) {
  return async (event) => {
    const form = event.type === 'submit' ? event.currentTarget : null
    if (form) event.preventDefault()
    const target = form?.querySelector('button:not([type=button])') ?? event.currentTarget
    if (working.has(target)) return
    const result = action(event)
    if (!(result instanceof Promise)) return
    working.add(target)
    // O que termina logo não pisca.
    const slow = setTimeout(() => target.setAttribute('aria-busy', 'true'), 90)
    try {
      await result
    } catch (error) {
      shake(target)
      warn(error.message)
    } finally {
      clearTimeout(slow)
      working.delete(target)
      target.removeAttribute('aria-busy')
    }
  }
}

const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches
/** Só movimento e transparência, que o celular desenha sem refazer a tela. */
export const move = (element, frames, duration) => calm() || element.animate?.(frames, { duration, easing: 'ease-out' })
const shake = (element) => move(element, [0, -6, 5, -3, 0].map((x) => ({ transform: `translateX(${x}px)` })), 260)

/** Todo toque que vale alguma coisa responde na hora, mesmo que o resultado demore. */
export function answerTouches() {
  document.addEventListener('click', ({ target }) => {
    const touched = target.closest?.('button, a, summary')
    if (touched && !touched.disabled) move(touched, [{ transform: 'scale(.96)', opacity: 0.7 }, { transform: 'none', opacity: 1 }], 180)
  }, true)
}

export const loading = (text = 'Carregando…') => h('div', { class: 'vazio', role: 'status' }, h('span', { class: 'girando' }), h('p', { class: 'mt-3' }, text))

const FIRST = 40
let kept = 0
/** Quantas linhas a tela mostrava, para um redesenho não perder o lugar. */
export const keepRows = (place) => { kept = place ? Math.max(0, ...[...place.querySelectorAll('[data-longa]')].map((list) => list.childElementCount)) : 0 }

/** Uma lista que cresce conforme a pessoa desce. Montar centenas de linhas de uma vez trava a tela. */
export function longList(items, draw, kind = 'lista') {
  const list = h('div', { class: kind })
  let shown = 0
  const add = (amount) => {
    list.append(...items.slice(shown, shown + amount).map(draw))
    shown += amount
  }
  add(Math.max(FIRST, kept))
  if (items.length <= shown) return list
  list.dataset.longa = ''
  const end = h('div', { class: 'fim' })
  const growing = new IntersectionObserver(([{ isIntersecting }]) => {
    if (!isIntersecting) return
    add(FIRST)
    if (shown >= items.length) growing.disconnect()
    else {
      // Observar de novo faz crescer mais uma vez se o fim continua à vista.
      growing.unobserve(end)
      growing.observe(end)
    }
  }, { root: document.getElementById('app'), rootMargin: '900px' })
  growing.observe(end)
  return h('div', {}, list, end)
}

export const card = (...children) => h('section', { class: 'cartao' }, ...children)

export const empty = (name, title, text, action) =>
  h('div', { class: 'vazio' }, icon(name, 40), h('h2', {}, title), h('p', {}, text), action)

/** Uma chave de ligar e desligar, para o fim de uma linha. */
export function toggle(label, checked, change, disabled) {
  const box = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked, disabled, 'aria-label': label })
  box.addEventListener('change', () => {
    box.disabled = true
    change(box.checked)
  })
  return h('span', { class: 'form-switch' }, box)
}

export const field = (label, control, hint) => {
  const id = `campo-${Math.random().toString(36).slice(2)}`
  control.id = id
  const about = hint && h('div', { class: 'form-text', id: `${id}-ajuda` }, hint)
  if (hint) control.setAttribute('aria-describedby', `${id}-ajuda`)
  return h('div', { class: 'mb-3' }, h('label', { class: 'form-label', for: id }, label), control, about)
}

export const input = (props = {}) => h('input', { class: 'form-control', ...props })
export const textarea = (props = {}) => h('textarea', { class: 'form-control', rows: 3, ...props })

export function select(options, value) {
  const control = h('select', { class: 'form-select' }, options.map(([key, text]) => h('option', { value: key }, text)))
  control.value = value ?? ''
  return control
}

/** Uma linha que se toca, com título, detalhe e o que vier no fim. */
export const row = ({ name, picture, title, detail, end, onclick, color }) =>
  h(onclick ? 'button' : 'div', { class: 'linha', type: onclick && 'button', onclick: onclick && guarded(onclick) },
    picture, name && h('span', { class: 'linha-icone', style: color ? `color:${safeColor(color)}` : '' }, icon(name)),
    h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, title), detail && h('span', { class: 'linha-detalhe' }, detail)),
    end)

/** A capa de um título de um site. Ela só é pedida quando chega perto da tela. */
export function cover(url, login, name = 'book', home) {
  const place = h('span', { class: 'capa', 'aria-hidden': 'true' }, icon(name))
  if (url) near.set(place, { url, login, home }), watcher.observe(place)
  return place
}
const near = new WeakMap()
const pictureUrl = async (from) => {
  const extensoes = await import('./extensoes.js')
  return extensoes.isOurs(from.url) ? extensoes.pictureUrl(from.url) : ponte.webUrl(from)
}
const watcher = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver((entries) => {
  for (const { isIntersecting, target } of entries) {
    if (!isIntersecting) continue
    watcher.unobserve(target)
    pictureUrl(near.get(target)).then((src) => {
      const image = h('img', { alt: '', src })
      image.addEventListener('load', () => target.replaceChildren(image))
    }).catch(() => {})
  }
}, { rootMargin: '300px' })

export const safeColor = (color) => (/^#[0-9a-f]{3,8}$/i.test(color ?? '') ? color : 'var(--muted)')

export function chips(label, options, selected, onpick) {
  return h('div', { class: 'opcoes', role: 'group', 'aria-label': label },
    options.map(([key, text]) =>
      h('button', { type: 'button', class: 'opcao', 'aria-pressed': String(key === selected), onclick: guarded(() => onpick(key)) }, text)))
}

let hiding
export const warn = (text) => toast(text, null, null, 'erro')

export function toast(text, action, run, kind = 'certo') {
  const place = document.getElementById('toast')
  const close = () => place.hidePopover()
  clearTimeout(hiding)
  place.replaceChildren(h('div', { class: `aviso ${kind}` }, icon(kind === 'erro' ? 'close' : 'check', 20), h('span', {}, text),
    action && h('button', { type: 'button', class: 'btn btn-link', onclick: () => { close(); run() } }, action)))
  // Abrir de novo deixa o aviso por cima de um painel que esteja aberto.
  place.hidePopover()
  place.showPopover()
  hiding = setTimeout(close, action ? 7000 : 4500)
}

/** Painel que sobe do fim da tela. O botão voltar e a tecla Esc fecham. */
export function sheet(title, ...content) {
  const dialog = h('dialog', { class: 'painel', 'aria-label': title })
  const close = () => dialog.open && dialog.close()
  dialog.append(
    h('header', { class: 'painel-topo' }, h('h2', {}, title), iconButton('Fechar', 'close', close)),
    h('div', { class: 'painel-corpo' }, ...content))
  dialog.addEventListener('click', (event) => event.target === dialog && close())
  dialog.addEventListener('close', () => dialog.remove())
  document.getElementById('sheet').append(dialog)
  dialog.showModal()
  return { dialog, close }
}

export function confirm(title, text, action, ...more) {
  return new Promise((resolve) => {
    const { dialog, close } = sheet(title, h('p', { class: 'text-break' }, text), ...more,
      h('div', { class: 'acoes' }, button('Cancelar', () => close()),
        button(action, () => { resolve(true); close() }, { kind: 'danger' })))
    dialog.addEventListener('close', () => resolve(false))
  })
}

export function formatSize(bytes) {
  const units = ['B', 'KB', 'MB', 'GB']
  let step = 0
  while (bytes >= 1000 && step < 3) { bytes /= 1000; step += 1 }
  return `${bytes.toLocaleString('pt-BR', { maximumFractionDigits: step > 1 ? 1 : 0 })} ${units[step]}`
}

export const count = (number, one, many) => `${number} ${number === 1 ? one : many}`
