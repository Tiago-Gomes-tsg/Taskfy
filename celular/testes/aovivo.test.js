// A tela de um computador ao vivo, contra um Taskfy de PC com uma tela de mentira.
import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as aovivo from '../src/aovivo.js'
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

async function watch() {
  const seen = { images: [], sounds: [], problems: [], ended: null }
  const live = await aovivo.open(device, {
    onImage: (header, body) => { seen.images.push({ header, body }) },
    onSound: (samples) => seen.sounds.push(samples),
    onProblem: (error) => seen.problems.push(error.message),
    onEnd: (error) => { seen.ended = error },
  })
  return { live, seen }
}

test('sem permissão no computador o celular não vê nada', async () => {
  await assert.rejects(watch(), (error) => error.status === 403 && /Tela remota/.test(error.message))
  assert.equal(await remote('open'), false)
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
  await live.clipboard('do celular')
  assert.equal(await remote('copied'), 'do celular')
  await remote('copy', 'do computador')
  assert.equal(await live.clipboard(), 'do computador')
  assert.deepEqual(seen.problems, [])

  await remote('stop')
  await until(() => seen.ended)
  assert.ok([403, 410].includes(seen.ended.status))
  await assert.rejects(watch(), /encerrou o acesso/)
  await remote('again')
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
