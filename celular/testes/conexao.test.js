import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { parseTask } from '../src/adicionar.js'
import * as cadernos from '../src/cadernos.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { store } from '../src/receber.js'
import * as regras from '../src/regras.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc('--com-dados'), startBridge(), dados.open('conexao')])
  await dados.set('name', 'Celular de teste')
})
after(async () => {
  await conexao.sync()
  await pc.stop()
  bridge.stop()
})

test('um código errado não entra, e o certo entra uma vez', async () => {
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  const wrong = (code[0] === '3' ? '4' : '3') + code.slice(1)
  await assert.rejects(conexao.join({ addresses, port, code: wrong }), /incorreto/)
  assert.deepEqual(conexao.peers(), [])
  await conexao.join({ addresses: ['127.0.0.9', ...addresses], port, code })
  await conexao.sync()
  assert.deepEqual(await pc.run('devices'), [['Celular de teste', 'phone']])
  assert.equal(conexao.peers()[0].problem, '')
})

test('as tarefas e os cartões vão e voltam', async () => {
  assert.ok(regras.tasks().some((task) => task.title === 'Pagar a conta de luz'))
  assert.equal(regras.cards().length, 7)
  await regras.newTask({ title: 'Criada no celular' })
  const bill = regras.tasks().find((task) => task.title === 'Pagar a conta de luz')
  await regras.complete(bill.uid)
  await regras.review(regras.cards()[0], 'good')
  await conexao.sync()
  const found = await pc.run('tasks')
  assert.ok(found.some(([title]) => title === 'Criada no celular'))
  const bills = found.filter(([title]) => title === 'Pagar a conta de luz').map(([, ...rest]) => rest).sort()
  assert.deepEqual(bills, [['done', null], ['todo', 'mensal']])
  await pc.run('add', { title: 'Criada no PC' })
  await conexao.sync()
  assert.ok(regras.tasks().some((task) => task.title === 'Criada no PC'))
})

test('um arquivo do PC abre sem baixar, baixa e aparece nos dois', async () => {
  const find = async () => (await conexao.library()).find((item) => item.title === 'Trilha para estudar')
  const song = await find()
  assert.deepEqual(conexao.places(song), ['Computador'])
  const url = await conexao.urlOf(song)
  const part = await fetch(url, { headers: { Range: 'bytes=0-3' } })
  assert.deepEqual([part.status, await part.text()], [206, 'RIFF'])
  await conexao.download(song)
  await conexao.sync()
  assert.deepEqual(conexao.places(await find()).sort(), ['Computador', 'Este celular'])
  const local = await fetch(await conexao.urlOf(await find()))
  assert.equal((await local.arrayBuffer()).byteLength, song.size)
  const [, copies] = (await pc.run('library')).find(([title]) => title === 'Trilha para estudar')
  assert.equal(copies.length, 2)
  await conexao.removeDownload(await find())
  assert.deepEqual(conexao.places(await find()), ['Computador'])
})

test('entra na rede com um clique no computador, sem código', async () => {
  const [{ port, id, fingerprint }] = conexao.peers()
  const until = async (value) => {
    for (;;) {
      const knock = await pc.run('knock', value)
      if (knock) return knock
      await new Promise((resolve) => setTimeout(resolve, 50))
    }
  }
  await conexao.forget(id)
  let shown
  const joining = conexao.askToJoin({ address: '127.0.0.1', port }, (number) => { shown = number }, new AbortController().signal)
  const [name, number] = await until(null)
  while (!shown) await new Promise((resolve) => setTimeout(resolve, 20))
  assert.deepEqual([name, number], [conexao.deviceName(), shown])
  assert.equal(conexao.peers().length, 0)
  await pc.run('knock', true)
  const peer = await joining
  assert.deepEqual([peer.id, peer.fingerprint], [id, fingerprint])
  await conexao.sync()
  assert.equal(conexao.peers()[0].problem, '')

  const refused = assert.rejects(conexao.askToJoin({ address: '127.0.0.1', port }, () => {}, new AbortController().signal), /recusado/)
  await until(false)
  await refused
  await conexao.sync()
  assert.equal(conexao.peers()[0].problem, '')
})

test('o endereço do Tailscale entra na lista mesmo com muitos endereços antigos', async () => {
  const [peer] = conexao.peers()
  const old = Array.from({ length: 7 }, (_, index) => `192.168.0.${index + 10}`)
  await dados.set('peers', [{ ...peer, addresses: [peer.addresses[0], ...old] }])
  assert.equal(conexao.awayAddress(conexao.peers()[0]), undefined)
  await pc.run('addresses', ['127.0.0.1', '100.101.2.3'])
  await conexao.sync()
  assert.deepEqual(conexao.peers()[0].addresses.slice(0, 2), ['127.0.0.1', '100.101.2.3'])
  assert.equal(conexao.awayAddress(conexao.peers()[0]), '100.101.2.3')
  // Fora de casa: o primeiro endereço não responde e o seguinte sim.
  await dados.set('peers', [{ ...conexao.peers()[0], addresses: ['127.0.0.9', '127.0.0.1'] }])
  await conexao.sync()
  assert.equal(conexao.peers()[0].addresses[0], '127.0.0.1')
  await pc.run('addresses', ['127.0.0.1'])
})

test('a trilha e os títulos lidos no site continuam no PC', async () => {
  const step = async (name, done) => dados.save(await dados.uidOf('step', '', `lesson:${name}`), 'step', { key: `lesson:${name}`, done })
  await step('web', 1)
  const url = 'https://gibis.example/opds'
  await dados.save(await dados.uidOf('repository', '', url), 'repository', { name: 'Gibis', url, username: '' })
  const uid = await dados.uidOf('online', url, 'ep-1')
  await dados.save(uid, 'online', { title: 'Episódio 1', author: '', favorite: 0, progress_percent: 40, pages: 'https://gibis.example/{pageNumber}.jpg', repository: url, entry_id: 'ep-1', page_index: 3, page_count: 10 })
  await conexao.sync()
  assert.deepEqual(await pc.run('steps', ['network', true]), ['network', 'web'])
  assert.deepEqual(await pc.run('online'), [['Episódio 1', 3, 40]])
  await conexao.sync()
  assert.deepEqual(dados.list('step').filter((item) => item.done).map((item) => item.key).sort(), ['lesson:network', 'lesson:web'])
})

test('um arquivo do celular vai para o PC', async () => {
  const sha256 = await store(new Blob(['foto do celular']), 'Praia.jpg')
  const find = async () => (await conexao.library()).find((item) => item.sha256 === sha256)
  await conexao.send(await find(), conexao.peers()[0].id)
  await pc.run('scan')
  await conexao.sync()
  assert.deepEqual(conexao.places(await find()).sort(), ['Computador', 'Este celular'])
  await conexao.removeDownload(await find())
  assert.equal(await (await fetch(await conexao.urlOf(await find()))).text(), 'foto do celular')
})

test('a frase rápida é entendida como no PC', async () => {
  const now = '2026-12-23T10:00:00'
  for (const text of [
    'Pagar luz amanhã 18h', 'Estudar toda segunda às 19h30 por 50 min', 'Prova sexta', 'Ler dia 5/1',
    'Correr todo dia 6h', 'Backup todo mês', 'Reunião 24/12 14:30', 'Reunião hoje 9h', 'Ligar em 2 semanas',
    'Conta 31/02', 'Fórmula de Bhaskara', 'Revisar a cada 2 semanas 2h', 'Dentista quinta-feira às 8h',
    'Relatório nos dias úteis', 'Comprar 3 cadernos', 'Aniversário 10/03/27', 'Estudar toda quarta 9h',
  ]) {
    const mine = parseTask(text, { now: new Date(now) })
    const [title, due, rule, minutes] = await pc.run('quick', { text, now })
    assert.deepEqual(
      [mine.title, mine.due?.getTime() ?? null, mine.rule, mine.minutes],
      [title, due && new Date(due).getTime(), rule, minutes], text,
    )
  }
})

test('os cadernos têm o mesmo texto e a mesma busca nos dois', async () => {
  const [biology] = dados.list('notebook')
  const [source] = cadernos.sources(biology.uid)
  assert.equal(source.passages, undefined)
  assert.match((await dados.textOf(source.uid))[0][0], /menor unidade/)
  await cadernos.addSource(biology.uid, 'Plantas', 'text', cadernos.split('A fotossíntese usa a luz.\n\nAs raízes puxam a água. '.repeat(60)))
  await cadernos.ask(biology.uid, 'Como a mitocôndria produz energia?')
  const [found] = cadernos.entries(biology.uid).filter((item) => item.kind === 'search')
  assert.match(found.citations[0].text, /mitocôndrias/)
  await conexao.sync()
  const [[, sources, entries]] = await pc.run('notebooks')
  assert.deepEqual(sources, ['Célula', 'Plantas'])
  assert.ok(entries.includes('Como a mitocôndria produz energia?'))
  assert.equal((await pc.run('search', ['Biologia', 'mitocôndria energia']))[0], found.citations[0].text)
  await conexao.sync()
  await cadernos.remove(biology.uid)
  await conexao.sync()
  assert.deepEqual(await pc.run('notebooks'), [])
  assert.deepEqual(await dados.textOf(source.uid), [])
})

test('os trechos são cortados como no PC', async () => {
  for (const text of ['Uma frase. Outra frase!\n\nOutro parágrafo; fim', `${'palavra '.repeat(400)}fim.`, 'x'.repeat(2000), 'a compu-\ntação avança', '', ' \n ']) {
    assert.deepEqual(cadernos.split(text, 'p. 1'), await pc.run('split', text))
  }
})

test('a saúde do PC chega pronta e a do celular chega ao PC', async () => {
  const [{ id }] = conexao.peers()
  const report = await conexao.ask(id, 'GET', '/saude')
  assert.ok(report.summary && report.checks.every((check) => check.title && check.state))
  const facts = { kind: 'phone', name: 'Celular', booted_at: '2026-01-01T00:00:00+00:00', memory: { total: 8e9, available: 3e9 } }
  const answer = await conexao.ask(id, 'POST', '/saude', { facts })
  assert.ok(!JSON.stringify(answer.checks).includes('Windows'))
  assert.equal((await pc.run('health'))[0].name, 'Celular')
})

test('um celular removido pelo PC não entra mais', async () => {
  await pc.run('remove')
  await conexao.sync()
  assert.match(conexao.peers()[0].problem, /./)
  await assert.rejects(conexao.ask(conexao.peers()[0].id, 'GET', '/library'), { status: 401 })
})
