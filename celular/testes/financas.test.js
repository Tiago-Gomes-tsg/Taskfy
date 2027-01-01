import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, beforeEach, test } from 'node:test'
import * as bloqueio from '../src/bloqueio.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { parseCents, readStatement, typedAmount } from '../src/extrato.js'
import * as financas from '../src/financas.js'
import * as patrimonio from '../src/patrimonio.js'
import * as planejar from '../src/planejar.js'
import * as taxas from '../src/taxas.js'
import { startBridge, startPc } from './pc.js'

const latin = (text) => Uint8Array.from(text, (char) => char.charCodeAt(0))
const utf8 = (text) => new TextEncoder().encode(text)
const FILES = [
  `OFXHEADER:100\nCHARSET:1252\n<OFX><BANKACCTFROM><ACCTID>123-4</BANKACCTFROM><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261203120000[-3:BRT]<TRNAMT>-25.90<FITID>1<MEMO>IFD*Padaria S&amp;B</STMTTRN>
<STMTTRN><DTPOSTED>20261203</DTPOSTED><TRNAMT>-5.00</TRNAMT><MEMO>Ônibus  &#233;</MEMO></STMTTRN>
<STMTTRN><DTPOSTED>20261203<TRNAMT>-5.00<MEMO>Ônibus é
<STMTTRN><DTPOSTED>20261205<TRNAMT>3500.000<NAME>SALARIO\n</BANKTRANLIST></OFX>`,
  '<OFX><CREDITCARDMSGSRSV1><ACCTID>9\n<STMTTRN><DTPOSTED>20261203<TRNAMT>20.00<MEMO>Uber\n<STMTTRN><DTPOSTED>20261203<TRNAMT>30.00<MEMO>Steam',
  'Data,Valor,Identificador,Descrição\n03/12/2026,-10.50,abc,Compra no débito - Mercado Bom\n',
  'Extrato Conta Corrente\nConta ;123\n\nData Lançamento;Histórico;Descrição;Valor;Saldo\r\n03/12/2026;Pix enviado;Maria;-1.010,50;5,00\r\n04/12/2026;Saldo do dia;Saldo do dia;5,00;5,00\r\n05/12/2026;Tarifa;;-1,00;5,00',
  'Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)\n03/12/26;"Conta; ""luz""";1;;99,90;1\n04/12/26;Pix;2;7,00;;1\n99/12/26;Errado;2;7,00;;1\n',
  'date,title,amount\n2026-12-03,Uber,20.00\n2026-12-04,Pagamento recebido,-50.00\n',
]

let pc
let bridge
before(async () => { [pc, bridge] = await Promise.all([startPc(), startBridge()]) })
after(async () => { await pc.stop(); bridge.stop() })
let turn = 0
beforeEach(() => dados.open(`financas-${turn += 1}`))

test('o celular lê o extrato como o computador, com as mesmas marcas e categorias', async () => {
  for (const file of FILES) {
    const found = await readStatement(latin(file))
    const mine = found.lines.map(({ mark, day, title, cents }) => [mark, day, title, cents, financas.guess(title)])
    assert.ok(mine.length)
    assert.deepEqual([mine, found.card, found.inverted], await pc.run('statement', file))
  }
  for (const wrong of ['', 'a,b\n1,2', '<OFX></OFX>']) await assert.rejects(readStatement(utf8(wrong)))
})

test('valores e vencimentos dão o mesmo nos dois', async () => {
  const written = ['25,90', '25.9', 'R$ 1.234,56', '1,234.56', '1.234', '1.234.567', '-10', '(10,00)', '10,00 D', '10,00 C', '−3,5', ',50', '0,005', '1,2345', '', 'abc', '12a3', '9'.repeat(15)]
  const mine = written.map((text) => { try { return parseCents(text) } catch (error) { return error.message } })
  assert.deepEqual(mine, await pc.run('cents', written))
  const cases = [['2026-12-31', 'month', 31], ['2027-01-31', 'month', 31], ['2028-02-29', 'year', 29], ['2027-02-28', 'month', 31], ['2026-12-28', 'week', 28], ['2026-12-28', '', 28]]
  assert.deepEqual(cases.map((item) => financas.nextDue(...item)), await pc.run('next_due', cases))
})

test('tudo funciona sozinho no celular', async () => {
  const { lines } = await readStatement(latin(FILES[0]))
  await financas.saveEntry({ title: 'Padaria', cents: -2590, day: '2026-12-02' })
  assert.deepEqual(await financas.importLines(lines), { added: 3, known: 0, matched: 1 })
  assert.deepEqual(await financas.importLines(lines), { added: 0, known: 4, matched: 0 })
  const salary = financas.entries('2026-12', 'salario')[0]
  await financas.removeEntry(salary.uid)
  assert.equal((await financas.importLines(lines)).added, 0)
  assert.deepEqual(financas.monthTotals('2026-12'), { entered: 0, spent: 3590, categories: [['Alimentação', 2590], ['Transporte', 1000]] })

  const bill = await financas.saveBill({ title: 'Notebook', cents: 30000, due: financas.today(), repeats: 'month', times: 2 })
  assert.equal(await financas.payBill(bill), false)
  await financas.payBill(bill)
  assert.deepEqual([financas.bills().length, financas.entries('', 'notebook').length], [0, 2])

  const goal = await financas.saveGoal({ kind: 'save', cents: 100000, name: 'Viagem' })
  assert.equal(await financas.putInGoal(goal, 30000), 30000)
  await assert.rejects(financas.putInGoal(goal, -30001, { note: 'Conserto' }), /mais do que foi guardado/)
  await assert.rejects(financas.saveGoal({ kind: 'save', cents: 1, name: 'viágem' }), /Já existe/)
  await financas.saveGoal({ kind: 'limit', cents: 50000 })
  assert.match(financas.goalText(financas.goals()[0]), /neste mês/)
  for (const wrong of [{ title: '', cents: -1 }, { title: 'A', cents: 0 }, { title: 'A', cents: -1, day: '2026-02-30' }, { title: 'A', cents: -1, category: 'Outra' }]) await assert.rejects(financas.saveEntry(wrong))
  assert.deepEqual([0, -5, 123456789].map((cents) => financas.moneyText(cents)), ['R$ 0,00', '-R$ 0,05', 'R$ 1.234.567,89'])
})

test('o mesmo extrato e a mesma conta paga nos dois aparelhos contam uma vez', async () => {
  const file = 'Data,Valor,Descricao\n03/12/2026,-90.00,Mercado Bom\n'
  await pc.run('money_import', file)
  await pc.run('money_bill', ['Luz', 5000, '2026-12-31', 'month'])
  await financas.importLines((await readStatement(utf8(file))).lines)
  await conexao.join(conexao.readInvitation((await pc.run('code')).text))
  await conexao.sync()
  const [bill] = financas.bills()
  await Promise.all([pc.run('money_pay', '2026-12-31'), financas.payBill(bill.uid, 0, '2026-12-31')])
  const goal = await financas.saveGoal({ kind: 'save', cents: 1000, name: 'Viagem' })
  await financas.putInGoal(goal, 150)
  await conexao.sync()
  await conexao.sync()
  assert.deepEqual(await pc.run('money'), [
    [['Luz', -5000, '2026-12-31', 'Moradia'], ['Mercado Bom', -9000, '2026-12-03', 'Mercado']], [['Luz', '2027-01-31', 0]], [['Viagem', 150]],
  ])
  assert.deepEqual([financas.entries().length, financas.bills().map((item) => item.due)], [2, ['2027-01-31']])
})

test('quem lança pela Irmã Olho sempre confirma', async () => {
  const { levelOf, run } = await import('../src/agente/ferramentas.js')
  assert.equal(levelOf('ver_financas'), 'read')
  for (const name of ['lancar_dinheiro', 'criar_conta_a_pagar', 'marcar_conta_paga', 'criar_meta', 'guardar_na_meta', 'anotar_patrimonio', 'atualizar_patrimonio']) assert.equal(levelOf(name), 'money')
  await run('lancar_dinheiro', { tipo: 'gasto', titulo: 'Padaria', valor: '12,50' })
  await run('criar_conta_a_pagar', { titulo: 'Internet', vence: financas.today(), valor: '99,90', repete: 'mes' })
  assert.match(await run('marcar_conta_paga', { nome: 'internet' }), /A próxima vence em/)
  await run('criar_meta', { tipo: 'juntar', valor: '1000', nome: 'Viagem', prazo: '2090-06-30' })
  assert.match(await run('ver_financas', {}), /para ver quanto ainda dá para gastar[^]*Para ter tudo até 30\/06\/2090/)
  await assert.rejects(run('criar_meta', { tipo: 'limite', valor: '10', prazo: '2090-06-30' }), /prazo/)
  await run('editar_financas', { tipo: 'meta', nome: 'Viagem', prazo: 'nenhum' })
  assert.equal(financas.goals()[0].due, '')
  assert.equal(await run('guardar_na_meta', { meta: 'viagem', valor: '100' }), 'Viagem: R$ 100,00 de R$ 1.000,00')
  const seen = await run('ver_financas', {})
  assert.match(seen, /saiu R\$ 112,40/)
  assert.match(seen, /Internet.*todo mês/)
  await assert.rejects(async () => run('ver_financas', { mes: 'dezembro' }))
  assert.equal(await run('anotar_patrimonio', { nome: 'Reserva', tipo: 'CDB ou RDB', banco: 'Nubank', pago: '1000', vale: '1.050,00' }), 'Anotado: Reserva, R$ 1.050,00')
  await assert.rejects(run('guardar_na_meta', { meta: 'viagem', valor: '-50', onde: 'reserva' }), /motivo/)
  assert.equal(await run('guardar_na_meta', { meta: 'viagem', valor: '-50', descricao: 'Conserto', onde: 'reserva' }), 'Viagem: R$ 50,00 de R$ 1.000,00')
  assert.equal(await run('atualizar_patrimonio', { nome: 'reserva', acao: 'vale', valor: '1.100' }), 'Reserva: R$ 1.100,00')
  assert.match(await run('ver_patrimonio', {}), /Nubank R\$ 1\.100,00[^]*Reserva \(CDB ou RDB, Nubank\): R\$ 1\.100,00/)
  assert.match(await run('ver_financas', {}), /-R\$ 50,00, Conserto/)
})

test('os valores aparecem em reais enquanto a pessoa digita, como no computador', async () => {
  const cases = [['R$ 1.500', 8, ''], ['25.9', 4, ''], ['R$ 1.500,00', 11, ''], ['5', 1, 'R$ 10,00'], ['R$ 1.00', 5, 'R$ 1.500'], ['R$ .500', 3, 'R$ 1.500'],
    ['1,234.56', 8, ''], ['R$1.500', 2, 'R$ 1.500'], ['abc', 3, ''], ['', 0, 'R$ 1'], ['R$ ', 3, 'R$ 1'], ['R$ 1.500,555', 12, 'R$ 1.500,55'], ['-20', 3, '-2']]
  for (const keys of ['1500,5', '1500.50', '0,05', ',5', '007', '12a3', '1234567890123', '1,2,3', '15<<<', '1500,<<<7']) {
    let [text, place] = ['', 0]
    for (const key of keys) {
      const next = key === '<' ? [text.slice(0, Math.max(0, place - 1)) + text.slice(place), Math.max(0, place - 1), text] : [text.slice(0, place) + key + text.slice(place), place + 1, text]
      cases.push(next)
      ;[text, place] = typedAmount(...next)
    }
  }
  // Uma tecla em cada lugar de um valor pronto.
  for (const base of ['R$ 1.234,56', 'R$ 100', 'R$ 0,5']) {
    for (let place = 0; place <= base.length; place += 1) {
      for (const key of ['7', '0', ',', '.']) cases.push([base.slice(0, place) + key + base.slice(place), place + 1, base])
      if (place) cases.push([base.slice(0, place - 1) + base.slice(place), place - 1, base])
    }
  }
  assert.deepEqual(cases.map((item) => typedAmount(...item)), await pc.run('typed', cases))
  assert.deepEqual(typedAmount('R$ 1500', 7, 'R$ 150'), ['R$ 1.500', 8])
})

const view = () => {
  const found = patrimonio.worth()
  return [
    found.held.map((item) => [item.name, item.bank, item.now, item.put, patrimonio.heldText(item)]), found.loose.map((item) => [item.name, item.now]),
    [found.kept, found.invested, found.goods, found.total], found.kinds, found.banks, found.history, found.change,
    financas.goals().flatMap((goal) => financas.savings(goal.uid)).map((item) => [item.day, item.cents, item.note]),
  ]
}
const ago = (days) => new Date(Date.parse(financas.today()) - days * 86400_000).toISOString().slice(0, 10)

test('o patrimônio soma o mesmo nos dois aparelhos', async () => {
  await conexao.join(conexao.readInvitation((await pc.run('code')).text))
  await conexao.sync()
  const cdb = await patrimonio.add({ name: 'CDB', kind: 'cdb', bank: 'Nubank', detail: '110% do CDI', put: 100000, day: ago(90), now: 104000 })
  await patrimonio.add({ name: 'Ação', kind: 'stock', bank: 'nubank', put: 50000, day: ago(40), now: 45000 })
  await patrimonio.add({ name: 'Conta', kind: 'account', now: 0 })
  const goal = await financas.saveGoal({ kind: 'save', cents: 6000000, name: 'Apartamento' })
  await financas.putInGoal(goal, 50000, { note: '500 que sobrou da compra do mês', place: cdb })
  await financas.putInGoal(goal, 20000)
  await conexao.sync()
  await pc.run('worth_add', ['Notebook', 'computer', '', 'Dell', 450000, ago(400), 300000])
  await pc.run('worth_move', ['CDB', 'move', 1000, 'Sobra'])
  await pc.run('goal_put', ['Apartamento', -10000, 'Reparo do banheiro'])
  await conexao.sync()
  const mine = view()
  assert.deepEqual(mine, await pc.run('worth'))
  assert.deepEqual(mine[2], /* A meta do teste anterior tem 150. */ [10150, 200000, 300000, 510150])
  assert.deepEqual(mine[4], [['Nubank', 200000], [patrimonio.LOOSE, 10150]])
  assert.equal(mine[5].length, 12)

  // Apagar um lugar não apaga o que é da meta, e apagar a meta não apaga o que está em um lugar.
  await patrimonio.removePlace(cdb)
  await conexao.sync()
  assert.deepEqual(view(), await pc.run('worth'))
  assert.equal(patrimonio.worth().loose[0].now, 60000)
  const stocks = patrimonio.held().find((item) => item.name === 'Ação').uid
  await financas.placeGoal(goal, stocks)
  await financas.removeGoal(goal)
  await conexao.sync()
  assert.deepEqual(view(), await pc.run('worth'))
  assert.equal(patrimonio.one(stocks).now, 105000)
})

test('as metas guardam a descrição, pedem o motivo e entendem lançamentos antigos', async () => {
  const goal = await financas.saveGoal({ kind: 'save', cents: 6000000, name: 'Apartamento' })
  await dados.save(null, 'money_saving', { goal_id: goal, cents: 30000, day: ago(30) }) // Como a versão anterior gravava.
  await dados.save(null, 'money_saving', { goal_id: goal, cents: -5000, day: ago(29) })
  assert.deepEqual([financas.goals()[0].now, financas.savings(goal)[0].note, patrimonio.worth().total], [25000, '', 25000])
  await assert.rejects(financas.putInGoal(goal, -100), /motivo/)
  await assert.rejects(financas.putInGoal(goal, 100, { day: ago(-2) }), /até hoje/)
  const saving = await financas.putInGoal(goal, 50000, { note: '500 que sobrou' }).then(() => financas.savings(goal)[0])
  assert.equal(await financas.putInGoal(goal, 60000, { note: '600 que sobrou' }, saving.uid), 85000)
  await financas.putInGoal(goal, -80000, { note: 'Reparo do banheiro' })
  await assert.rejects(financas.removeSaving(saving.uid), /Apague antes/)
  await financas.placeGoal(goal, null)
  assert.equal(patrimonio.worth().total, 0) // Já está nos valores anotados, então não soma de novo.
})

test('uma linha escrita vira o mesmo lançamento nos dois', async () => {
  const lines = ['almoço 25,90 ontem', 'gastei 30 reais no mercado', '2 pizzas 60', 'R$ 18 uber 99', 'Recebi 1.500 do freela dia 20', 'salário 3500 em 05/12', 'presente +50 24/12', 'padaria r$12,5, anteontem.', 'dia 31 aluguel 900',
    'paguei 40 conto de luz no dia 5', 'curso 1.234,56 03/02/27', 'livro -20', 'dia 10', '', 'almoço', '25,90', 'almoço 0', 'almoço 10 31/02', 'a de 10 com', 'x 10 29/02', '10 dia', 'ônibus 5 hoje em']
  const cases = lines.flatMap((line) => ['2026-12-12', '2027-03-01'].map((day) => [line, day]))
  const mine = cases.map(([line, day]) => { try { return Object.values(planejar.parseEntry(line, day)) } catch (error) { return error.message } })
  assert.deepEqual(mine, await pc.run('money_typed', cases))
  assert.deepEqual(mine[0], ['Almoço', -2590, '2026-12-11'])
})

test('quanto dá para gastar, a comparação e o prazo dizem o mesmo nos dois', async () => {
  await conexao.join(conexao.readInvitation((await pc.run('code')).text))
  await conexao.sync()
  const month = financas.today().slice(0, 7)
  const before = new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5)) - 2)).toISOString().slice(0, 7)
  const same = async () => {
    await conexao.sync()
    const mine = [planejar.planText(planejar.plan()), planejar.limitWarnings(), [month, before, '2020-01'].map((item) => [planejar.compared(item), planejar.history(item)]), financas.goals().map(financas.goalText)]
    assert.deepEqual(mine, await pc.run('money_plan', [month, before, '2020-01']))
    return mine
  }
  await same()
  for (const [title, cents, day, category] of [['Freela', 500000, `${month}-01`, 'Outros'], ['Compra', -30000, `${before}-01`, 'Mercado'], ['Compra', -70000, `${month}-01`, 'Mercado'], ['Cinema', -5000, `${month}-01`, 'Lazer']]) await financas.saveEntry({ title, cents, day, category })
  await financas.saveBill({ title: 'Aluguel', cents: 90000, due: `${before}-28`, repeats: 'month' })
  await financas.saveBill({ title: 'Água', cents: 0, due: financas.today() })
  const due = new Date(Date.parse(financas.today()) + 200 * 86400_000).toISOString().slice(0, 10)
  const goal = await financas.saveGoal({ kind: 'save', cents: 100001, name: 'Curso', due })
  await financas.putInGoal(goal, 7000)
  const [plan, , [[compared]], goals] = await same()
  assert.match(plan.join(' '), /Já descontei .* contas a pagar e R\$ 7\d,\d\d guardados em metas\. Falta contar 1 conta sem valor\./)
  assert.match(compared, /a mais que em .*Mercado/)
  assert.ok(goals.some((text) => /Para ter tudo até .* por mês\.$/.test(text)))
  await financas.saveGoal({ kind: 'limit', cents: 80000, category: 'Mercado' })
  await financas.saveGoal({ kind: 'limit', cents: 90000 }) // Só com os gastos de cima já passa do aviso, mesmo no dia 1º.
  assert.equal((await same())[1].length, 2)
  await assert.rejects(financas.saveGoal({ kind: 'save', cents: 1, name: 'Outra', due: financas.today() }), /prazo/)
})

test('a senha vale nos dois aparelhos, fecha a IA e o resumo, e o código desliga', async () => {
  const { levelOf, run } = await import('../src/agente/ferramentas.js')
  const resumo = await import('../src/resumo.js')
  await conexao.join(conexao.readInvitation((await pc.run('code')).text))
  await conexao.sync()
  await financas.saveBill({ title: 'Segredo', cents: 12345, due: financas.today() })
  const said = async () => (await resumo.lines()).find((line) => line.key === 'bills').text
  assert.match(await said(), /conta/)
  assert.deepEqual([bloqueio.on(), bloqueio.isOpen()], [false, true])
  await assert.rejects(bloqueio.turnOn('abc', 'abc'), /4 a 64/)
  await assert.rejects(bloqueio.turnOn('senha é 1', 'outra'), /iguais/)
  const code = await bloqueio.turnOn('senha é 1', 'senha é 1')
  assert.match(code, /^([A-Z2-9]{4}-){3}[A-Z2-9]{4}$/)
  const [row] = dados.list('money_lock')
  assert.ok(!JSON.stringify(row).includes('senha é 1') && !JSON.stringify(row).includes(code.replaceAll('-', '')))
  assert.equal(await said(), 'Você tem contas para ver em Finanças.')
  for (const [name, input] of [['ver_financas', {}], ['ver_patrimonio', {}], ['lancar_dinheiro', { tipo: 'gasto', titulo: 'A', valor: '1' }], ['apagar', { tipo: 'conta_a_pagar', nome: 'Segredo' }]]) {
    assert.equal(levelOf(name, input), 'read')
    await assert.rejects(run(name, input), /bloqueada com senha/)
  }
  await conexao.sync()
  assert.equal(await pc.run('lock', ['is_open']), false)
  assert.equal(await pc.run('lock', ['open', 'errada']), 'Senha incorreta.')
  assert.equal(await pc.run('lock', ['open', 'senha e\u0301 1']), null)
  const other = await pc.run('lock', ['change', 'senha é 1', 'nova senha', 'nova senha'])
  await conexao.sync()
  assert.equal(bloqueio.isOpen(), false)
  await assert.rejects(bloqueio.open('senha é 1'), /incorreta/)
  await assert.rejects(bloqueio.recover(code), /código/)
  await bloqueio.recover(other.toLowerCase().replaceAll('-', ' '))
  await conexao.sync()
  assert.equal(await pc.run('lock', ['on']), false)
  assert.equal(financas.bills().some((bill) => bill.title === 'Segredo'), true)
  await assert.rejects(bloqueio.recover(''), /código/)
})

test('o patrimônio recusa o que não faz sentido', async () => {
  const place = await patrimonio.add({ name: 'Conta', kind: 'account', put: 1000 })
  const good = await patrimonio.add({ name: 'Celular', kind: 'phone', bank: 'ignorado', put: 180000 })
  assert.equal(patrimonio.one(good).bank, '')
  for (const [values, reason] of [[{ name: 'conta', kind: 'cdb', put: 1 }, /Já existe/], [{ name: 'A', kind: 'x', put: 1 }, /tipo/], [{ name: 'A', kind: 'cdb' }, /quanto/], [{ name: '', kind: 'cdb', put: 1 }, /nome/], [{ name: 'A', kind: 'cdb', put: 1, day: ago(-2) }, /até hoje/]]) await assert.rejects(patrimonio.add(values), reason)
  await assert.rejects(patrimonio.saveMove(place, { kind: 'move', cents: -1001 }), /Há só R\$ 10,00 em Conta/)
  assert.equal(await patrimonio.saveMove(place, { kind: 'value', cents: 0 }), 0)
  const goal = await financas.saveGoal({ kind: 'save', cents: 1000, name: 'Viagem' })
  await assert.rejects(financas.putInGoal(goal, 100, { place: good }), /guarda dinheiro/)
  // O que a meta juntou antes do último valor do lugar também se soma ao que há nele.
  await financas.putInGoal(goal, 700, { day: ago(10) })
  await financas.placeGoal(goal, place)
  assert.equal(patrimonio.one(place).now, 700)
  // Um tipo de uma versão mais nova continua somando.
  await dados.save(null, 'money_place', { mark: 'x', name: 'Novo', kind: 'de_amanha' })
  assert.equal(patrimonio.held().find((item) => item.name === 'Novo').kind.name, 'Outro')
})

test('as taxas vêm do Banco Central sem levar nada da pessoa, e ficam guardadas', async () => {
  const last = financas.today()
  const text = (day) => day.split('-').reverse().join('/')
  const answer = [{ data: text(ago(-3)), valor: '99.00' }, { data: text(ago(1)), valor: '13.75' }, { data: text(ago(5)), valor: '15.00' }]
  assert.deepEqual(taxas.read(answer, last), [13.75, ago(1)])
  const odd = [answer, [], {}, null, [{ data: 'x', valor: '1' }]]
  const mine = odd.map((item) => { try { return taxas.read(item, last) } catch (error) { return error.message } })
  assert.deepEqual(mine, await pc.run('rates', odd.map((item) => [item, last])))
  assert.ok(taxas.stale())
  const asked = []
  await taxas.update(async (url, options) => { asked.push(url); assert.equal(options.credentials, 'omit'); return { ok: true, json: async () => answer } })
  assert.ok(asked.length === 5 && asked.every((url) => /^https:\/\/api\.bcb\.gov\.br\/dados\/serie\/bcdata\.sgs\.\d+\/dados\?formato=json&dataInicial=[\d/]{10}&dataFinal=[\d/]{10}$/.test(url)))
  assert.deepEqual([taxas.stale(), taxas.rateText(taxas.kept().rates[0]), taxas.whenText(taxas.kept().rates[0])], [false, '13,75% ao ano', text(ago(1))])
  await assert.rejects(taxas.update(async () => { throw new TypeError('x') }), /Sem internet/)
  assert.equal(taxas.kept().rates.length, 5)
})
