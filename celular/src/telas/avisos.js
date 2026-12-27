import * as avisos from '../avisos.js'
import { ponte } from '../ponte.js'
import { button, card, field, h, input, row, toast, toggle, warn } from '../tela.js'
import { formatMoment } from '../tempo.js'

export const [title, tab, parent] = ['Avisos de prazo', 'mais', 'mais']

const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))

async function solve(one) {
  if (one.page !== 'notices') return ponte.settings(one.page)
  // O Android só pergunta algumas vezes. Depois disso, o caminho é a tela dele.
  await avisos.tell(true)
  const state = await ponte.remindersState()
  if (state.shows && state.channel) again()
  else await ponte.settings('notices')
}

export async function render(place) {
  const state = await ponte.remindersState()
  const { on, lead } = avisos.choices()
  const problems = avisos.problems(state)
  const blocked = problems.some((one) => one.blocks)
  const change = async (changes) => {
    try {
      await avisos.choose(changes)
    } catch (error) {
      warn(error.message)
    }
    again()
  }
  const minutes = input({ type: 'number', min: avisos.LEAST, max: avisos.MOST, step: 5, inputmode: 'numeric', value: lead, onchange: () => change({ lead: Number(minutes.value) }) })
  const attempt = button('Testar aviso', async () => {
    attempt.disabled = true
    try {
      await ponte.remindersTest()
      toast('O aviso chega em 10 segundos. Pode sair do Taskfy ou apagar a tela.')
    } catch (error) {
      warn(error.message)
    }
    setTimeout(() => { attempt.disabled = false }, 10_000)
  }, { kind: 'primary', class: 'btn btn-primary w-100', disabled: blocked })
  place.append(...[
    h('div', { class: 'lista' }, row({ name: 'notification', title: 'Avisar sobre prazos', detail: on ? 'Tarefas, estudos do cronograma, foguinhos e fim do foco' : 'Desligado', end: toggle('Avisar sobre prazos', on, (value) => change({ on: value })) })),
    on && h('h2', { class: 'secao' }, blocked ? 'O Android está bloqueando os avisos' : problems.length ? 'Funciona, mas pode melhorar' : 'Neste celular'),
    on && h('div', { class: 'lista' }, problems.length
      ? problems.map((one) => row({ name: one.blocks ? 'close' : 'shield', title: one.title, detail: one.detail, onclick: () => solve(one).catch((error) => warn(error.message)) }))
      : row({ name: 'check', title: 'Nada está bloqueando os avisos', detail: state.next ? `Próximo: ${formatMoment(new Date(state.next).toISOString())}` : 'Nenhuma tarefa com prazo pela frente' })),
    on && card(field('Avisar quantos minutos antes', minutes, 'De 5 a 1440, que é um dia inteiro. Quando o prazo passa, vem mais um aviso.'), attempt,
      blocked && h('p', { class: 'dica mb-0' }, 'O teste volta quando você resolver o que está em cima.')),
    h('p', { class: 'dica' }, 'Uma tarefa só com a data vale até 23:59, e o aviso conta a partir daí. Para ser avisado em outra hora, coloque a hora na tarefa.'),
    h('p', { class: 'dica' }, 'Funciona com o Taskfy fechado, sem internet e com o computador desligado. Se você usar Forçar parada no Taskfy, os avisos só voltam quando você abrir o aplicativo.'),
    h('p', { class: 'dica' }, 'O que você conclui no computador para de avisar aqui quando os dois se falam: com a ligação de pé ou ao abrir o aplicativo.'),
  ].filter(Boolean))
  // Quem foi às configurações do Android volta e já vê o resultado.
  const back = () => document.hidden || again()
  document.addEventListener('visibilitychange', back)
  return () => document.removeEventListener('visibilitychange', back)
}
