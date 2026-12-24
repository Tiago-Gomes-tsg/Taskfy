import assert from 'node:assert/strict'
import 'fake-indexeddb/auto'
import { test } from 'node:test'
import * as dados from '../src/dados.js'
import * as ligacao from '../src/ligacao.js'
import { startBridge } from './pc.js'

test('bancos, senhas e códigos são reconhecidos, e os outros aplicativos não', () => {
  const app = (name, id = 'com.exemplo') => ({ id, name })
  for (const item of [app('Nubank', 'com.nu.production'), app('Itaú'), app('Banco do Brasil'), app('BB', 'br.com.bb.android.banco'), app('Google Authenticator'), app('Bitwarden'), app('Carteira do Google'), app('Mercado Pago'), app('gov.br')]) assert.ok(ligacao.isPrivate(item), item.name)
  for (const item of [app('WhatsApp', 'com.whatsapp'), app('Telegram'), app('Gmail', 'com.google.android.gm'), app('Instagram'), app('Discord'), app('YouTube')]) assert.ok(!ligacao.isPrivate(item), item.name)
  const order = ligacao.sortApps([app('Nubank', 'a'), app('Zap', 'b'), app('Agenda', 'c'), app('Rádio', 'd')], ['d'])
  assert.deepEqual(order.map((item) => item.name), ['Rádio', 'Agenda', 'Zap', 'Nubank'])
})

test('o Android só recebe os computadores com alguma parte ligada', async () => {
  const bridge = await startBridge()
  await dados.open('ligacao')
  try {
    const peer = { id: 'a'.repeat(32), name: 'PC', fingerprint: 'f', tokens: ['t'], port: 5, addresses: ['10.0.0.2'], seen: 1 }
    await dados.set('peers', [peer, { ...peer, id: 'b'.repeat(32), port: null }])
    assert.equal(ligacao.on(), false)
    await ligacao.tell()
    assert.deepEqual(bridge.linked(), { peers: [] })
    await ligacao.choose({ clip: true })
    const { seen, ...sent } = peer
    assert.deepEqual(bridge.linked(), { device: dados.get('device'), notices: false, clip: true, ring: false, apps: [], peers: [sent] })
    await ligacao.choose({ clip: false })
    assert.deepEqual(bridge.linked(), { peers: [] })
  } finally {
    bridge.stop()
  }
})
