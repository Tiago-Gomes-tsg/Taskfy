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
import JSZip from 'jszip'
import { after, before, test } from 'node:test'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { startBridge, startPc } from './pc.js'

const java = (name) => (process.env.JAVA_HOME ? path.join(process.env.JAVA_HOME, 'bin', name) : name)
const root = path.resolve(import.meta.dirname, '..')
const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'taskfy-java-'))
const run = (...args) =>
  new Promise((resolve, reject) => {
    execFile(java('java'), ['-cp', folder, 'app.taskfy.celular.Prova', ...args.map(String)], { maxBuffer: 1e8 }, (error, output) => (error ? reject(error) : resolve(output)))
  })
let pc
let bridge
let peer
let song
before(async () => {
  const source = path.join(root, 'android/app/src/main/java/app/taskfy/celular')
  const files = ['Conexao', 'Fluxo', 'Baixar', 'Internet', 'Enviar', 'Volta'].map((name) => path.join(source, `${name}.java`))
  execFileSync(java('javac'), ['-encoding', 'UTF-8', '-nowarn', '-d', folder, ...files, path.join(root, 'testes/nativo/Prova.java')], { stdio: ['ignore', 'inherit', 'pipe'] })
  ;[pc, bridge] = await Promise.all([startPc('--com-dados'), startBridge(), dados.open('nativo')])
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
    assert.match(await run('site', `${home}/roda`, '', '', ''), /^ERRO O site desvia/)
    assert.match(await run('site', `${home}/arquivo`, '', '', ''), /^ERRO O endereço precisa/)
    assert.match(await run('site', `${home}/recusa`, '', '', ''), /^ERRO O site recusou/)
  } finally {
    for (const item of [server, other]) { item.closeAllConnections(); item.close() }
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
  const child = spawn(java('java'), ['-cp', folder, 'app.taskfy.celular.Prova', 'volta', '0', 'segredo'])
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
