import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, beforeEach, test } from 'node:test'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { parseCents, readStatement } from '../src/extrato.js'
import * as financas from '../src/financas.js'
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
  await assert.rejects(financas.putInGoal(goal, -30001), /mais do que foi guardado/)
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
  for (const name of ['lancar_dinheiro', 'criar_conta_a_pagar', 'marcar_conta_paga', 'criar_meta', 'guardar_na_meta']) assert.equal(levelOf(name), 'money')
  await run('lancar_dinheiro', { tipo: 'gasto', titulo: 'Padaria', valor: '12,50' })
  await run('criar_conta_a_pagar', { titulo: 'Internet', vence: financas.today(), valor: '99,90', repete: 'mes' })
  assert.match(await run('marcar_conta_paga', { nome: 'internet' }), /A próxima vence em/)
  await run('criar_meta', { tipo: 'juntar', valor: '1000', nome: 'Viagem' })
  assert.equal(await run('guardar_na_meta', { meta: 'viagem', valor: '100' }), 'Viagem: R$ 100,00 de R$ 1.000,00')
  const seen = await run('ver_financas', {})
  assert.match(seen, /saiu R\$ 112,40/)
  assert.match(seen, /Internet.*todo mês/)
  await assert.rejects(async () => run('ver_financas', { mes: 'dezembro' }))
})
