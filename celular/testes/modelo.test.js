import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
let device
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc('--com-agente', '--com-modelo'), startBridge(), dados.open('modelo')])
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  device = (await conexao.join({ addresses, port, code })).id
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

test('o celular escolhe em qual computador o modelo responde', async () => {
  const { local } = await conexao.ask(device, 'GET', '/agente')
  assert.equal(local.chosen, '')
  assert.deepEqual(local.places.map((place) => [place.name, place.ready, place.text]), [
    ['PC de teste', true, 'Qwen3.5 2B, sem placa de vídeo'], ['Torre', true, 'Qwen3.5 9B, placa Placa Boa'],
  ])
  const strong = local.places[1].id
  assert.equal((await conexao.ask(device, 'POST', '/agente/modelo', { place: strong })).chosen, strong)
  assert.equal((await conexao.ask(device, 'GET', '/agente')).local.chosen, strong)
  await assert.rejects(conexao.ask(device, 'POST', '/agente/modelo', { place: 'outro' }), /não está mais/)
  assert.equal((await conexao.ask(device, 'POST', '/agente/modelo', { place: '' })).chosen, '')
})

test('a resposta diz de qual computador veio', async () => {
  const { thread } = await conexao.ask(device, 'POST', '/agente/mensagem', { engine: 'local', mode: 'ask', text: 'Oi' })
  const read = () => conexao.ask(device, 'GET', `/agente/conversa/${thread}?desde=0`)
  let answer = await read()
  for (let round = 0; round < 100 && !answer.asked.length; round += 1) answer = await read()
  await conexao.ask(device, 'POST', '/agente/resposta', { thread, request: answer.asked[0].id, option: 'deny' })
  for (let round = 0; round < 100 && answer.busy; round += 1) answer = await read()
  assert.equal(answer.messages.at(-1).detail, 'Torre · Qwen3.5 9B')
})
