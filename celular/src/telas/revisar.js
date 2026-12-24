import * as dados from '../dados.js'
import * as regras from '../regras.js'
import { button, count, empty, h, input } from '../tela.js'

export const [tab, parent, full, still] = ['estudar', 'estudar', true, true]
export const title = (deck) => dados.find(deck)?.name ?? 'Revisão'
const RATINGS = [['again', 'Errei'], ['hard', 'Difícil'], ['good', 'Bom'], ['easy', 'Fácil']]

export function render(place, target, mode) {
  const deck = target === 'todos' ? null : target
  const all = regras.cards()
  const round = new regras.Round(mode === 'rever' ? regras.dueCards(deck) : regras.cards(deck))
  const box = h('div', { class: 'estudo' })
  place.append(box)

  const next = () => {
    // Um cartão excluído em outro aparelho sai da rodada.
    while (round.card && !dados.find(round.card.uid)) { round.queue.shift(); round.total -= 1 }
    const item = round.card && dados.find(round.card.uid)
    if (!item) return finish()
    const progress = round.total ? (round.done * 100) / round.total : 0
    const question = h('div', { class: 'pergunta', tabindex: -1 }, h('div', {}, item.front))
    const foot = h('div', {})
    box.replaceChildren(h('div', { class: 'barra', role: 'img', 'aria-label': `${round.done} de ${round.total}` }, h('div', { style: `width:${progress}%` })), question, foot)
    ;({ rever: flip, escolher: choose, digitar: type })[mode]?.(item, question, foot)
    question.focus({ preventScroll: true })
  }

  const reveal = (question, item) => question.append(h('hr', {}), h('div', { 'aria-live': 'polite' }, item.back))

  const answer = async (item, rating) => {
    await regras.review(item, rating)
    round.answer(rating !== 'again')
    next()
  }

  function flip(item, question, foot) {
    foot.append(button('Mostrar resposta', () => {
      reveal(question, item)
      foot.replaceChildren(h('div', { class: 'notas' }, RATINGS.map(([rating, name]) => {
        const days = regras.nextInterval(item.interval_days ?? 0, rating)
        const chosen = button(name, () => answer(item, rating))
        chosen.append(h('small', {}, days ? count(days, 'dia', 'dias') : 'agora'))
        return chosen
      })))
    }, { kind: 'primary', class: 'btn btn-primary w-100' }))
  }

  // Nos treinos o erro volta para revisão hoje, e o acerto não muda a data da próxima revisão.
  const after = (item, right) => button('Continuar', async () => {
    if (!right) return answer(item, 'again')
    round.answer(true)
    next()
  }, { kind: 'primary', class: 'btn btn-primary w-100 mt-2' })

  function choose(item, question, foot) {
    const options = regras.choicesFor(item, all)
    const pick = (picked) => {
      const right = picked === item.back
      for (const [index, control] of [...list.children].entries()) {
        control.disabled = true
        if (options[index] === item.back) control.classList.add('certa')
        else if (options[index] === picked) control.classList.add('errada')
      }
      foot.append(h('p', { class: 'mt-2 mb-0', role: 'status' }, right ? 'Certo.' : `Errado. A resposta é: ${item.back}`), after(item, right))
    }
    const list = h('div', { class: 'escolhas' }, options.map((option) => button(option, () => pick(option))))
    foot.append(list)
  }

  function type(item, question, foot) {
    const text = input({ 'aria-label': 'Sua resposta', placeholder: 'Sua resposta', autocomplete: 'off', autocapitalize: 'off' })
    const check = (event) => {
      event.preventDefault()
      const right = regras.sameAnswer(text.value, item.back)
      reveal(question, item)
      text.classList.add(right ? 'certa' : 'errada')
      text.readOnly = true
      form.lastChild.replaceWith(h('p', { class: 'mt-2 mb-0', role: 'status' }, right ? 'Certo.' : 'Ainda não.'))
      foot.append(after(item, right))
    }
    const form = h('form', { onsubmit: check }, text, h('button', { class: 'btn btn-primary w-100 mt-2' }, 'Conferir'))
    foot.append(form)
  }

  function finish() {
    const text = round.total ? `Você passou por ${count(round.total, 'cartão', 'cartões')}${round.missed.size ? ` e errou ${round.missed.size} na primeira vez` : ' sem errar'}.` : 'Nenhum cartão espera revisão agora.'
    box.replaceChildren(empty('check', 'Rodada concluída', text, button('Voltar', () => { location.hash = deck ? `#/estudar/${deck}` : '#/estudar' }, { kind: 'primary' })))
  }
  next()
}
