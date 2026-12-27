// A parte de Finanças com onde está o dinheiro, os bens, quanto tudo soma e as taxas do dia.
import { LONGEST_TITLE } from '../extrato.js'
import * as financas from '../financas.js'
import * as patrimonio from '../patrimonio.js'
import * as taxas from '../taxas.js'
import { button, card, confirm, empty, field, h, iconButton, input, row, select, sheet } from '../tela.js'
import { bar, cents, dayText, form, money, together } from './financas.js'

const { moneyText } = financas
const SHORT = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
const LAST_LINES = 30
export const ALREADY = 'already' // O dinheiro da meta já está no valor de algum lugar.
const monthText = (month) => `${SHORT[Number(month.slice(5)) - 1]}/${month.slice(2, 4)}`
const optional = (control) => (control.value.trim() ? cents(control) : null)

/** Para escolher onde fica o dinheiro de uma meta. */
export const places = () => patrimonio.held().filter((item) => !patrimonio.isGood(item)).map((item) => [item.uid, item.name])

let asking = false
let problem = ''
let failed = 0
const AGAIN = 5 * 60_000 // Sem internet, tenta de novo quando a tela abrir depois disso.

export function view(draw) {
  const found = patrimonio.worth()
  const [mine, goods] = [found.held.filter((item) => !patrimonio.isGood(item)), found.held.filter(patrimonio.isGood)]
  const buttons = h('div', { class: 'acoes mt-0 mb-3' }, button('Adicionar bem', () => editNew(true), { icon: 'plus' }), button('Adicionar dinheiro', () => editNew(false), { kind: 'primary', icon: 'plus' }))
  const line = (item) => row({ title: item.name, detail: together(patrimonio.heldText(item)), end: h('span', { class: 'valor' }, moneyText(item.now)), onclick: () => open(item.uid) })
  if (taxas.stale() && !asking && (!problem || Date.now() - failed > AGAIN)) ask(false)
  if (!mine.length && !goods.length && !found.loose.length) {
    return [empty('wallet', 'Quanto você tem, e onde', 'Anote onde guarda o seu dinheiro, como a conta, o CDB ou as ações, e os seus bens, como o celular. Você escreve os valores: o Taskfy não fala com o banco.', buttons), rates()]
  }
  return [totals(found), buttons, evolution(found.history), shares('Dinheiro por banco', found.banks), shares('Dinheiro por tipo', found.kinds),
    (mine.length > 0 || found.loose.length > 0) && h('h2', { class: 'secao' }, 'Onde está meu dinheiro'),
    h('div', { class: 'lista mb-3' }, mine.map(line), found.loose.map((goal) => row({
      title: `Meta ${goal.name}`, detail: 'Toque para dizer onde este dinheiro está', end: h('span', { class: 'valor' }, moneyText(goal.now)), onclick: () => placeGoal(goal),
    }))),
    goods.length > 0 && h('h2', { class: 'secao' }, 'Meus bens'), goods.length > 0 && h('div', { class: 'lista mb-3' }, goods.map(line)), rates()]

  // O painel

  function totals({ total, change, kept, invested, goods: worthOfGoods }) {
    return card(h('div', { class: 'patrimonio' }, h('span', {}, 'Meu patrimônio'), h('strong', {}, moneyText(total)), change !== null && h('span', {}, `${moneyText(change, true)} neste mês`)),
      h('div', { class: 'numeros dinheiro' }, [['Guardado', kept], ['Investido', invested], ['Bens', worthOfGoods]].map(([name, value]) => h('div', {}, h('span', {}, name), h('strong', {}, moneyText(value))))))
  }

  function evolution(history) {
    if (history.length < 2) return null
    const values = history.map(([, value]) => value)
    const [low, high] = [Math.min(...values), Math.max(...values)]
    const points = values.map((value, index) => `${(index * 300) / (values.length - 1)},${high === low ? 50 : 96 - ((value - low) * 92) / (high - low)}`)
    const place = h('div', { class: 'evolucao', role: 'img', 'aria-label': `De ${moneyText(values[0])} em ${monthText(history[0][0])} a ${moneyText(values.at(-1))} hoje` })
    place.innerHTML = `<svg viewBox="0 0 300 100" width="100%" height="100%" preserveAspectRatio="none"><polyline points="${points.join(' ')}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`
    return card(h('h2', {}, 'Evolução'), place, h('div', { class: 'evolucao-pontas' }, [history[0], history.at(-1)].map(([month, value]) => h('span', {}, `${monthText(month)}: ${moneyText(value)}`))),
      h('details', {}, h('summary', {}, 'Ver mês a mês'), [...history].reverse().map(([month, value]) => h('div', { class: 'taxa' }, h('span', {}, monthText(month)), h('span', { class: 'valor' }, moneyText(value))))))
  }

  function shares(title, pairs) {
    if (!pairs.length) return null
    return card(h('h2', {}, title), pairs.map(([name, value]) => h('div', { class: 'gasto' },
      h('div', {}, h('span', {}, name), h('span', { class: 'valor' }, moneyText(value))), bar((value * 100) / pairs[0][1], `${name}: ${moneyText(value)}`))))
  }

  function rates() {
    const { rates: known, at } = taxas.kept()
    const checked = at ? new Date(at).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : ''
    const text = asking ? 'Buscando no Banco Central…' : problem ? `${problem}${checked && known.length ? ` Estes valores são de ${checked}.` : ''}` : checked && `Fonte: Banco Central. Conferido em ${checked}.`
    return card(h('h2', {}, 'Taxas'), known.map((rate) => h('div', { class: 'taxa' },
      h('span', {}, rate.name, h('small', {}, `${rate.about}, ${taxas.whenText(rate)}`)), h('span', { class: 'valor' }, taxas.rateText(rate)))),
    h('p', { class: 'text-secondary mt-2 mb-2', role: 'status' }, text), button('Atualizar taxas', () => ask(true), { icon: 'restore', disabled: asking || null }))
  }

  function ask(now) {
    asking = true
    problem = ''
    if (now) draw()
    taxas.update().catch((error) => { problem = error.message; failed = Date.now() }).finally(() => { asking = false; draw(true) })
  }

  // Os formulários

  function kindField(good, value) {
    return select(patrimonio.KINDS.filter((item) => (item.group === 'goods') === good).map((item) => [item.key, item.name]), value)
  }

  function editNew(good) {
    const name = input({ maxlength: 60, required: true, placeholder: good ? 'Ex.: Notebook' : 'Ex.: CDB para emergências' })
    const kind = kindField(good, good ? 'computer' : 'account')
    const bank = input({ maxlength: 40, placeholder: 'Ex.: Nubank' })
    const [put, now] = [money(0, good ? 'Ex.: R$ 4.500,00' : 'R$ 0,00'), money(0, 'R$ 0,00')]
    const day = input({ type: 'date', value: financas.today(), max: financas.today(), required: true })
    const detail = input({ maxlength: LONGEST_TITLE, placeholder: good ? 'Ex.: Dell, 16 GB' : 'Ex.: 110% do CDI, vence em 2028' })
    const save = async () => {
      await patrimonio.add({ name: name.value, kind: kind.value, bank: bank.value, detail: detail.value, put: optional(put) ?? 0, day: day.value, now: optional(now) })
      panel.close()
      draw()
    }
    const panel = sheet(good ? 'Adicionar um bem' : 'Adicionar dinheiro', form(save,
      field('Nome', name), field('Tipo', kind), !good && field('Banco ou corretora', bank),
      field(good ? 'Quanto custou' : 'Quanto coloquei', put, good ? null : 'Deixe vazio se não lembra.'), field(good ? 'Comprado em' : 'Quando', day),
      field(good ? 'Quanto acho que vale hoje' : 'Quanto há hoje', now, 'Deixe vazio se é o mesmo valor.'), field('Detalhe', detail), null))
  }

  /** Um lugar ou bem, com o histórico e o que dá para fazer com ele. */
  function open(uid) {
    const item = patrimonio.one(uid)
    const good = patrimonio.isGood(item)
    const again = (run) => () => { panel.close(); run() }
    const names = good ? ['Recebido', 'Custo'] : ['Retirada', 'Entrada']
    const lines = [...item.steps].reverse().slice(0, LAST_LINES).map((step) => {
      const title = [step.kind === 'value' ? 'Valor atualizado' : names[Number(step.cents > 0)], step.note].filter(Boolean).join(': ')
      return row({
        title, detail: `${dayText(step.day)}${step.goal ? `, meta ${step.goal}` : ''}`, end: h('span', { class: 'valor' }, moneyText(step.cents, step.kind === 'move' && !good)),
        onclick: step.move && again(() => editMove(item, step)),
      })
    })
    const panel = sheet(item.name,
      h('div', { class: 'patrimonio' }, h('strong', {}, moneyText(item.now)), h('span', {}, together(patrimonio.heldText(item)))),
      h('div', { class: 'acoes mb-3' }, button('Mudar dados', again(() => editPlace(item)), { icon: 'edit' }), button('Atualizar', again(() => editMove(item)), { kind: 'primary', icon: 'plus' })),
      h('h3', { class: 'secao' }, 'Histórico'), h('div', { class: 'lista' }, lines))
  }

  function editPlace(item) {
    const good = patrimonio.isGood(item)
    const name = input({ value: item.name, maxlength: 60, required: true })
    const kind = kindField(good, item.kind.key)
    const bank = input({ value: item.bank, maxlength: 40, placeholder: 'Ex.: Nubank' })
    const detail = input({ value: item.detail, maxlength: LONGEST_TITLE })
    const save = async () => {
      await patrimonio.savePlace({ name: name.value, kind: kind.value, bank: bank.value, detail: detail.value }, item.uid)
      panel.close()
      draw()
    }
    const remove = async () => {
      const kept = item.steps.some((step) => step.goal) ? ' O que é de uma meta continua na meta.' : ''
      if (!(await confirm(`Apagar ${item.name}?`, `O histórico dele também some, aqui e nos outros aparelhos.${kept}`, 'Apagar'))) return
      await patrimonio.removePlace(item.uid)
      panel.close()
      draw()
    }
    const panel = sheet(`Mudar ${item.name}`, form(save, field('Nome', name), field('Tipo', kind), !good && field('Banco ou corretora', bank), field('Detalhe', detail),
      button('Apagar', remove, { kind: 'danger', icon: 'delete' })))
  }

  function editMove(item, step) {
    const options = patrimonio.isGood(item) ? [['value', 'Quanto vale hoje'], ['in', 'Gastei nele'], ['out', 'Recebi de volta']]
      : [['in', 'Coloquei dinheiro'], ['out', 'Tirei dinheiro'], ['value', 'Quanto há hoje']]
    const what = select(options, !step || step.kind === 'value' ? 'value' : step.cents < 0 ? 'out' : 'in')
    const value = money(step?.cents ?? 0, 'R$ 0,00')
    const note = input({ value: step?.note ?? '', maxlength: LONGEST_TITLE, placeholder: 'Se quiser. Ex.: Sobra do mês' })
    const day = input({ type: 'date', value: step?.day ?? financas.today(), max: financas.today(), required: true })
    const save = async () => {
      const kind = what.value === 'value' ? 'value' : 'move'
      await patrimonio.saveMove(item.uid, { kind, cents: what.value === 'out' ? -cents(value) : cents(value), note: note.value, day: day.value }, step?.move)
      panel.close()
      draw()
    }
    const remove = async () => {
      if (!(await confirm('Apagar este lançamento?', `${moneyText(step.cents)}, em ${dayText(step.day)}.`, 'Apagar'))) return
      await patrimonio.removeMove(step.move)
      panel.close()
      draw()
    }
    const panel = sheet(item.name, form(save, field('O que aconteceu', what), field('Valor', value, `Hoje está em ${moneyText(item.now)}.`), field('Descrição', note), field('Dia', day),
      step && button('Apagar', remove, { kind: 'danger', icon: 'delete' })))
  }

  function placeGoal(goal) {
    const where = select([[ALREADY, 'Já está nos valores que anotei'], ...places()], ALREADY)
    const save = async () => {
      await financas.placeGoal(goal.uid, where.value === ALREADY ? null : where.value)
      panel.close()
      draw()
    }
    const panel = sheet(`Onde está o dinheiro de ${goal.name}?`, form(save,
      h('p', { class: 'text-secondary' }, 'Se escolher um lugar, este valor é somado ao que há nele. Se ele já faz parte do valor que você anotou em algum lugar, escolha a primeira opção, para não contar duas vezes.'),
      field('Onde', where), null))
  }
}
