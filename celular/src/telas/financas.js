import '../financas.css'
import * as bloqueio from '../bloqueio.js'
import { LONGEST_TITLE, parseCents, readStatement, typedAmount } from '../extrato.js'
import * as dados from '../dados.js'
import * as financas from '../financas.js'
import * as planejar from '../planejar.js'
import { button, card, chips, confirm, empty, field, h, iconButton, input, longList, row, select, sheet, toast } from '../tela.js'
import { formatDay } from '../tempo.js'
import * as patrimonio from './patrimonio.js'

const VIEWS = [['mes', 'Mês'], ['contas', 'Contas'], ['metas', 'Metas'], ['patrimonio', 'Patrimônio']]
const MONTHS = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']
const LAST_SAVINGS = 3
const IDLE = 5 * 60_000 // Sem um toque por este tempo, a senha fecha a tela de novo.
const GUESS = [['', 'O Taskfy escolhe']]
const NAMES = financas.CATEGORIES.map((name) => [name, name])
export const [title, tab, still] = ['Finanças', 'mais', true]
export const parent = (view = 'mes') => (view === 'mes' ? 'mais' : 'financas')

let chosen = '' // O mês escolhido. Vazio segue o de hoje.
const SHORT = MONTHS.map((name) => name.slice(0, 3).toLowerCase())
const see = (view) => { location.hash = `#/financas/${view}` }
const thisMonth = () => financas.today().slice(0, 7)
/** O R$ não se separa do número no fim de uma linha. */
export const together = (text) => text.replaceAll('R$ ', 'R$\u00a0')
export const dayText = (day) => formatDay(new Date(`${day}T12:00`))
/** Um campo que já escreve o valor em reais enquanto a pessoa digita. */
export function money(value = 0, hint = 'Ex.: R$ 25,90') {
  let before = value ? financas.moneyText(Math.abs(value)) : ''
  const control = input({ type: 'text', inputmode: 'decimal', autocomplete: 'off', value: before, maxlength: 24, placeholder: hint })
  control.addEventListener('input', () => {
    const [text, place] = typedAmount(control.value, control.selectionStart, before)
    before = control.value = text
    control.setSelectionRange(place, place)
  })
  // Ao sair do campo os centavos se completam.
  control.addEventListener('blur', () => { try { before = control.value = financas.moneyText(cents(control)) } catch { /* O motivo aparece ao salvar. */ } })
  return control
}
export const cents = (control) => Math.abs(parseCents(control.value))
export const bar = (share, about) => {
  const inside = h('span', { style: `width:${Math.max(0, Math.min(100, share))}%` })
  return h('div', { class: 'barra', role: 'img', 'aria-label': about }, inside)
}

const CODE = 'Guarde este código'
let redraw = null // Enquanto a tela está aberta.
let picking = false // O Android esconde o aplicativo enquanto a pessoa escolhe um arquivo.
export const actions = () => iconButton('Bloqueio com senha', 'lock', setLock)

const secret = (props = {}) => input({ type: 'password', maxlength: 64, autocomplete: 'off', required: true, ...props })

function setLock() {
  if (bloqueio.on()) return changeLock()
  const [password, again] = [secret(), secret()]
  const panel = sheet('Bloquear Finanças', form(async () => {
    const code = await bloqueio.turnOn(password.value, again.value)
    panel.close()
    showCode(code)
  }, h('p', {}, 'Com senha, só você abre Finanças, aqui e nos seus outros aparelhos. A Irmã Olho deixa de ver e de lançar, e o resumo do dia não diz o nome das contas.'),
  field('Senha nova', password), field('Repita a senha', again), null, 'Ligar bloqueio'))
}

function changeLock() {
  const what = select([['change', 'Trocar a senha'], ['off', 'Desligar o bloqueio']], 'change')
  const [current, password, again] = [secret(), secret(), secret()]
  const more = [field('Senha nova', password), field('Repita a senha nova', again)]
  what.addEventListener('change', () => { for (const item of [...more, password, again]) item.hidden = what.value === 'off'; password.required = again.required = what.value !== 'off' })
  const panel = sheet('Bloqueio de Finanças', form(async () => {
    if (what.value === 'off') {
      await bloqueio.turnOff(current.value)
      panel.close()
      redraw?.()
      toast('Bloqueio desligado.')
      return
    }
    const code = await bloqueio.change(current.value, password.value, again.value)
    panel.close()
    showCode(code)
  }, field('O que fazer', what), field('Senha atual', current), more, null))
}

function showCode(code) {
  redraw?.()
  const panel = sheet(CODE, h('p', {}, 'Anote fora do Taskfy: é o único jeito de abrir Finanças se você esquecer a senha. Ele não aparece outra vez.'),
    h('p', { class: 'codigo' }, code), button('Já guardei', () => panel.close(), { kind: 'primary', class: 'btn btn-primary w-100' }))
}

function recover() {
  const code = input({ maxlength: 40, autocomplete: 'off', autocapitalize: 'characters', required: true })
  const panel = sheet('Esqueci a senha', form(async () => {
    await bloqueio.recover(code.value)
    panel.close()
    redraw?.()
    toast('Bloqueio desligado. Se quiser, crie outra senha no cadeado.')
  }, h('p', {}, 'Digite o código que apareceu quando você criou a senha. Ele desliga o bloqueio, e nada se apaga.'), field('Código de recuperação', code), null, 'Desligar o bloqueio'))
}

function locked() {
  const password = secret()
  const open = async () => {
    try { await bloqueio.open(password.value) } catch (error) { password.value = ''; throw error }
    redraw?.()
  }
  return [card(h('h2', {}, 'Finanças está bloqueada'), h('p', { class: 'text-secondary' }, 'Ela fecha de novo ao sair daqui, ao trocar de aplicativo ou depois de 5 minutos parado.'),
    form(open, field('Senha', password), button('Esqueci a senha', recover), 'Abrir'))]
}

/** Fecha a tela ao sair dela, ao esconder o aplicativo e depois de um tempo sem toque. Devolve como parar. */
function watch() {
  let last = Date.now()
  const close = () => {
    if (!bloqueio.on() || !bloqueio.isOpen()) return
    bloqueio.close()
    for (const dialog of document.querySelectorAll('#sheet dialog[open]')) if (dialog.getAttribute('aria-label') !== CODE) dialog.close() // Um formulário também mostra valores. O código não volta, e a pessoa pode ter ido anotar.
    redraw?.()
  }
  const touch = () => { last = Date.now() }
  const rest = () => Date.now() - last > IDLE && close()
  const seen = () => {
    if (document.hidden) return picking || close()
    rest()
    setTimeout(() => { picking = false }, 1000)
  }
  const timer = setInterval(rest, 10_000)
  const touches = ['pointerdown', 'keydown', 'input']
  for (const name of touches) document.addEventListener(name, touch, true)
  document.addEventListener('visibilitychange', seen)
  return () => {
    clearInterval(timer)
    for (const name of touches) document.removeEventListener(name, touch, true)
    document.removeEventListener('visibilitychange', seen)
    redraw = null
    if (!location.hash.startsWith('#/financas')) close()
  }
}

export function render(place, view = 'mes') {
  const body = h('div', {})
  const views = { mes, contas, metas, patrimonio: () => patrimonio.view((later) => (!later || body.isConnected) && draw()) }
  const open = new Set() // As metas que mostram todo o histórico.
  const parts = chips('Partes de Finanças', VIEWS, view, see)
  const draw = () => {
    parts.hidden = !bloqueio.isOpen()
    body.replaceChildren(...(bloqueio.isOpen() ? (views[view] ?? mes)() : locked()).filter(Boolean))
  }
  place.append(parts, body)
  const stop = dados.onChange((source) => source === 'other' && !body.querySelector('input:focus') && draw())
  let search = ''

  // Mês

  /** Uma linha como almoço 25,90 ontem vira um lançamento. */
  function quick() {
    const words = input({ value: '', maxlength: LONGEST_TITLE, placeholder: 'Ex.: almoço 25,90 ontem', 'aria-label': 'Lançar rápido, com o que foi, quanto e, se quiser, o dia', enterkeyhint: 'done', autocomplete: 'off' })
    const save = async () => {
      if (!words.value.trim()) return
      try {
        const entry = await planejar.saveTyped(words.value)
        chosen = entry.day.startsWith(thisMonth()) ? '' : entry.day.slice(0, 7)
        draw()
        toast(`Lançado: ${entry.title}, ${financas.moneyText(entry.cents, true)}, ${entry.category}, ${dayText(entry.day)}.`)
      } catch (error) { toast(error.message, null, null, 'erro') }
    }
    return h('form', { class: 'rapido', onsubmit: (event) => { event.preventDefault(); save() } }, words, iconButton('Lançar esta linha', 'plus', save))
  }

  function planCard() {
    const [name, amount, details] = planejar.planText(planejar.plan())
    return card(name && h('div', { class: 'patrimonio mb-1' }, h('span', {}, name), h('strong', {}, amount)), details && h('p', { class: 'text-secondary m-0' }, together(details)),
      planejar.limitWarnings().map((text) => h('p', { class: 'mt-2 mb-0' }, together(text))))
  }

  function lastMonths(month) {
    const [text, past] = [planejar.compared(month), planejar.history(month)]
    if (!text && past.length < 2) return null
    const most = Math.max(...past.map(([, value]) => value))
    return card(h('h2', {}, 'Nos últimos meses'), text && h('p', {}, together(text)), past.length > 1 && past.map(([name, value]) => h('div', { class: 'gasto' },
      h('div', {}, h('span', {}, `${SHORT[Number(name.slice(5)) - 1]}/${name.slice(2, 4)}`), h('span', { class: 'valor' }, financas.moneyText(value))), bar((value * 100) / most, `${name}: ${financas.moneyText(value)}`))))
  }

  function mes() {
    const month = chosen || thisMonth()
    const [year, number] = month.split('-').map(Number)
    const add = button('Lançar', () => editEntry(), { kind: 'primary', icon: 'plus' })
    const bring = button('Importar extrato', pickStatement, { icon: 'upload' })
    if (!financas.entries().length) {
      return [empty('wallet', 'Comece pelo que você gastou hoje', 'Lance à mão, ou baixe o extrato no aplicativo do banco, em OFX ou CSV, e importe aqui. Tudo fica nos seus aparelhos: o Taskfy não pede a senha nem fala com o banco.',
        h('div', { class: 'acoes' }, bring, add)), quick()]
    }
    const move = (step) => () => {
      const next = new Date(Date.UTC(year, number - 1 + step)).toISOString().slice(0, 7)
      chosen = next === thisMonth() ? '' : next
      draw()
    }
    const total = financas.monthTotals(month)
    const current = month === thisMonth()
    const limits = new Map(current ? financas.goals().filter((goal) => goal.kind === 'limit').map((goal) => [goal.category, goal.cents]) : [])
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
      quick(), current && planCard(),
      card(h('div', { class: 'numeros dinheiro' }, [['Entrou', total.entered], ['Saiu', total.spent], ['Diferença', total.entered - total.spent]]
        .map(([name, value]) => h('div', {}, h('span', {}, name), h('strong', {}, financas.moneyText(value)))))),
      h('div', { class: 'acoes mt-0 mb-3' }, bring, add),
      largest > 0 && card(h('h2', {}, 'Para onde foi'), total.categories.map(([name, value]) => h('div', { class: 'gasto' },
        h('div', {}, h('span', {}, name), h('span', { class: 'valor' }, financas.moneyText(value), limits.has(name) && h('small', {}, ` de ${financas.moneyText(limits.get(name))}`))), bar((value * 100) / largest, `${name}: ${financas.moneyText(value)}`)))),
      lastMonths(month),
      h('h2', { class: 'secao' }, 'Lançamentos'), h('div', { class: 'mb-2' }, words), found,
    ]
  }

  const entryRow = (item) => row({
    title: item.title, detail: `${dayText(item.day)}, ${item.category}`, end: h('span', { class: 'valor' }, financas.moneyText(item.cents, true)), onclick: () => editEntry(item),
  })

  function editEntry(item) {
    const value = money(item?.cents)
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
    picking = true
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
    const total = planejar.toPay().cents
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
    const value = money(item?.cents, '')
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
    const value = money(item.cents)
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
      h('p', { class: 'mb-2' }, together(financas.goalText(goal))),
      goal.kind === 'save' && h('div', { class: 'acoes mt-0' }, button('Retirar', () => put(goal, null, true), { icon: 'minus', disabled: goal.now <= 0 || null }), button('Guardar', () => put(goal), { icon: 'plus' })),
      goal.kind === 'save' && history(goal))), add]
  }

  function history(goal) {
    const found = financas.savings(goal.uid)
    const names = new Map(patrimonio.places())
    const shown = open.has(goal.uid) ? found : found.slice(0, LAST_SAVINGS)
    const toggle = () => { if (!open.delete(goal.uid)) open.add(goal.uid); draw() }
    return found.length > 0 && h('div', { class: 'mt-3' }, h('div', { class: 'lista' }, shown.map((item) => row({
      title: item.note || (item.cents > 0 ? 'Guardado' : 'Retirado'), detail: [dayText(item.day), names.get(item.place_id)].filter(Boolean).join(', '),
      end: h('span', { class: 'valor' }, financas.moneyText(item.cents, true)), onclick: () => put(goal, item),
    }))), found.length > LAST_SAVINGS && button(open.has(goal.uid) ? 'Mostrar menos' : `Ver os ${found.length} lançamentos`, toggle, { class: 'btn btn-link w-100' }))
  }

  function editGoal(goal) {
    const kind = select(financas.GOALS, goal?.kind ?? 'save')
    const value = money(goal?.cents, 'Ex.: R$ 1.500,00')
    const name = input({ value: goal?.name ?? '', maxlength: 60, placeholder: 'Ex.: Viagem' })
    const category = select([['', 'Tudo o que gasto'], ...NAMES], goal?.category ?? '')
    const due = input({ type: 'date', value: goal?.due ?? '' })
    const [nameField, categoryField, dueField] = [field('Nome', name), field('Categoria', category), field('Prazo', due, 'Deixe vazio se não tem pressa.')]
    const adapt = () => { nameField.hidden = dueField.hidden = kind.value !== 'save'; categoryField.hidden = kind.value === 'save' }
    kind.addEventListener('change', adapt)
    adapt()
    const save = async () => {
      await financas.saveGoal({ kind: kind.value, cents: cents(value), name: name.value, category: category.value, due: due.value }, goal?.uid)
      panel.close()
      draw()
    }
    const remove = async () => {
      if (!(await confirm(`Apagar ${goal.name}?`, goal.kind === 'save' ? 'O histórico da meta some. O dinheiro que você disse onde está continua lá, no Patrimônio.' : 'Os lançamentos do mês não mudam.', 'Apagar'))) return
      await financas.removeGoal(goal.uid)
      panel.close()
      draw()
    }
    const panel = sheet(goal ? 'Editar meta' : 'Nova meta', form(save,
      !goal && field('Tipo', kind), nameField, categoryField, field('Valor', value), dueField, goal && button('Apagar', remove, { kind: 'danger', icon: 'delete' })))
  }

  /** Guarda na meta ou tira dela. Com item, muda o que já foi escrito. */
  function put(goal, item = null, out = item?.cents < 0) {
    const last = item ?? financas.savings(goal.uid)[0] // O próximo vai para o mesmo lugar do último.
    const value = money(item?.cents, 'Ex.: R$ 500,00')
    const note = input({ value: item?.note ?? '', maxlength: LONGEST_TITLE, required: out && !item, placeholder: out ? 'Ex.: Reparo do banheiro' : 'Ex.: Sobrou da compra do mês' })
    const day = input({ type: 'date', value: item?.day ?? financas.today(), max: financas.today(), required: true })
    const where = select([['', 'Sem dizer onde'], ...patrimonio.places(), [patrimonio.ALREADY, 'Já está nos valores que anotei']], last?.place_id ?? (last?.counted ? patrimonio.ALREADY : ''))
    const save = async () => {
      const counted = where.value === patrimonio.ALREADY
      await financas.putInGoal(goal.uid, out ? -cents(value) : cents(value), { note: note.value, day: day.value, place: counted ? null : where.value, counted }, item?.uid)
      panel.close()
      draw()
    }
    const remove = async () => {
      if (!(await confirm('Apagar este lançamento?', `${[financas.moneyText(item.cents), item.note].filter(Boolean).join(', ')}. O total da meta muda.`, 'Apagar'))) return
      await financas.removeSaving(item.uid)
      panel.close()
      draw()
    }
    const panel = sheet(`${out ? 'Retirar de' : 'Guardar em'} ${goal.name}`, form(save,
      field('Valor', value), field(out ? 'Motivo' : 'Descrição', note), field('Dia', day), field(out ? 'De onde sai' : 'Onde fica', where),
      item && button('Apagar', remove, { kind: 'danger', icon: 'delete' })))
  }

  redraw = draw
  const unwatch = watch()
  draw()
  return () => { stop(); unwatch() }
}

export function importedText({ added, known, matched }) {
  const parts = [`${added} ${added === 1 ? 'novo' : 'novos'}`]
  if (known) parts.push(`${known} já ${known === 1 ? 'estava' : 'estavam'} aqui`)
  if (matched) parts.push(`${matched} você já tinha lançado`)
  return `Extrato importado: ${parts.join(', ')}.`
}

/** Os campos e, no fim, a outra ação ao lado de Salvar. */
export function form(save, ...content) {
  const text = typeof content.at(-1) === 'string' ? content.pop() : 'Salvar'
  const other = content.pop()
  return h('form', { onsubmit: (event) => event.preventDefault() }, content, h('div', { class: 'acoes' }, other, button(text, save, { kind: 'primary', type: 'submit' })))
}
