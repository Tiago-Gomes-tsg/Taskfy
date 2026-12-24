import '../financas.css'
import { LONGEST_TITLE, parseCents, readStatement } from '../extrato.js'
import * as dados from '../dados.js'
import * as financas from '../financas.js'
import { button, card, chips, confirm, empty, field, h, iconButton, input, longList, row, select, sheet, toast } from '../tela.js'
import { formatDay } from '../tempo.js'

const VIEWS = [['mes', 'Mês'], ['contas', 'Contas'], ['metas', 'Metas']]
const MONTHS = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']
const GUESS = [['', 'O Taskfy escolhe']]
const NAMES = financas.CATEGORIES.map((name) => [name, name])
export const [title, tab, still] = ['Finanças', 'mais', true]
export const parent = (view = 'mes') => (view === 'mes' ? 'mais' : 'financas')

let chosen = '' // O mês escolhido. Vazio segue o de hoje.
const see = (view) => { location.hash = `#/financas/${view}` }
const thisMonth = () => financas.today().slice(0, 7)
const dayText = (day) => formatDay(new Date(`${day}T12:00`))
const amount = (value = '', hint = 'Ex.: 25,90') => input({ type: 'text', inputmode: 'decimal', value, maxlength: 20, placeholder: hint })
const cents = (control) => Math.abs(parseCents(control.value))
const bar = (share, about) => {
  const inside = h('span', { style: `width:${Math.max(0, Math.min(100, share))}%` })
  return h('div', { class: 'barra', role: 'img', 'aria-label': about }, inside)
}

export function render(place, view = 'mes') {
  const body = h('div', {})
  const views = { mes, contas, metas }
  const draw = () => body.replaceChildren(...(views[view] ?? mes)().filter(Boolean))
  const parts = chips('Partes de Finanças', VIEWS, view, see)
  place.append(parts, body)
  const stop = dados.onChange((source) => source === 'other' && !body.querySelector('input:focus') && draw())
  let search = ''

  // Mês

  function mes() {
    const month = chosen || thisMonth()
    const [year, number] = month.split('-').map(Number)
    const add = button('Lançar', () => editEntry(), { kind: 'primary', icon: 'plus' })
    const bring = button('Importar extrato', pickStatement, { icon: 'upload' })
    if (!financas.entries().length) {
      return [empty('wallet', 'Comece pelo que você gastou hoje', 'Lance à mão, ou baixe o extrato no aplicativo do banco, em OFX ou CSV, e importe aqui. Tudo fica nos seus aparelhos: o Taskfy não pede a senha nem fala com o banco.',
        h('div', { class: 'acoes' }, bring, add))]
    }
    const move = (step) => () => {
      const next = new Date(Date.UTC(year, number - 1 + step)).toISOString().slice(0, 7)
      chosen = next === thisMonth() ? '' : next
      draw()
    }
    const total = financas.monthTotals(month)
    const largest = total.categories[0]?.[1] ?? 0
    const found = h('div', { 'aria-live': 'polite' })
    const list = () => {
      const items = financas.entries(month, search)
      found.replaceChildren(items.length ? longList(items, entryRow) : h('p', { class: 'text-secondary' }, search ? 'Nada encontrado neste mês.' : 'Nada lançado neste mês.'))
    }
    const words = input({ type: 'search', value: search, placeholder: 'Buscar neste mês', 'aria-label': 'Buscar lançamentos deste mês', oninput: () => { search = words.value; list() } })
    list()
    return [
      h('div', { class: 'mes-topo' }, iconButton('Mês anterior', 'left', move(-1)), h('h2', {}, `${MONTHS[number - 1]} ${year}`), iconButton('Mês seguinte', 'right', move(1))),
      card(h('div', { class: 'numeros dinheiro' }, [['Entrou', total.entered], ['Saiu', total.spent], ['Diferença', total.entered - total.spent]]
        .map(([name, value]) => h('div', {}, h('span', {}, name), h('strong', {}, financas.moneyText(value)))))),
      h('div', { class: 'acoes mt-0 mb-3' }, bring, add),
      largest > 0 && card(h('h2', {}, 'Para onde foi'), total.categories.map(([name, value]) => h('div', { class: 'gasto' },
        h('div', {}, h('span', {}, name), h('span', { class: 'valor' }, financas.moneyText(value))), bar((value * 100) / largest, `${name}: ${financas.moneyText(value)}`)))),
      h('h2', { class: 'secao' }, 'Lançamentos'), h('div', { class: 'mb-2' }, words), found,
    ]
  }

  const entryRow = (item) => row({
    title: item.title, detail: `${dayText(item.day)}, ${item.category}`, end: h('span', { class: 'valor' }, financas.moneyText(item.cents, true)), onclick: () => editEntry(item),
  })

  function editEntry(item) {
    const value = amount(financas.plainText(item?.cents ?? 0))
    const name = input({ value: item?.title ?? '', maxlength: LONGEST_TITLE, required: true, placeholder: 'Ex.: Almoço' })
    const kind = select([['out', 'Gasto'], ['in', 'Entrada']], item?.cents > 0 ? 'in' : 'out')
    const category = select(item ? NAMES : [...GUESS, ...NAMES], item?.category ?? '')
    const day = input({ type: 'date', value: item?.day ?? financas.today(), required: true })
    const save = async () => {
      await financas.saveEntry({ title: name.value, cents: kind.value === 'out' ? -cents(value) : cents(value), day: day.value, category: category.value }, item?.uid)
      panel.close()
      draw()
    }
    const remove = async () => {
      if (!(await confirm(`Apagar ${item.title}?`, item.bank ? 'Ele não volta quando você importar o mesmo extrato.' : 'Ele também sai dos outros aparelhos.', 'Apagar'))) return
      await financas.removeEntry(item.uid)
      panel.close()
      draw()
    }
    const panel = sheet(item ? 'Editar lançamento' : 'Novo lançamento', form(save,
      field('Valor', value), field('Descrição', name), field('Tipo', kind), field('Categoria', category), field('Dia', day),
      item && button('Apagar', remove, { kind: 'danger', icon: 'delete' })))
  }

  // O Android não conhece o tipo OFX, então a escolha aceita qualquer arquivo e a leitura confere.
  function pickStatement() {
    const picker = h('input', { type: 'file', hidden: true, onchange: async () => {
      const [file] = picker.files
      picker.remove()
      if (!file) return
      try { review(await readStatement(new Uint8Array(await file.arrayBuffer()))) } catch (error) { toast(error.message, null, null, 'erro') }
    } })
    document.body.append(picker)
    picker.click()
  }

  function review({ lines, card: isCard, inverted }) {
    const days = lines.map((line) => line.day).sort()
    const text = (day) => day.split('-').reverse().join('/')
    const invert = select([['', 'Negativos, com o sinal de menos'], ['1', 'Positivos, como em algumas faturas']], inverted ? '1' : '')
    const save = async () => {
      const result = await financas.importLines(lines, invert.value === '1')
      if (result.added) chosen = days.at(-1).slice(0, 7) === thisMonth() ? '' : days.at(-1).slice(0, 7)
      panel.close()
      draw()
      toast(importedText(result))
    }
    const panel = sheet('Importar extrato', form(save,
      h('p', {}, `${lines.length} ${lines.length === 1 ? 'lançamento' : 'lançamentos'}, de ${text(days[0])} a ${text(days.at(-1))}. O que já está aqui não se repete.`),
      h('div', { class: 'lista mb-3' }, lines.slice(0, 3).map((line) => row({ title: line.title, detail: text(line.day), end: h('span', { class: 'valor' }, financas.moneyText(line.cents)) }))),
      isCard && h('p', { class: 'text-secondary' }, `É uma fatura de cartão. Para não contar duas vezes, ponha o pagamento dela na categoria ${financas.APART}.`),
      field('Gastos no arquivo', invert), null, 'Importar'))
  }

  // Contas

  function contas() {
    const all = financas.bills()
    const add = button('Nova conta', () => editBill(), { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100' })
    if (!all.length) return [empty('wallet', 'Nenhuma conta a vencer', 'Anote as contas do mês e as parcelas. Elas aparecem no resumo do dia quando estiver perto de vencer.', add)]
    const total = all.filter((item) => item.due.slice(0, 7) <= thisMonth()).reduce((sum, item) => sum + item.cents, 0)
    return [total > 0 && h('p', { class: 'text-secondary' }, `A pagar até o fim do mês: ${financas.moneyText(total)}`),
      ...all.map((item) => {
        const late = item.due < financas.today()
        const repeats = Object.fromEntries(financas.REPEATS)[item.repeats]
        return card(
          h('div', { class: 'd-flex align-items-center gap-2' },
            h('div', { class: 'flex-fill', style: 'min-width:0' }, h('h2', { class: 'm-0 text-break' }, item.title),
              h('span', { class: late ? '' : 'text-secondary' }, [`${late ? 'Atrasada, venceu' : 'Vence'} ${dayText(item.due)}`, item.repeats && repeats.toLowerCase(), item.times && `faltam ${item.times}`].filter(Boolean).join(', '))),
            iconButton(`Editar ${item.title}`, 'edit', () => editBill(item))),
          h('div', { class: 'd-flex align-items-center justify-content-between gap-2 mt-2' },
            h('span', { class: 'valor' }, item.cents ? financas.moneyText(item.cents) : 'Valor muda'), button('Paguei', () => pay(item), { icon: 'check' })))
      }), add]
  }

  function editBill(item) {
    const name = input({ value: item?.title ?? '', maxlength: LONGEST_TITLE, required: true, placeholder: 'Ex.: Internet' })
    const value = amount(financas.plainText(item?.cents ?? 0), '')
    const due = input({ type: 'date', value: item?.due ?? financas.today(), required: true })
    const repeats = select(financas.REPEATS, item?.repeats ?? 'month')
    const times = input({ type: 'text', inputmode: 'numeric', value: item?.times ?? 0, maxlength: 3 })
    const category = select(item ? NAMES : [...GUESS, ...NAMES], item?.category ?? '')
    const save = async () => {
      if (!/^\d*$/.test(times.value.trim())) throw new Error('Escreva as parcelas em números.')
      await financas.saveBill({ title: name.value, cents: value.value.trim() ? cents(value) : 0, due: due.value, repeats: repeats.value, times: Number(times.value), category: category.value }, item?.uid)
      panel.close()
      draw()
    }
    const remove = async () => {
      if (!(await confirm(`Apagar ${item.title}?`, 'O que já foi pago continua nos lançamentos.', 'Apagar'))) return
      await financas.removeBill(item.uid)
      panel.close()
      draw()
    }
    const panel = sheet(item ? 'Editar conta' : 'Nova conta', form(save,
      field('Nome', name), field('Valor', value, 'Deixe vazio se muda todo mês.'), field('Vencimento', due), field('Repete', repeats),
      field('Parcelas que faltam', times, 'Use 0 quando a conta não tem fim.'), field('Categoria', category),
      item && button('Apagar', remove, { kind: 'danger', icon: 'delete' })))
  }

  function pay(item) {
    const value = amount(financas.plainText(item.cents))
    const day = input({ type: 'date', value: financas.today(), required: true })
    const save = async () => {
      const known = await financas.payBill(item.uid, cents(value), day.value)
      panel.close()
      draw()
      toast(known ? 'Conta paga. O pagamento já estava no extrato.' : 'Conta paga e lançada no mês.')
    }
    const panel = sheet(`Paguei ${item.title}`, form(save,
      h('p', { class: 'text-secondary' }, 'Só anota o pagamento que você já fez. O Taskfy não move dinheiro.'), field('Valor pago', value), field('Dia', day), null))
  }

  // Metas

  function metas() {
    const all = financas.goals()
    const add = button('Nova meta', () => editGoal(), { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100' })
    if (!all.length) return [empty('star', 'Nenhuma meta ainda', 'Junte para algo que você quer, ou defina o máximo que pretende gastar por mês em uma categoria.', add)]
    return [...all.map((goal) => card(
      h('div', { class: 'd-flex align-items-center' }, h('h2', { class: 'flex-fill m-0 text-break' }, goal.name), iconButton(`Editar ${goal.name}`, 'edit', () => editGoal(goal))),
      h('div', { class: 'my-2' }, bar((goal.now * 100) / goal.cents, `${Math.round((goal.now * 100) / goal.cents)}%`)),
      h('p', { class: 'mb-2' }, financas.goalText(goal)),
      goal.kind === 'save' && button('Guardar', () => put(goal), { icon: 'plus' }))), add]
  }

  function editGoal(goal) {
    const kind = select(financas.GOALS, goal?.kind ?? 'save')
    const value = amount(financas.plainText(goal?.cents ?? 0), 'Ex.: 1.500,00')
    const name = input({ value: goal?.name ?? '', maxlength: 60, placeholder: 'Ex.: Viagem' })
    const category = select([['', 'Tudo o que gasto'], ...NAMES], goal?.category ?? '')
    const [nameField, categoryField] = [field('Nome', name), field('Categoria', category)]
    const adapt = () => { nameField.hidden = kind.value !== 'save'; categoryField.hidden = kind.value === 'save' }
    kind.addEventListener('change', adapt)
    adapt()
    const save = async () => {
      await financas.saveGoal({ kind: kind.value, cents: cents(value), name: name.value, category: category.value }, goal?.uid)
      panel.close()
      draw()
    }
    const remove = async () => {
      if (!(await confirm(`Apagar ${goal.name}?`, 'Os lançamentos do mês não mudam.', 'Apagar'))) return
      await financas.removeGoal(goal.uid)
      panel.close()
      draw()
    }
    const panel = sheet(goal ? 'Editar meta' : 'Nova meta', form(save,
      !goal && field('Tipo', kind), nameField, categoryField, field('Valor', value), goal && button('Apagar', remove, { kind: 'danger', icon: 'delete' })))
  }

  function put(goal) {
    const value = amount('', 'Ex.: 100')
    const way = select([['in', 'Guardar'], ['out', 'Tirar']], 'in')
    const save = async () => {
      await financas.putInGoal(goal.uid, way.value === 'in' ? cents(value) : -cents(value))
      panel.close()
      draw()
    }
    const panel = sheet(goal.name, form(save, field('Valor', value), field('O que fazer', way), null))
  }

  draw()
  return stop
}

export function importedText({ added, known, matched }) {
  const parts = [`${added} ${added === 1 ? 'novo' : 'novos'}`]
  if (known) parts.push(`${known} já ${known === 1 ? 'estava' : 'estavam'} aqui`)
  if (matched) parts.push(`${matched} você já tinha lançado`)
  return `Extrato importado: ${parts.join(', ')}.`
}

/** Os campos e, no fim, a outra ação ao lado de Salvar. */
function form(save, ...content) {
  const text = typeof content.at(-1) === 'string' ? content.pop() : 'Salvar'
  const other = content.pop()
  return h('form', { onsubmit: (event) => event.preventDefault() }, content, h('div', { class: 'acoes' }, other, button(text, save, { kind: 'primary', type: 'submit' })))
}
