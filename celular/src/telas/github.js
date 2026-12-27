// O GitHub da pessoa: avisos, tarefas e projetos. Só mostra: o que muda é feito no site.
import about from '../../../taskfy/resources/github.json'
import * as github from '../github.js'
import { button, card, confirm, field, h, iconButton, input, row, sheet, toast } from '../tela.js'
import { formatDay } from '../tempo.js'

export const [title, tab, parent, still] = ['GitHub', 'mais', 'mais', true]
const SHOWN = 6
const PARTS = [
  ['alerts', 'Avisos', 'Nenhum aviso novo.'],
  ['tasks', 'Tarefas', 'Nenhuma issue ou pull request em aberto para você.'],
  ['projects', 'Projetos', 'Nenhum projeto. Confira em quais o token pode ler.'],
]
const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))
const link = (text, url) => h('a', { class: 'btn btn-secondary w-100', href: url, target: '_blank', rel: 'noopener noreferrer' }, text)
let found = null // Fica só na memória: nada dos projetos é gravado no celular.

export const actions = () => github.connected() && [iconButton('Atualizar', 'restore', again), iconButton('Conta do GitHub', 'more', account)]

function account() {
  const leave = async () => {
    panel.close()
    if (!(await confirm('Desconectar o GitHub?', 'Os tokens guardados neste celular são apagados. O computador não muda. Para apagar também lá, use Settings, Developer settings, no site do GitHub.', 'Desconectar'))) return
    await github.disconnect()
    found = null
    again()
  }
  const panel = sheet('Conta do GitHub', h('p', {}, `Conectado como ${github.login()}, direto neste celular e só para ler.`),
    button('Desconectar', leave, { kind: 'danger', class: 'btn btn-danger w-100' }))
}

function tokenForm(hint, connect) {
  const token = input({ type: 'password', maxlength: 320, placeholder: hint, autocapitalize: 'off', autocomplete: 'off', spellcheck: false })
  const send = async () => {
    await connect(token.value)
    token.value = ''
    again()
  }
  return h('form', { class: 'mt-3', onsubmit: (event) => event.preventDefault() }, field('Token', token), button('Conectar', send, { kind: 'primary', type: 'submit', class: 'btn btn-primary w-100' }))
}

function steps() {
  return card(h('h2', {}, 'Conectar neste celular'),
    h('p', {}, 'O Taskfy só lê: não cria, não muda e não apaga nada no GitHub. É feito uma vez, no site deles.'),
    about.steps.map(([name, detail]) => h('div', { class: 'mb-3' }, h('strong', {}, name), h('div', { class: 'text-secondary' }, detail))),
    link('Abrir a página do token', about.token_page),
    tokenForm('github_pat_...', async (token) => toast(`GitHub conectado: ${await github.connect(token)}.`)))
}

export function render(place) {
  if (!github.connected()) {
    found = null
    place.append(steps())
    return undefined
  }
  const root = h('div', { 'aria-live': 'polite' }, h('p', { class: 'text-secondary' }, 'Lendo o GitHub...'))
  const opened = new Set()
  let here = true
  place.append(root)

  function draw() {
    // Enquanto só pedem um token, os avisos ficam no fim.
    const parts = github.hasAlerts() ? PARTS : [...PARTS.slice(1), PARTS[0]]
    root.replaceChildren(...parts.map(([part, name, nothing]) => {
      const [items, problem] = [found[part], found.problems[part]]
      const asks = part === 'alerts' && !github.hasAlerts()
      const shown = opened.has(part) ? items : items.slice(0, SHOWN)
      return h('section', { class: 'mb-3' }, h('h2', { class: 'secao' }, items.length ? `${name} (${items.length})` : name),
        problem && h('p', { class: 'text-secondary' }, problem),
        asks && card(h('p', {}, about.alerts_text), link('Abrir a página do token', about.alerts_page), tokenForm('ghp_...', github.connectAlerts)),
        !asks && !problem && !items.length && h('p', { class: 'text-secondary' }, nothing),
        shown.length > 0 && h('div', { class: 'lista' }, shown.map((item) => row({
          title: item.title, detail: joinDay(item), onclick: /^https:\/\//.test(item.url) ? () => { window.open(item.url, '_blank', 'noopener') } : undefined,
        }))),
        items.length > shown.length && button(`Mostrar mais ${items.length - shown.length}`, () => { opened.add(part); draw() }, { icon: 'down', class: 'btn btn-secondary w-100 mt-2' }))
    }))
  }

  if (found) draw()
  github.overview().then((fresh) => {
    if (!here) return
    if (!github.connected()) { // O GitHub recusou o token.
      toast(Object.values(fresh.problems)[0], null, null, 'erro')
      again()
      return
    }
    found = fresh
    if (!root.querySelector('input:focus')) draw()
  }).catch((error) => here && root.replaceChildren(h('p', {}, error.message)))
  return () => { here = false }
}

function joinDay({ detail, when }) {
  const day = new Date(when)
  return Number.isNaN(day.getTime()) ? detail : `${detail}, ${formatDay(day)}`
}
