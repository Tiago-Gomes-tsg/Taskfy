// A parte Relatório da Academia: um dia, uma semana, um mês ou um ano.
import * as relatorio from '../relatorio_academia.js'
import { button, card, chips, h, iconButton, input, row } from '../tela.js'
import { dayKey } from '../tempo.js'

let [kind, day] = ['week', null] // Sem data, segue o dia de hoje.

export function report(draw, open) {
  const today = dayKey(new Date())
  const one = relatorio.report(kind, day ?? today)
  const go = (to) => { day = to >= today ? null : to; draw() }
  const next = relatorio.beside(kind, one.start, 1)
  const picker = input({ type: 'date', value: day ?? today, max: today, 'aria-label': 'Ir para uma data' })
  picker.addEventListener('change', () => picker.value && go(picker.value))
  const earlier = Object.fromEntries(relatorio.numbers(one.before).map(([value], index) => [index, value]))
  return [
    chips('Período', relatorio.KINDS, kind, (key) => { kind = key; draw() }),
    h('div', { class: 'periodo' }, iconButton('Período anterior', 'left', () => go(relatorio.period(kind, relatorio.beside(kind, one.start, -1))[0])),
      h('h2', {}, one.title), iconButton('Período seguinte', 'right', () => go(next), { disabled: next > today })),
    h('div', { class: 'mb-3' }, picker),
    card(one.totals.sets
      ? h('div', { class: 'numeros recordes' }, relatorio.numbers(one.totals).map(([value, text], index) => h('div', {}, h('strong', {}, value), h('span', {}, text), h('span', { class: 'antes' }, `antes ${earlier[index]}`))))
      : h('p', { class: 'mb-0' }, 'Nenhuma série neste período.'),
    h('p', { class: 'dica mt-2 mb-0' }, one.totals.sets ? `“Antes” é ${one.beforeText}.` : one.before.sets > 0 && `Em ${one.beforeText}: ${relatorio.numbers(one.before).slice(0, 2).map((pair) => pair.join(' ')).join(' e ')}.`)),
    one.totals.sets > 0 && one.bars.length > 0 && chart(one),
    one.records.length > 0 && card(h('h2', {}, 'Recordes'), h('div', { class: 'lista' }, one.records.map(([when, title]) => row({ title, detail: when.split('-').reverse().join('/') })))),
    one.muscles.length > 0 && card(h('h2', {}, 'Séries por grupo'), one.muscles.map(([name, sets]) => h('div', { class: 'mb-2' }, h('div', { class: 'd-flex justify-content-between gap-2' }, h('span', {}, name), h('strong', {}, String(sets))),
      h('div', { class: 'barra', 'aria-hidden': 'true' }, h('div', { style: `width:${(sets * 100) / one.muscles[0][1]}%` }))))),
    one.exercises.length > 0 && card(h('h2', {}, 'Exercícios'), h('div', { class: 'lista' }, one.exercises.map((item) => row({ title: item.name, detail: relatorio.workText(item) })))),
    card(h('h2', {}, 'Corpo'), one.body.length
      ? h('div', { class: 'lista' }, one.body.map((item) => row({ title: `${item.size.title}: ${item.value}`, detail: item.gain || 'Primeira vez' })))
      : h('p', { class: 'text-secondary' }, 'Nenhuma medida neste período.'), button('Abrir avaliações', open, { icon: 'profile', class: 'btn btn-secondary w-100 mt-2' })),
  ].filter(Boolean)
}

/** Séries por dia ou por mês. O número de cada barra fica no nome dela, e o maior, embaixo. */
function chart({ kind: of, bars }) {
  const most = Math.max(...bars.map(([, sets]) => sets))
  const best = bars.find(([, sets]) => sets === most)[0]
  const few = bars.length <= 12
  const what = { week: 'dia', month: 'dia', year: 'mês' }[of]
  return card(h('h2', {}, `Séries por ${what}`), h('div', { class: `colunas${few ? '' : ' muitas'}` }, bars.map(([name, sets], index) =>
    h('div', { role: 'img', 'aria-label': `${name}: ${sets} ${sets === 1 ? 'série' : 'séries'}` }, few && sets > 0 && h('strong', {}, String(sets)), h('i', { style: `height:${(sets * 100) / most}px` }),
      h('span', {}, few || index % 5 === 0 ? name : '\u00a0')))),
  !few && h('p', { class: 'dica mt-2 mb-0' }, `O maior foi o dia ${best}, com ${most} ${most === 1 ? 'série' : 'séries'}.`))
}
