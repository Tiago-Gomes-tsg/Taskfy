import { fold } from '../adicionar.js'
import * as dados from '../dados.js'
import { ponte } from '../ponte.js'
import * as protecao from '../protecao.js'
import { button, card, chips, count, field, h, icon, input, row, sheet, toast } from '../tela.js'
import trilha from '../trilha.json'

export const [title, tab, parent, still] = ['Segurança', 'mais', 'mais', true]
let part = 'phone'

export function render(place) {
  const body = h('div', {})
  const draw = () => {
    const parts = { phone, password, study }
    body.replaceChildren(chips('Parte da segurança', [['phone', 'Este celular'], ['password', 'Senhas'], ['study', 'Estudo']], part, (key) => { part = key; draw() }), parts[part]())
  }
  draw()
  place.append(body)
}

export const STATES = { bad: ['Problema', 'atrasada'], warn: ['Atenção', 'atencao'], ok: ['Certo', 'certo'], unknown: ['Sem dados', 'text-secondary'] }
const mark = (state) => h('span', { class: `estado ${STATES[state][1]}` }, STATES[state][0])

// Este celular

function phone() {
  const box = h('div', { 'aria-live': 'polite' })
  const load = async () => {
    if (!ponte.native && !import.meta.env.DEV) return void box.replaceChildren(h('p', {}, 'A proteção do celular só pode ser lida no aplicativo instalado.'))
    try {
      const checks = protecao.evaluate(await ponte.protection())
      const wrong = checks.filter((check) => check.state === 'bad' || check.state === 'warn').length
      box.replaceChildren(h('h2', {}, wrong ? count(wrong, 'ponto para olhar', 'pontos para olhar') : 'Nenhum problema encontrado'),
        h('p', { class: 'text-secondary' }, 'O Taskfy só olha e explica. Quem muda a configuração é você. Toque em um item para saber mais.'),
        h('div', { class: 'lista' }, checks.map((check) => row({ title: check.title, detail: check.value, end: mark(check.state), onclick: () => explain(check) }))),
        button('Analisar de novo', load, { icon: 'restore', class: 'btn btn-secondary w-100' }))
    } catch (error) { box.replaceChildren(h('p', { role: 'alert' }, error.message)) }
  }
  load()
  return h('div', {}, box, h('h2', { class: 'secao' }, 'Só você consegue conferir'),
    h('div', { class: 'lista' }, protecao.TIPS.map(([page, name, about]) => row({
      title: name, detail: about, onclick: page && (() => ponte.settings(page)), end: page && h('span', { class: 'estado certo' }, 'Abrir') }))))
}

function explain(check) {
  const open = !['encryption'].includes(check.key)
  sheet(check.title, h('p', { class: 'fw-semibold' }, `${check.value}.`), h('p', {}, check.why), check.advice && h('p', {}, check.advice),
    open && button('Abrir no Android', () => ponte.settings(check.key), { kind: check.advice ? 'primary' : 'secondary', class: `btn btn-${check.advice ? 'primary' : 'secondary'} w-100` }))
}

// Senhas

function password() {
  const text = input({ type: 'password', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', maxlength: 200 })
  const show = h('input', { type: 'checkbox', class: 'form-check-input', onchange: () => { text.type = show.checked ? 'text' : 'password' } })
  const force = h('div', { role: 'status' })
  const leaks = h('p', { role: 'status' })
  text.addEventListener('input', () => {
    leaks.textContent = ''
    const { state, value } = protecao.strength(text.value)
    force.replaceChildren(...(text.value ? [h('div', { class: 'lista' }, row({ title: 'Força', detail: value, end: mark(state) }))] : []))
  })
  const search = async () => {
    const asked = text.value
    if (!asked) return toast('Digite uma senha.')
    const times = await protecao.timesLeaked(asked)
    if (asked !== text.value) return
    leaks.className = times ? 'atrasada' : ''
    leaks.textContent = times ? `Apareceu ${times.toLocaleString('pt-BR')} vezes em vazamentos. Troque em todo lugar onde usou.` : 'Não apareceu nos vazamentos conhecidos.'
  }
  return h('div', {}, card(field('Senha para testar', text, 'Ela não é guardada nem sai deste celular.'),
    h('label', { class: 'escolha mb-2' }, show, 'Mostrar a senha'), force,
    button('Procurar em vazamentos', search, { icon: 'search', class: 'btn btn-secondary w-100 mb-2' }), leaks,
    h('p', { class: 'dica mb-0' }, 'A busca usa o site Have I Been Pwned. Só os 5 primeiros caracteres de um código calculado a partir da senha são enviados, e com eles não dá para descobrir a senha.')),
  h('p', {}, 'A conta da força supõe uma senha sorteada. Com nome, data ou palavra comum ela cai muito antes. O melhor é usar um gerenciador de senhas, com uma senha diferente em cada lugar.'))
}

// Estudo

function study() {
  const learned = () => new Set(dados.list('step').filter((item) => item.done && item.key.startsWith('lesson:')).map((item) => item.key.slice(7)))
  const progress = h('h2', {})
  const tell = () => { progress.textContent = `${learned().size} de ${trilha.lessons.length} etapas feitas` }
  tell()
  return h('div', {}, progress, h('p', {}, trilha.rules),
    button('Criar cartões em Estudar', addCards, { icon: 'copy', class: 'btn btn-secondary w-100 mb-3' }),
    h('p', { class: 'text-secondary' }, 'Leia aqui e faça a prática no computador, na página Cibersegurança. As etapas marcadas valem em todos os seus aparelhos.'),
    trilha.lessons.map((lesson) => {
      const done = h('input', { type: 'checkbox', class: 'form-check-input', checked: learned().has(lesson.key), 'aria-label': `Feito: ${lesson.title}` })
      done.addEventListener('change', async () => {
        const key = `lesson:${lesson.key}`
        await dados.save(await dados.uidOf('step', '', key), 'step', { key, done: Number(done.checked) })
        tell()
      })
      return card(h('h2', {}, lesson.title), h('p', {}, lesson.about),
        dobra('O que saber', h('ul', {}, lesson.ideas.map((idea) => h('li', {}, idea)))),
        dobra('Teste rápido', lesson.questions.map(ask)),
        dobra('Prática no computador', h('ul', {}, lesson.practice.map((step) => h('li', {}, step)))),
        h('label', { class: 'escolha' }, done, 'Feito'), h('div', { class: 'acoes mt-0' }, lesson.links.map(([name, url]) => link(name, url))))
    }),
    h('h2', { class: 'secao' }, 'Onde treinar'),
    h('div', { class: 'lista' }, trilha.training.map(([name, about, url]) => row({ name: 'right', title: name, detail: about, onclick: () => { window.open(url, '_blank', 'noopener') } }))))
}

const dobra = (name, ...content) => h('details', { class: 'dobra' }, h('summary', {}, icon('right', 20), name), ...content)

/** Uma pergunta da trilha. Depois da resposta ela mostra a certa e o motivo. */
function ask({ text, options, right, why }) {
  const reason = h('p', { role: 'status', class: 'mt-2' })
  const choices = options.map((option, index) => button(option, () => {
    choices.forEach((choice, other) => {
      choice.disabled = true
      if (other === right) choice.classList.add('certa')
      else if (other === index) choice.classList.add('errada')
    })
    reason.replaceChildren(h('strong', {}, index === right ? 'Certo. ' : `Não. A resposta é: ${options[right]}. `), why)
  }))
  return h('div', { class: 'mb-3' }, h('p', { class: 'fw-semibold' }, text), h('div', { class: 'escolhas' }, choices), reason)
}

const link = (name, url) => h('a', { class: 'btn btn-secondary', href: url, target: '_blank', rel: 'noopener' }, name)

/** O mesmo baralho que o PC cria. O que já existe em qualquer aparelho não se repete. */
async function addCards() {
  const uid = await dados.uidOf('deck', '', fold(trilha.deck))
  const deck = dados.list('deck').find((item) => fold(item.name) === fold(trilha.deck))?.uid ?? (await dados.save(uid, 'deck', { name: trilha.deck, description: '' }))
  const known = new Set(dados.list('card').filter((item) => item.deck_id === deck).map((item) => item.front))
  const missing = trilha.cards.filter(([front]) => !known.has(front))
  await dados.saveAll(missing.map(([front, back]) => [null, 'card', { deck_id: deck, interval_days: 0, due_at: null, archived_at: null, front, back }]))
  toast(missing.length ? `${missing.length} cartões no baralho ${trilha.deck}.` : `O baralho ${trilha.deck} já tem todos.`, 'Abrir', () => { location.hash = `#/estudar/${deck}` })
}
