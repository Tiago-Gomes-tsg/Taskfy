import assert from 'node:assert/strict'
import 'fake-indexeddb/auto'
import { test } from 'node:test'
import * as dados from '../src/dados.js'
import * as ligacao from '../src/ligacao.js'
import { startBridge } from './pc.js'

const peer = { id: 'a'.repeat(32), name: 'PC', fingerprint: 'f', tokens: ['t'], port: 5, addresses: ['10.0.0.2'], seen: 1 }

test('com um computador, o celular continua ligado sem a pessoa procurar a opção, e desligar tira as senhas do Android', async () => {
  const bridge = await startBridge()
  await dados.open('ligacao')
  try {
    await ligacao.tell()
    assert.equal(ligacao.on(), false)
    assert.deepEqual(bridge.linked(), { peers: [] })
    await dados.set('peers', [peer, { ...peer, id: 'b'.repeat(32), port: null }])
    await ligacao.tell()
    const { seen, ...sent } = peer
    assert.deepEqual(bridge.linked(), { device: dados.get('device'), keep: true, clip: false, ring: false, data: false, peers: [sent] })
    assert.equal(dados.get('linkAsked'), true)
    await ligacao.choose({ clip: true })
    assert.equal(bridge.linked().clip, true)
    await ligacao.choose({ keep: false })
    assert.equal(ligacao.on(), false)
    assert.deepEqual(bridge.linked(), { peers: [] })
    assert.equal(ligacao.choices().clip, true)
  } finally {
    bridge.stop()
  }
})

test('o que a versão anterior guardou sobre os avisos some, e o resto fica', async () => {
  await dados.set('link', { notices: true, clip: true, ring: false, apps: ['com.zap'] })
  assert.deepEqual(ligacao.choices(), { keep: true, clip: true, ring: false, data: false })
})
