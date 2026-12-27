import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { blocks } from '../src/blocos.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
let device
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc('--com-agente'), startBridge(), dados.open('agente')])
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  device = (await conexao.join({ addresses, port, code })).id
  await conexao.sync()
})
after(async () => {
  await conexao.sync()
  await pc.stop()
  bridge.stop()
})

const send = (data) => conexao.ask(device, 'POST', '/agente/mensagem', data)
const read = (thread, since) => conexao.ask(device, 'GET', `/agente/conversa/${thread}?desde=${since}`)

async function until(find) {
  for (let round = 0; round < 100; round += 1) {
    const found = await find()
    if (found) return found
    await new Promise((resolve) => setTimeout(resolve, 50))
  }
  throw new Error('Demorou demais.')
}

test('uma conversa começa no celular, pergunta antes de apagar e termina', async () => {
  const { engines, projects } = await conexao.ask(device, 'GET', '/agente')
  assert.deepEqual(engines.map((item) => item.key), ['claude'])
  const { thread } = await send({ project: projects[0].id, engine: 'claude', mode: 'ask', text: 'Apague as notas' })
  const first = await until(async () => { const answer = await read(thread, 0); return answer.asked.length && answer })
  assert.deepEqual(first.messages.map((item) => item.role), ['user', 'tool', 'agent'])
  assert.match(first.messages[1].detail, /Comprar pão/)
  assert.equal(first.thread.state, 'waiting')
  await assert.rejects(send({ thread, text: 'Outra' }), /ainda está trabalhando/)
  await conexao.ask(device, 'POST', '/agente/resposta', { thread, request: first.asked[0].id, option: 'allow' })
  const last = await until(async () => { const answer = await read(thread, first.next); return !answer.busy && answer })
  assert.match(last.messages.at(-1).text, /apaguei/)
  assert.ok(last.messages.length < 3)
  const { tokens, threads } = await conexao.ask(device, 'GET', '/agente')
  assert.equal(tokens, 1020)
  await conexao.ask(device, 'POST', `/agente/conversa/${thread}`, { title: 'Notas' })
  assert.equal((await conexao.ask(device, 'GET', '/agente')).threads[0].title, 'Notas')
  await conexao.ask(device, 'DELETE', `/agente/conversa/${threads[0].id}`)
  assert.deepEqual((await conexao.ask(device, 'GET', '/agente')).threads, [])
})

test('conversas leves, o Claude aberto antes e a reserva', async () => {
  const about = await conexao.ask(device, 'GET', '/agente')
  assert.equal(about.light, true)
  assert.deepEqual(await conexao.ask(device, 'POST', '/agente/preparar', { engine: 'claude', mode: 'ask', light: true }), {})
  const { thread } = await send({ engine: 'claude', mode: 'ask', light: true, text: 'Sem plano hoje' })
  const over = await until(async () => { const answer = await read(thread, 0); return !answer.busy && answer })
  assert.equal(over.reserve, 'Gemini')
  assert.equal((await conexao.ask(device, 'GET', '/agente')).threads.find((item) => item.id === thread).light, true)
  await conexao.ask(device, 'POST', `/agente/conversa/${thread}`, { light: false })
  assert.equal((await conexao.ask(device, 'GET', '/agente')).threads.find((item) => item.id === thread).light, false)
  const next = (await conexao.ask(device, 'POST', '/agente/reserva', { thread })).thread
  const taken = await until(async () => { const answer = await read(next, 0); return !answer.busy && answer })
  assert.equal(taken.messages[0].text, 'Sem plano hoje')
  assert.equal(taken.thread.engine, 'gemini')
  for (const one of [thread, next]) await conexao.ask(device, 'DELETE', `/agente/conversa/${one}`)
})

test('agentes, anexos, cópias e projetos pelo celular', async () => {
  const { id } = await conexao.ask(device, 'POST', '/agente/perfis', { title: 'Professor', instructions: 'Explique com perguntas.' })
  const about = await conexao.ask(device, 'GET', '/agente')
  assert.deepEqual(about.agents, [{ id, title: 'Professor' }])
  const { path } = await conexao.ask(device, 'POST', '/agente/anexo', { name: 'nota.txt', data: btoa('oi') })
  assert.match(path, /anexos.+nota\.txt$/)
  const { thread } = await send({ engine: 'claude', mode: 'ask', agent: id, text: 'Oi' })
  const first = await until(async () => { const answer = await read(thread, 0); return answer.asked.length && answer })
  assert.equal(first.thread.agent, id)
  await assert.rejects(conexao.ask(device, 'POST', `/agente/conversa/${thread}`, { agent: '' }), /Espere/)
  await conexao.ask(device, 'POST', '/agente/resposta', { thread, request: first.asked[0].id, option: 'deny' })
  await until(async () => !(await read(thread, 0)).busy)
  const copy = (await conexao.ask(device, 'POST', '/agente/copia', { thread })).thread
  await conexao.ask(device, 'POST', `/agente/conversa/${copy}`, { agent: '', project_id: about.projects[0].id })
  const moved = (await conexao.ask(device, 'GET', '/agente')).threads.find((item) => item.id === copy)
  assert.deepEqual([moved.agent, moved.project_id], ['', about.projects[0].id])
  const { sessions } = await conexao.ask(device, 'GET', '/agente/sessoes')
  const session = sessions.find((item) => item.title === 'Corrija o menu do site')
  const brought = (await conexao.ask(device, 'POST', '/agente/sessoes', { id: session.id })).thread
  const many = (await conexao.ask(device, 'POST', '/agente/sessoes', { ids: sessions.map((item) => item.id) })).threads
  assert.equal(many.length, sessions.length)
  assert.equal((await read(brought, 0)).messages.at(-1).text, 'Corrigi.')
  for (const one of [thread, copy, brought, ...many]) await conexao.ask(device, 'DELETE', `/agente/conversa/${one}`)
  await conexao.ask(device, 'DELETE', `/agente/perfis/${id}`)
  assert.deepEqual((await conexao.ask(device, 'GET', '/agente/perfis')).agents, [])
})

test('limites do plano, modos e servidores pelo celular', async () => {
  const about = await conexao.ask(device, 'GET', '/agente')
  assert.equal(about.mode, 'auto')
  assert.deepEqual(about.modes.map(([key]) => key), ['ask', 'edits', 'plan', 'auto'])
  assert.deepEqual(about.limits.map((limit) => [limit.kind, limit.percent]), [['five_hour', 91], ['seven_day', 12]])
  assert.match(about.limits[0].warning, /91% usado/)
  assert.equal(about.limits[1].warning, '')
  await assert.rejects(send({ engine: 'claude', mode: 'free', text: 'Oi' }), /próprio computador/)
  const names = async () => (await conexao.ask(device, 'GET', '/agente/mcp')).servers.map((server) => server.title).sort()
  assert.deepEqual(await names(), ['Gmail', 'github'])
  await conexao.ask(device, 'POST', '/agente/mcp', { name: 'notas', address: 'https://notas.example/mcp' })
  assert.deepEqual(await names(), ['Gmail', 'github', 'notas'])
  await conexao.ask(device, 'DELETE', '/agente/mcp/notas')
  assert.deepEqual(await names(), ['Gmail', 'github'])
})

test('um plugin é encontrado, instalado e removido', async () => {
  const list = async () => (await conexao.ask(device, 'GET', '/agente/plugins')).installed.map((item) => item.name)
  const { found: [plugin] } = await conexao.ask(device, 'GET', '/agente/plugins?busca=fotos')
  await conexao.ask(device, 'POST', '/agente/plugins', { action: 'install', id: plugin.id })
  assert.deepEqual(await list(), ['notas', 'fotos'])
  await conexao.ask(device, 'POST', '/agente/plugins', { action: 'uninstall', id: plugin.id })
  assert.deepEqual(await list(), ['notas'])
})

test('vários plugins são instalados de uma vez, e um que falha não para os outros', async () => {
  const { offered, account } = await conexao.ask(device, 'GET', '/agente/plugins')
  assert.deepEqual(offered.map((item) => [item.name, item.owned]), [['fotos', false], ['sumido', false], ['humanizer', true]])
  assert.deepEqual(account.map((item) => item.name), ['humanizer'])
  const first = await conexao.ask(device, 'POST', '/agente/plugins/instalacao', { ids: ['c@loja', 'b@loja'] })
  assert.equal(first.active, true)
  const last = await until(async () => { const answer = await conexao.ask(device, 'GET', '/agente/plugins/instalacao'); return !answer.active && answer })
  assert.deepEqual(last.steps.map((step) => step.state), ['failed', 'done'])
  assert.match(last.steps[0].reason, /privado/)
  assert.deepEqual((await conexao.ask(device, 'DELETE', '/agente/plugins/instalacao')).steps, [])
  await conexao.ask(device, 'POST', '/agente/plugins', { action: 'uninstall', id: 'b@loja' })
})

test('a resposta do agente é dividida em blocos', () => {
  const kinds = (text) => blocks(text).map((block) => block.kind)
  assert.deepEqual(kinds('# Título\ntexto\n\n- um\n- dois\n\n1. três\n\n```js\n# não é título\n```\nfim'), ['heading', 'text', 'list', 'list', 'code', 'text'])
  assert.deepEqual(blocks('| a | b |\n|---|---|\n| 1 | 2 |')[0].rows, [['a', 'b'], ['1', '2']])
  assert.deepEqual(blocks('```\nsem fim')[0].text, 'sem fim')
  assert.deepEqual(kinds('a | b\nnão é tabela'), ['text'])
})

test('a pessoa vê todos os campos do que vai permitir, e o foco pede licença', async () => {
  const { explain, levelOf } = await import('../src/agente/ferramentas.js')
  const text = explain('criar_tarefa', { descricao: 'a'.repeat(9000), texto: 'Pagar\nvalor: 1' })
  assert.match(text, /^texto: Pagar\n {4}valor: 1\n/)
  assert.match(text, /cortado, são 9000 letras/)
  assert.deepEqual(['ver', 'iniciar', 'encerrar'].map((acao) => levelOf('foco', { acao })), ['read', 'change', 'change'])
})
