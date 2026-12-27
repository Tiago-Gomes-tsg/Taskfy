// A tela de um computador ao vivo, contra um Taskfy de PC com uma tela de mentira.
import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as aovivo from '../src/aovivo.js'
import { keyFor, numberOf } from '../src/assinatura.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
let device
const remote = (...value) => pc.run('remote', value)
const until = async (check) => {
  for (let turn = 0; turn < 100; turn += 1) {
    const value = await check()
    if (value) return value
    await new Promise((resolve) => setTimeout(resolve, 50))
  }
  throw new Error('Demorou demais.')
}
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc('--com-agente'), startBridge(), dados.open('aovivo')])
  device = (await conexao.join(conexao.readInvitation((await pc.run('code')).text))).id
  await conexao.sync()
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

async function watch(more = {}) {
  const seen = { images: [], sounds: [], problems: [], ended: null, lost: 0, back: 0, asked: 0, copied: 0 }
  const live = await aovivo.open(device, {
    onImage: (header, body) => { seen.images.push({ header, body }) },
    onSound: (samples) => seen.sounds.push(samples),
    onProblem: (error) => seen.problems.push(error.message),
    onEnd: (error) => { seen.ended = error },
    onLost: () => { seen.lost += 1 },
    onBack: () => { seen.back += 1 },
    onAsk: () => { seen.asked += 1 },
    onCopied: () => { seen.copied += 1 },
    ...more,
  })
  return { live, seen }
}

test('sem permissão no computador o celular não vê nada', async () => {
  // O pedido aparece lá, e desistir aqui o encerra.
  let wanted = true
  const waiting = watch({ onAsk: () => { wanted = false }, wanted: () => wanted })
  await assert.rejects(waiting, /cancelado/)
  assert.equal(await remote('asking'), true)
  await remote('answer', '', false)
  await assert.rejects(watch(), (error) => error.status === 403 && /não aceitou/.test(error.message))
  assert.equal(await remote('open'), false)
  await remote('again')
})

test('com permissão para ver, as imagens chegam e nada é tocado', async () => {
  await remote('allow', 'watch')
  const { live, seen } = await watch()
  assert.deepEqual([live.control, live.screens.length], [false, 2])
  await until(() => seen.images.length > 4)
  const [first, ...others] = seen.images
  assert.deepEqual([first.header.width, first.header.height, first.header.parts.length], [1280, 720, 1])
  assert.deepEqual([...new Uint8Array(first.body, 0, 2)], [0xff, 0xd8])
  // Depois da primeira só vem o pedaço que mudou.
  assert.ok(others.some(({ body }) => body.byteLength > 0 && body.byteLength < first.body.byteLength / 2))
  live.touch({ do: 'click', button: 'left', x: 0.5, y: 0.5 })
  live.screen = 1
  await until(() => seen.images.at(-1).header.screen === 1)
  live.close()
  await until(async () => !(await remote('open')))
  assert.deepEqual([await remote('touched'), seen.ended], [[], null])
})

test('com permissão para controlar, o toque, o teclado, o som e o texto copiado funcionam', async () => {
  await remote('allow', 'control')
  const { live, seen } = await watch()
  live.touch({ do: 'move', x: 0.1, y: 0.1 }, { do: 'click', button: 'left', x: 0.5, y: 0.5, with: [] })
  live.touch({ do: 'text', text: 'olá' }, { do: 'key', key: 'Enter', with: [] })
  const touched = []
  await until(async () => touched.push(...await remote('touched')) && touched.some(([kind, code, up]) => kind === 'key' && code === 13 && up))
  assert.deepEqual(touched.filter(([kind, , up]) => kind === 'letter' && !up).map((item) => item[1]), ['o', 'l', 'á'])
  live.hear(true)
  await until(() => seen.sounds.length > 2)
  assert.deepEqual([...seen.sounds[0].slice(0, 2)], [1, 2])
  live.hear(false)
  await live.give({ text: 'do celular' })
  assert.equal(await remote('copied'), 'do celular')
  await remote('copy', 'do computador')
  assert.equal((await live.copied()).text, 'do computador')
  await until(() => seen.copied === 1)
  assert.deepEqual(seen.problems, [])

  // A conexão cai e volta sozinha, e só o botão Encerrar termina de verdade.
  await remote('fall')
  await until(() => seen.back === 1)
  await remote('touched')
  live.touch({ do: 'click', button: 'left', x: 0.5, y: 0.5, with: [] })
  await until(async () => (await remote('touched')).length)
  assert.deepEqual([seen.lost, seen.ended], [1, null])

  await remote('stop')
  await until(() => seen.ended)
  assert.ok([403, 410].includes(seen.ended.status))
  await assert.rejects(watch(), /encerrou o acesso/)
  await remote('again')
})

test('com o acesso completo, o que o celular faz vai assinado com a chave dele', async () => {
  const number = await remote('full', true)
  assert.equal(number, await numberOf((await keyFor(device)).point))
  await remote('touched')
  const { live } = await watch()
  const done = []
  // Sem ninguém tocar, o celular avisa que continua ali.
  await until(async () => done.push(...await remote('full_done')) && done.includes('look'))
  live.touch({ do: 'text', text: 'pão 😀' })
  await until(async () => done.push(...await remote('full_done')) && done.includes('text'))
  assert.deepEqual(await remote('touched'), [])
  live.close()
  await until(async () => !(await remote('open')))
  await remote('full', false)
})

test('nos dados móveis vêm menos imagens, menores, e o gasto é contado', async () => {
  const { live, seen } = await watch()
  await until(() => seen.images.length > 2)
  live.saving = true
  await until(() => seen.images.at(-1).header.width === 960)
  const [images, used] = [seen.images.length, live.used]
  await new Promise((resolve) => setTimeout(resolve, 1000))
  assert.ok(seen.images.length - images <= 7, `${seen.images.length - images} imagens em um segundo`)
  assert.ok(live.used > used && live.used >= seen.images.reduce((sum, { body }) => sum + body.byteLength, 0))
  live.saving = false
  await until(() => seen.images.at(-1).header.width >= 1280)
  live.close()
  await until(async () => !(await remote('open')))
})

test('quem não tem permissão pede, e aceitar uma vez não deixa para sempre', async () => {
  await remote('allow', '')
  const opening = watch()
  await until(() => remote('asking'))
  await remote('answer', 'control', false)
  const { live, seen } = await opening
  assert.equal(live.control, true)
  // Sair do aplicativo e voltar não pede de novo.
  live.close(true)
  await until(async () => !(await remote('open')))
  const again = await watch()
  assert.deepEqual([again.seen.asked, seen.ended], [0, null])
  again.live.close()
  await until(async () => !(await remote('open')))
  await assert.rejects(conexao.ask(device, 'POST', '/controle/ao-vivo/abrir', {}), /não tem permissão|não está liberado/)
  await remote('allow', 'control')
})

test('a qualidade acompanha a rede', () => {
  const pace = aovivo.createPace()
  pace.saw(20, 5000, 0)
  assert.equal(pace.kind, 'even')
  pace.saw(30, 90_000, 1)
  assert.equal(pace.kind, 'sharp')
  for (const now of [2, 3, 4]) pace.saw(400, 90_000, now)
  pace.saw(30, 90_000, 5000)
  assert.equal(pace.kind, 'even')
  pace.saw(30, 90_000, 40_000)
  assert.equal(pace.kind, 'sharp')
})

test('a tela do celular chega ao computador, que pode parar de ver', async () => {
  const jpeg = Buffer.from('/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/yQALCAABAAEBAREA/8wABgAQEAX/2gAIAQEAAD8A0s8g/9k=', 'base64')
  const [peer] = conexao.peers()
  const { request } = await import('node:https')
  const { headers } = await conexao.direct(device, '/controle/ao-vivo/abrir').then(async () => ({ headers: { Authorization: `Bearer ${peer.tokens[0]}`, 'X-Taskfy-Device': dados.get('device') } }))
  const show = (body) => new Promise((resolve, reject) => {
    const sent = request({ host: '127.0.0.1', port: peer.port, path: '/celular/tela', method: 'POST', rejectUnauthorized: false, headers: { ...headers, 'Content-Length': body.length } }, (reply) => {
      let text = ''
      reply.on('data', (piece) => { text += piece }).on('end', () => resolve(JSON.parse(text)))
    })
    sent.on('error', reject).end(body)
  })
  assert.deepEqual(await show(jpeg), { go: true })
  assert.deepEqual(await until(async () => { const shown = await remote('shown'); return shown.length && shown }), [[1, 1]])
  await remote('stop_phone')
  assert.deepEqual(await show(jpeg), { go: false })
  await show(Buffer.alloc(0))
})
