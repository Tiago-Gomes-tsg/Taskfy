// A conexão do aplicativo Android, em Java, contra um Taskfy de PC de verdade.
import assert from 'node:assert/strict'
import { execFile, execFileSync, spawn } from 'node:child_process'
import { createHash, randomBytes } from 'node:crypto'
import 'fake-indexeddb/auto'
import fs from 'node:fs'
import http from 'node:http'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import { createInterface } from 'node:readline'
import JSZip from 'jszip'
import { after, before, test } from 'node:test'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { startBridge, startPc } from './pc.js'

const java = (name) => (process.env.JAVA_HOME ? path.join(process.env.JAVA_HOME, 'bin', name) : name)
const root = path.resolve(import.meta.dirname, '..')
const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'taskfy-java-'))
// O Android já traz o org.json. Aqui ele vem do que o Gradle baixou para montar o aplicativo.
const gradle = path.join(os.homedir(), '.gradle/caches/modules-2/files-2.1/org.json/json')
const json = fs.globSync('*/*/json-*.jar', { cwd: gradle }).filter((name) => !name.includes('sources')).map((name) => path.join(gradle, name)).pop()
const classes = [folder, json].join(path.delimiter)
const run = (...args) =>
  new Promise((resolve, reject) => {
    execFile(java('java'), ['-cp', classes, 'app.taskfy.celular.Prova', ...args.map(String)], { maxBuffer: 1e8 }, (error, output) => (error ? reject(error) : resolve(output)))
  })
let pc
let bridge
let peer
let song
before(async () => {
  const source = path.join(root, 'android/app/src/main/java/app/taskfy/celular')
  const files = ['Conexao', 'Direto', 'Fluxo', 'Baixar', 'Internet', 'Enviar', 'Volta', 'Linha', 'Segredos', 'Chamado', 'Modelo', 'Lembretes', 'Painel'].map((name) => path.join(source, `${name}.java`))
  execFileSync(java('javac'), ['-encoding', 'UTF-8', '-nowarn', '-cp', json, '-d', folder, ...files, path.join(root, 'testes/nativo/Prova.java')], { stdio: ['ignore', 'inherit', 'pipe'] })
  ;[pc, bridge] = await Promise.all([startPc('--com-dados', '--com-celular'), startBridge(), dados.open('nativo')])
  const { port, code } = conexao.readInvitation((await pc.run('code')).text)
  await conexao.join({ addresses: ['127.0.0.1'], port, code })
  await conexao.sync()
  ;[peer] = conexao.peers()
  song = (await conexao.library()).find((item) => item.title === 'Trilha para estudar')
})
after(async () => {
  await pc.stop()
  bridge.stop()
  fs.rmSync(folder, { recursive: true, force: true })
})
const who = () => [peer.port, peer.fingerprint, dados.get('device'), peer.tokens[0]]

test('vê a mesma identidade que o PC mostrou', async () => {
  assert.equal(await run('ver', peer.port), peer.fingerprint)
  assert.equal(await run('ver', 1), 'ERRO O outro aparelho não respondeu.')
})

test('só fala com quem tem a identidade certa', async () => {
  assert.match(await run('pedir', ...who(), '/library', ''), /^200 \{"files"/)
  const [port, , device, token] = who()
  assert.equal(await run('pedir', port, '0'.repeat(64), device, token, '/library', ''), 'ERRO Outro aparelho respondeu neste endereço.')
  assert.match(await run('pedir', port, peer.fingerprint, device, 'x'.repeat(43), '/library', ''), /^401 .*error/)
  const facts = JSON.stringify({ facts: { kind: 'phone', name: 'Ligação', booted_at: '2026-12-20T08:00:00Z' } })
  assert.match(await run('pedir', ...who(), '/saude', facts), /^200 .*checks/)
})

test('a resposta em bytes traz o número antes do corpo e aproveita a conexão', async () => {
  const before = await pc.run('connections')
  assert.match(await run('direto', ...who(), '/library'), /^200 (\d+) 200 \1 200 \1 $/)
  assert.equal((await pc.run('connections')) - before, 1)
  assert.match(await run('direto', ...who(), '/nada'), /^404 /)
  assert.match(await run('direto', 1, ...who().slice(1), '/library'), /^599 /)
})

test('vários pedidos seguidos usam a mesma conexão', async () => {
  const facts = JSON.stringify({ facts: { kind: 'phone', name: 'Celular', booted_at: '2026-12-20T08:00:00Z' } })
  const before = await pc.run('connections')
  const answers = (await run('varios', ...who(), '/saude', facts)).trim().split(' ')
  assert.ok(answers.length === 12 && answers.every((item) => item.startsWith('200:')), answers.join(' '))
  assert.equal((await pc.run('connections')) - before, 1)
})

test('lê um trecho sem baixar, continua depois de uma queda e baixa conferindo', async () => {
  const file = [`/files/${song.copies[0].id}`, song.size]
  const whole = Buffer.from(await (await fetch(await conexao.urlOf(song))).arrayBuffer())
  assert.equal(await run('trecho', ...who(), ...file, 100), `100 ${song.size - 100} ${whole.subarray(100).toString('hex')}`)
  assert.equal(await run('cortado'), '0123456789 2')
  const target = path.join(folder, 'musica')
  assert.equal(await run('baixar', ...who(), ...file, song.sha256, target), `baixado ${song.size}`)
  assert.equal(createHash('sha256').update(fs.readFileSync(target)).digest('hex'), song.sha256)
  fs.rmSync(target)
  // O que já tinha chegado é aproveitado: com o começo trocado, a conferência percebe.
  fs.writeFileSync(`${target}.part`, whole.subarray(0, 1000))
  assert.equal(await run('baixar', ...who(), ...file, song.sha256, target), `baixado ${song.size}`)
  fs.rmSync(target)
  fs.writeFileSync(`${target}.part`, Buffer.alloc(1000))
  assert.match(await run('baixar', ...who(), ...file, song.sha256, target), /^ERRO O arquivo mudou/)
  assert.match(await run('baixar', ...who(), ...file, '0'.repeat(64), target), /^ERRO O arquivo mudou/)
  assert.deepEqual(fs.readdirSync(folder), ['app'])
})

test('manda um arquivo grande ao PC em pedaços e não manda de novo o que já está lá', async () => {
  const file = path.join(folder, 'video')
  const data = randomBytes(9_000_000)
  const sha256 = createHash('sha256').update(data).digest('hex')
  fs.writeFileSync(file, data)
  const send = () => run('enviar', ...who(), '/', data.length, sha256, file)
  assert.equal(await send(), '4194304 8388608 9000000 enviado')
  await pc.run('scan')
  assert.equal(await send(), 'enviado')
  await conexao.sync()
  const item = (await conexao.library()).find((found) => found.sha256 === sha256)
  assert.deepEqual([item.name, item.size, conexao.places(item)], ['Do celular.bin', data.length, ['Computador']])
  fs.rmSync(file)
})

test('a senha de um site só vai ao servidor dela, mesmo com desvios', async () => {
  const listen = (answer) => new Promise((resolve) => { const server = http.createServer(answer).listen(0, '127.0.0.1', () => resolve([server, `http://127.0.0.1:${server.address().port}`])) })
  const seen = (request, response) => response.end(request.headers.authorization ?? 'nada')
  const [other, away] = await listen(seen)
  const [server, home] = await listen((request, response) => {
    if (request.url === '/fora') return response.writeHead(302, { Location: `${away}/x` }).end()
    if (request.url === '/dentro') return response.writeHead(302, { Location: '/x' }).end()
    if (request.url === '/roda') return response.writeHead(302, { Location: '/roda' }).end()
    if (request.url === '/arquivo') return response.writeHead(302, { Location: 'file:///c:/x' }).end()
    if (request.url === '/recusa') return response.writeHead(401).end()
    if (request.url === '/video') return response.writeHead(206, { 'Content-Range': 'bytes 0-0/5000' }).end('v')
    seen(request, response)
  })
  const basic = `Basic ${Buffer.from('eu:segredo').toString('base64')}`
  try {
    assert.equal(await run('site', `${home}/x`, home, '', ''), `-1 ${basic}`)
    assert.equal(await run('site', `${home}/dentro`, home, '', ''), `-1 ${basic}`)
    assert.equal(await run('site', `${home}/fora`, home, '', ''), '-1 nada')
    assert.equal(await run('site', `${away}/x`, home, '', ''), '-1 nada')
    assert.equal(await run('site', `${home}/x`, '', 'Chave 1', ''), '-1 Chave 1')
    assert.equal(await run('site', `${home}/dentro`, '', 'Chave 1', ''), '-1 nada')
    assert.equal(await run('site', `${home}/video`, '', '', 'bytes=0-0'), '5000 v')
    // Só o endereço que a pessoa escolheu pode ser da rede dela. Um site da internet não leva o celular até lá.
    const inside = /^ERRO O site apontou para um endereço da sua rede/
    assert.match(await run('site', `${home}/x`, '', '', '', 'https://catalogo.example/opds'), inside)
    assert.match(await run('site', `${home.replace('127.0.0.1', 'localhost')}/x`, '', '', '', 'https://catalogo.example/opds'), inside)
    assert.equal(await run('site', `${away}/x`, '', '', '', `${home}/opds`), '-1 nada')
    assert.match(await run('site', `${home}/roda`, '', '', ''), /^ERRO O site desvia/)
    assert.match(await run('site', `${home}/arquivo`, '', '', ''), /^ERRO O endereço precisa/)
    assert.match(await run('site', `${home}/recusa`, '', '', ''), /^ERRO O site recusou/)
  } finally {
    for (const item of [server, other]) { item.closeAllConnections(); item.close() }
  }
})

test('reconhece códigos e senhas como o computador', async () => {
  const samples = JSON.parse(fs.readFileSync(path.join(root, 'testes/segredos.json'), 'utf8'))
  const kinds = [['codigo', 0, true], ['conversa', 0, false], ['reservado', 1, true], ['comum', 1, false]]
  for (const [name, place, expected] of kinds) {
    const child = spawn(java('java'), ['-cp', classes, 'app.taskfy.celular.Prova', 'segredos'])
    child.stdin.end(JSON.stringify(samples[name]))
    let output = ''
    for await (const data of child.stdout) output += data
    const wrong = samples[name].filter((_text, index) => JSON.parse(output)[index][place] !== expected)
    assert.deepEqual(wrong, [], name)
  }
})

/** O celular de mentira, com a parte do Android que conversa com o computador. */
function phone(changes = {}) {
  const { id, name, fingerprint, tokens, port, addresses } = { ...peer, ...changes }
  const child = spawn(java('java'), ['-cp', classes, 'app.taskfy.celular.Prova', 'linha', JSON.stringify({ id, name, fingerprint, tokens, port, addresses }), dados.get('device')])
  const waiting = []
  createInterface({ input: child.stdout }).on('line', (line) => waiting.shift()?.(JSON.parse(line)))
  return {
    say: (...order) => new Promise((resolve) => { waiting.push(resolve); child.stdin.write(`${JSON.stringify(order)}\n`) }),
    stop: () => child.stdin.end(),
  }
}
const see = () => pc.run('phone', ['see'])
const kinds = (list) => list.map((item) => { const { kind, text } = JSON.parse(item); return [kind, text ?? ''] })
const until = async (check) => {
  for (let turn = 0; turn < 60; turn++) {
    const found = await check()
    if (found) return found
    await new Promise((resolve) => { setTimeout(resolve, 100) })
  }
  throw new Error('Não aconteceu.')
}

test('um pedido do PC solta a pergunta que espera, é feito uma vez só, e o que deu errado volta', async () => {
  const app = phone()
  try {
    assert.equal((await app.say('falar', 0)).answer, '')
    await app.say('falar', 0)
    assert.deepEqual((await see()).allows, ['clip', 'ring'])
    await app.say('esperar')
    await pc.run('phone', ['push', 'ring'])
    const { done } = await until(async () => { const found = await app.say('nada'); return found.done.length && found })
    assert.deepEqual(kinds(done), [['ring', '']])
    assert.deepEqual((await app.say('falar', 0)).done, [])
    await app.say('recusar')
    await pc.run('phone', ['push', 'quiet'])
    await app.say('falar', 5)
    await app.say('falar', 0)
    await until(async () => (await see()).said.some(([text]) => text === 'O celular não deixou.'))
  } finally {
    app.stop()
  }
})

const MINUTE = 60_000
const prova = async (name, given) => {
  const child = spawn(java('java'), ['-cp', classes, 'app.taskfy.celular.Prova', name])
  child.stdin.end(JSON.stringify(given))
  let output = ''
  for await (const data of child.stdout) output += data
  return JSON.parse(output)
}
/** Lembretes.java, comandado por passos: [o que fazer, com o quê, a hora]. */
const reminders = (...steps) => prova('lembretes', steps)
const NOW = new Date(2026, 11, 27, 12, 0).getTime()
const version = (moment, device = 'a') => `${String(moment).padStart(13, '0')}-0000-${device.repeat(32)}`
const bill = (at, changes = {}) => ({ id: 'luz', version: version(NOW - 1000), kind: 'task', at, title: 'Pagar luz', ...changes })
const choose = (items, changes = {}) => ['escolher', { on: true, lead: 15, clock: version(NOW).slice(0, 18), items, fires: [], ...changes }]

test('avisa antes do prazo e quando ele passa, uma vez cada, mesmo que o celular reinicie no meio', async () => {
  const at = NOW + 60 * MINUTE
  assert.deepEqual(await reminders(
    [...choose([bill(at)]), NOW], ['proximo', null, NOW], ['vencidos', null, NOW], ['reabrir'],
    ['vencidos', null, at - 15 * MINUTE], ['reabrir'], ['vencidos', null, at - 14 * MINUTE], ['proximo', null, at - 14 * MINUTE],
    ['vencidos', null, at + MINUTE], ['vencidos', null, at + 9 * MINUTE], ['proximo', null, at + 9 * MINUTE],
  ), [null, at - 15 * MINUTE, [], null, [['Prazo próximo', 'Pagar luz (27/12/2026 13:00)', 'tarefas', false]], null, [], at + MINUTE,
    [['Tarefa atrasada', 'Pagar luz (27/12/2026 13:00)', 'tarefas', false]], [], 0])
})

test('o que já estava atrasado ao ligar não vira aviso, mas uma tarefa nova em cima da hora vira', async () => {
  const old = bill(NOW - 60 * MINUTE)
  const fresh = bill(NOW + 5 * MINUTE, { id: 'nova', title: 'Ligar' })
  assert.deepEqual(await reminders([...choose([old]), NOW], ['vencidos', null, NOW], [...choose([old, fresh]), NOW], ['vencidos', null, NOW]),
    [null, [], null, [['Prazo próximo', 'Ligar (27/12/2026 12:05)', 'tarefas', false]]])
})

test('um prazo de dia inteiro mostra só a data, e o atraso dele, à meia-noite, chega sem som', async () => {
  const night = new Date(2026, 11, 27, 23, 59).getTime()
  assert.deepEqual(await reminders([...choose([bill(night)]), NOW], ['vencidos', null, night - 15 * MINUTE], ['vencidos', null, night + MINUTE]),
    [null, [['Prazo próximo', 'Pagar luz (27/12/2026)', 'tarefas', false]], [['Tarefa atrasada', 'Pagar luz (27/12/2026)', 'tarefas', true]]])
})

test('muitos de uma vez viram um aviso só', async () => {
  const many = [1, 2, 3, 4, 5].map((n) => bill(NOW + (n < 3 ? 20 : 60) * MINUTE, { id: `t${n}` }))
  assert.deepEqual(await reminders([...choose(many), NOW], ['vencidos', null, NOW + 50 * MINUTE]),
    [null, [['Tarefas', '2 atrasada(s) e 3 com prazo próximo.', 'tarefas', false]]])
})

test('o estudo avisa a hora de começar, e um que ficou para trás não aparece', async () => {
  const study = { id: 'e', version: '', kind: 'study', at: NOW + 60 * MINUTE, minutes: 50, title: 'Estudar Física' }
  const start = [...choose([study]), NOW]
  assert.deepEqual(await reminders(start, ['proximo', null, NOW], ['vencidos', null, study.at + 1000], ['vencidos', null, study.at + MINUTE]),
    [null, study.at, [['Estudar Física', 'Agora, por 50min.', 'cronograma', false]], []])
  assert.deepEqual((await reminders(start, ['vencidos', null, study.at + 20 * MINUTE]))[1], [['Estudar Física', 'Começou às 13:00, por 50min.', 'cronograma', false]])
  assert.deepEqual((await reminders(start, ['vencidos', null, study.at + 40 * MINUTE], ['proximo', null, study.at + 40 * MINUTE])).slice(1), [[], 0])
  const fire = { at: NOW + 8 * 60 * MINUTE, title: 'Estudo: 5 dias seguidos', text: 'Falta o de hoje para o foguinho não apagar.' }
  assert.deepEqual((await reminders([...choose([], { fires: [fire] }), NOW], ['proximo', null, NOW], ['vencidos', null, fire.at], ['vencidos', null, fire.at])).slice(1),
    [fire.at, [[fire.title, fire.text, 'cronograma', false]], []])
})

test('o que muda no computador vale aqui com o aplicativo fechado, e a versão mais nova vence dos dois lados', async () => {
  const at = NOW + 60 * MINUTE
  const start = [...choose([bill(at)]), NOW]
  const from = (items, mark = 'm1') => ['computador', { mark, items, fires: [] }, NOW]
  const done = bill(0, { version: version(NOW + 1000, 'b'), title: '' })
  // Concluída lá: não avisa, e o aviso que já apareceu sai.
  assert.deepEqual(await reminders(start, ['vencidos', null, at - 15 * MINUTE], ['valem', null], from([done]), ['valem', null], ['marca'], ['vencidos', null, at + MINUTE], ['proximo', null, at]),
    [null, [['Prazo próximo', 'Pagar luz (27/12/2026 13:00)', 'tarefas', false]], 1, null, 0, 'm1', [], 0])
  // Adiada lá: avisa de novo, no prazo novo.
  const later = bill(at + 60 * MINUTE, { version: version(NOW + 1000, 'b') })
  assert.deepEqual((await reminders(start, from([later]), ['proximo', null, NOW])).at(-1), at + 45 * MINUTE)
  // O computador ainda não sabe do que mudou aqui.
  assert.deepEqual((await reminders(start, from([bill(0, { version: version(NOW - 5000, 'b') })]), ['proximo', null, NOW])).at(-1), at - 15 * MINUTE)
  // Criada lá.
  assert.deepEqual((await reminders([...choose([]), NOW], from([later]), ['proximo', null, NOW])).at(-1), at + 45 * MINUTE)
  // A página abre sem ter sincronizado: o que ela não conhece fica, e o computador conta tudo de novo.
  assert.deepEqual((await reminders(start, from([done]), start, ['proximo', null, NOW], ['marca'])).slice(-2), [0, ''])
  // Depois de sincronizar, vale a lista dela.
  const synced = [...choose([], { clock: version(NOW + 2000).slice(0, 18) }), NOW]
  assert.deepEqual((await reminders(start, from([later]), synced, ['proximo', null, NOW])).at(-1), 0)
})

test('desligado não guarda nenhuma tarefa e não pergunta por elas ao computador', async () => {
  const off = ['escolher', { on: false, items: [], fires: [] }, NOW]
  assert.deepEqual(await reminders([...choose([bill(NOW + 60 * MINUTE)]), NOW], off, ['marca'], ['computador', { mark: 'm', items: [bill(NOW + 60 * MINUTE)], fires: [] }, NOW], ['proximo', null, NOW], ['guardado']),
    [null, null, null, null, 0, false])
})

const on = (day, hour, minute = 0) => new Date(2026, 11, day, hour, minute).getTime()
const photo = (items, changes = {}) => ({ since: on(27, 0), clock: version(NOW).slice(0, 18), items, fires: [], ...changes })
const lesson = (at, changes = {}) => ({ id: 'e', version: '', kind: 'study', at, minutes: 50, title: 'Estudar Física', ...changes })
/** O que os widgets mostram, por Painel.java, em cada hora. */
const widgets = (items, told, ...hours) => prova('painel', [Array.isArray(items) ? photo(items) : items, told, ...hours])

test('o widget do dia mostra o que vem agora e muda sozinho com a hora', async () => {
  const items = [lesson(on(27, 19)), bill(on(27, 23, 59)), bill(on(27, 14), { id: 'b', title: 'Ligar' }), bill(on(25, 10), { id: 'c', title: 'Antiga' }), lesson(on(28, 8), { id: 'f' }), lesson(on(26, 8), { id: 'g' })]
  const [noon, passed, during, night, next] = await widgets(items, {}, NOW, on(27, 15), on(27, 19, 10), on(27, 21), on(28, 7))
  assert.deepEqual([noon.agora, noon.resumo, noon.linhas], ['A seguir, 14:00 | Ligar | tarefas', '3 para hoje, 1 atrasada', ['19:00 Estudar Física', 'Hoje Pagar luz', '25/12 Antiga !']])
  assert.equal(noon.proximo, on(27, 14))
  assert.deepEqual([passed.agora, passed.linhas], ['A seguir, 19:00, 50min | Estudar Física | cronograma', ['Hoje Pagar luz', '14:00 Ligar !', '25/12 Antiga !']])
  assert.deepEqual([during.agora, during.proximo], ['Agora, 19:00, 50min | Estudar Física | cronograma', on(27, 19, 50)])
  assert.deepEqual([night.agora, night.linhas[0]], ['Para hoje | Pagar luz | tarefas', '14:00 Ligar !'])
  // O dia virou: o estudo de ontem não se acumula, e as tarefas sim.
  assert.deepEqual([next.agora, next.resumo], ['A seguir, 08:00, 50min | Estudar Física | cronograma', '1 para hoje, 3 atrasadas'])
})

test('o widget do dia, sem nada para hoje, mostra o próximo ou convida a abrir', async () => {
  assert.equal((await widgets([lesson(on(28, 8))], {}, NOW))[0].agora, 'Amanhã, 08:00, 50min | Estudar Física | cronograma')
  assert.equal((await widgets([bill(on(30, 23, 59))], {}, NOW))[0].agora, 'Quarta | Pagar luz | tarefas')
  const [empty, forgotten] = await widgets([], {}, NOW, NOW + 20 * 24 * 60 * MINUTE)
  assert.deepEqual([empty.resumo, empty.agora, empty.proximo], ['Nada para hoje', '', on(28, 0)])
  assert.match(empty.frase, /^Nada com prazo/)
  assert.match(forgotten.frase, /^Faz tempo/)
  assert.match((await widgets({}, {}, NOW))[0].frase, /^Abra o Taskfy uma vez/)
})

test('o que o computador contou com o aplicativo fechado muda o widget', async () => {
  const at = on(27, 14)
  const see = async (...items) => (await widgets([bill(at)], { on: true, items }, NOW))[0]
  assert.equal((await see(bill(0, { version: version(NOW + 1000, 'b'), title: '' }))).agora, '')
  assert.equal((await see(bill(at + 60 * MINUTE, { version: version(NOW + 1000, 'b') }))).agora, 'A seguir, 15:00 | Pagar luz | tarefas')
  assert.equal((await see(bill(0, { version: version(NOW - 5000, 'b') }))).agora, 'A seguir, 14:00 | Pagar luz | tarefas')
  assert.deepEqual((await see(bill(at + MINUTE, { id: 'x', version: version(NOW + 1000, 'b'), title: 'Nova' }))).linhas, ['14:01 Nova'])
  // O que a página já sabia que saiu não volta.
  assert.deepEqual((await see(bill(at, { id: 'x', version: version(NOW - 5000, 'b') }), { id: 'focus', version: '', kind: 'focus', at, title: '' })).linhas, [])
})

test('o widget dos foguinhos põe na frente o que pode apagar e não insiste no que o computador já viu feito', async () => {
  const list = [{ title: 'Estudo', count: 12, today: 'done' }, { title: 'Física', count: 5, today: 'due' }, { title: 'Academia', count: 0, today: 'due' }]
  const fires = photo([], { fires: [{ day: '2026-12-27', list }, { day: '2026-12-28', list: [{ title: 'Estudo', count: 12, today: 'owed' }] }] })
  const [today, tomorrow, later] = await widgets(fires, {}, NOW, on(28, 9), on(29, 9))
  assert.deepEqual([today.fogos, tomorrow.fogos, later.fogos], [['Física 5 Falta hoje', 'Estudo 12 Feito hoje', 'Academia 0 Comece hoje'], ['Estudo 12 Falta compensar'], []])
  const waiting = [{ at: on(27, 20), title: 'Física: 5 dias seguidos', text: '' }]
  const told = async (reminders) => (await widgets(fires, { on: true, ...reminders }, NOW))[0].fogos
  assert.equal((await told({ marks: { pc: 'm' }, fires: waiting }))[0], 'Física 5 Falta hoje')
  assert.equal((await told({ marks: {}, fires: [] }))[0], 'Física 5 Falta hoje')
  assert.deepEqual(await told({ marks: { pc: 'm' }, fires: [] }), ['Estudo 12 Feito hoje', 'Física 5 Em dia', 'Academia 0 Comece hoje'])
})

test('o computador conta as tarefas ao celular com o aplicativo fechado', async () => {
  const app = phone()
  try {
    await app.say('falar', 0)
    await app.say('marca', '')
    const told = async () => JSON.parse((await until(async () => { const found = await app.say('falar', 1); return found.done.length && found })).done[0])
    const first = await told()
    const open = first.items.find((item) => item.at > 0 && item.kind === 'task')
    assert.equal(open.title, dados.find(open.id).title)
    assert.equal(open.version, dados.versionOf(open.id))
    await app.say('marca', first.mark)
    assert.deepEqual((await app.say('falar', 0)).done, [])
    await pc.run('phone', ['finish', open.title])
    const second = await told()
    assert.equal(second.items.find((item) => item.id === open.id).at, 0)
  } finally {
    app.stop()
  }
})

test('copiar e colar vai e volta, com foto, e uma senha não viaja sozinha', async () => {
  const app = phone()
  try {
    assert.match((await app.say('texto', 'Oi do celular')).answer, /^ERRO Ligue Copiar e colar/)
    await pc.run('phone', ['turn', 'phone.clip', true])
    await app.say('falar', 0)
    assert.equal((await app.say('texto', 'https://example.com/a')).answer, '')
    assert.equal((await pc.run('phone', ['copied'])).text, 'https://example.com/a')
    await pc.run('phone', ['copy', 'Senha9!forte'])
    await pc.run('phone', ['copy', 'Rua das Flores, 10'])
    await new Promise((resolve) => { setTimeout(resolve, 500) })
    assert.deepEqual(kinds((await app.say('falar', 5)).done), [['clip', 'Rua das Flores, 10']])
    await pc.run('phone', ['copy', 'Senha9!forte'])
    await new Promise((resolve) => { setTimeout(resolve, 500) })
    assert.deepEqual((await app.say('falar', 0)).done, [])
    await pc.run('phone', ['paint'])
    const { done } = await app.say('falar', 5)
    assert.equal(JSON.parse(done[0]).type, 'image/png')
    assert.ok(JSON.parse(done[0]).size > 50)
    const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='
    assert.equal((await app.say('imagem', png)).answer, '')
    assert.equal((await pc.run('phone', ['copied'])).width, 1)
  } finally {
    app.stop()
  }
})

test('a ligação usa a senha e o endereço que valem, e para quando o PC recusa', async () => {
  const good = phone({ tokens: ['x'.repeat(43), ...peer.tokens], addresses: ['127.0.0.2', '127.0.0.1'] })
  const bad = phone({ tokens: ['x'.repeat(43)] })
  try {
    assert.equal((await good.say('falar', 0)).answer, '')
    assert.match((await bad.say('falar', 0)).answer, /^ERRO /)
  } finally {
    good.stop()
    bad.stop()
  }
})

test('tira o PDF de dentro do ZIP e deixa os outros arquivos como estão', async () => {
  const file = path.join(folder, 'livro.part')
  fs.writeFileSync(file, await new JSZip().file('volume/a.PDF', '%PDF-ok').file('leia.txt', 'oi').generateAsync({ type: 'nodebuffer' }))
  assert.equal(await run('zip', file), '%PDF-ok')
  assert.equal(await run('zip', file), '%PDF-ok')
  fs.rmSync(file)
  assert.deepEqual(fs.readdirSync(folder), ['app'])
})

test('a volta do Spotify só aceita o estado certo e não para em um pedido quebrado', async () => {
  const child = spawn(java('java'), ['-cp', classes, 'app.taskfy.celular.Prova', 'volta', '0', 'segredo'])
  let output = ''
  const port = await new Promise((resolve) => child.stdout.on('data', (data) => { output += data; if (output.includes('\n')) resolve(output.split(/\r?\n/)[0]) }))
  const ended = new Promise((resolve) => child.on('exit', resolve))
  const open = (where) => fetch(`http://127.0.0.1:${port}${where}`)
  const broken = net.connect(port, '127.0.0.1')
  await new Promise((resolve) => broken.end('lixo\r\n\r\n', resolve))
  assert.equal((await open('/')).status, 404)
  assert.equal((await open('/callback?code=falso&state=errado')).status, 404)
  assert.equal((await open('/callback?code=%zz&state=segredo').catch(() => ({ status: 0 }))).status, 0)
  const good = await open('/callback?code=a%2Fb&state=segredo')
  assert.equal(good.status, 200)
  assert.match(await good.text(), /Pode voltar ao Taskfy/)
  await ended
  assert.match(output, /codigo a\/b$/)
})

test('reconhece a chamada por voz com as mesmas regras do PC', async () => {
  const file = path.resolve(root, '../tests/chamada.json')
  const cases = JSON.parse(fs.readFileSync(file, 'utf8'))
  const found = JSON.parse(await run('chamada', file))
  assert.deepEqual(found.calls, cases.calls.map((item) => item.call))
  assert.deepEqual(found.heard, cases.gates.map((item) => item.heard))
  // Tela acesa, apagada, economia, bateria fraca e na tomada com tudo contra.
  assert.deepEqual(found.rests, [
    '', '', '', 'Bateria fraca', '',
    '', 'Tela apagada', 'Economia de bateria ligada', 'Bateria fraca', '',
    'Só ouve carregando', 'Só ouve carregando', 'Economia de bateria ligada', 'Bateria fraca', '',
  ])
})

test('só guarda o detector da chamada quando o pacote é o esperado', async () => {
  const pack = async (names) => {
    const zip = new JSZip()
    for (const name of names) zip.file(name, name)
    const file = path.join(folder, `${randomBytes(4).toString('hex')}.zip`)
    fs.writeFileSync(file, await zip.generateAsync({ type: 'nodebuffer' }))
    return file
  }
  const target = path.join(folder, 'chamada')
  assert.equal(await run('modelo', await pack(['m/final.mdl', 'm/ivector/final.ie']), target), 'pronto')
  assert.deepEqual(fs.readdirSync(target).sort(), ['final.mdl', 'ivector'])
  assert.match(await run('modelo', await pack(['m/../../fora.txt', 'm/final.mdl']), target), /^ERRO/)
  assert.match(await run('modelo', await pack(['m/outro.txt']), path.join(folder, 'outra')), /^ERRO/)
  assert.equal(fs.existsSync(path.join(folder, 'fora.txt')), false)
  assert.equal(fs.existsSync(path.join(folder, 'chamada-novo')), false)
})
