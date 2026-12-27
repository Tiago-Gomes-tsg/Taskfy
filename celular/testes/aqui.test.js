import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { register } from 'node:module'
import { before, beforeEach, test } from 'node:test'

register(`data:text/javascript,${encodeURIComponent(`export async function load(url, context, next) {
  return url.endsWith('.json') ? next(url, { ...context, importAttributes: { type: 'json' } }) : next(url, context)
}`)}`)
const dados = await import('../src/dados.js')
const ia = await import('../src/ia.js')
const regras = await import('../src/regras.js')
const cadernos = await import('../src/cadernos.js')
const { ask } = await import('../src/agente/aqui.js')

// O Claude de mentira: cada resposta combinada vira os mesmos eventos que o verdadeiro manda.
let answers = []
let asked = []
const text = (value, citations) => ({ type: 'text', text: value, citations })
const call = (name, input, id = 'toolu_1') => ({ type: 'tool_use', id, name, input })

function stream(blocks, stop, { cutAt } = {}) {
  const events = [{ type: 'message_start', message: { usage: { input_tokens: 1000, output_tokens: 1 } } }]
  blocks.forEach((block, index) => {
    const inside = block.type === 'text' ? [{ type: 'text_delta', text: block.text.slice(0, 3) }, { type: 'text_delta', text: block.text.slice(3) }, ...(block.citations ?? []).map((citation) => ({ type: 'citations_delta', citation }))]
      : block.type === 'tool_use' ? [{ type: 'input_json_delta', partial_json: block.raw ?? JSON.stringify(block.input) }]
        : block.type === 'thinking' ? [{ type: 'signature_delta', signature: 'assinado' }] : []
    const { raw: _raw, citations: _citations, ...start } = block
    events.push({ type: 'content_block_start', index, content_block: { ...start, ...(block.type === 'text' && { text: '' }), ...(block.type === 'tool_use' && { input: {} }) } },
      ...inside.map((delta) => ({ type: 'content_block_delta', index, delta })), { type: 'content_block_stop', index })
  })
  events.push({ type: 'message_delta', delta: { stop_reason: stop }, usage: { output_tokens: 500 } }, { type: 'message_stop' })
  const bytes = new TextEncoder().encode(events.slice(0, cutAt).map((event) => `event: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`).join(''))
  // Pedaços de 7 bytes cortam palavras e letras com acento ao meio.
  return new Response(new ReadableStream({ start(out) { for (let at = 0; at < bytes.length; at += 7) out.enqueue(bytes.slice(at, at + 7)); out.close() } }))
}

before(() => dados.open('aqui'))
beforeEach(async () => {
  answers = []
  asked = []
  globalThis.fetch = async (url, options = {}) => {
    asked.push({ url, headers: options.headers, body: options.body && JSON.parse(options.body) })
    if (url.includes('/models')) return Response.json(options.headers['x-api-key'].includes('ruim') ? { error: { message: 'invalid x-api-key' } } : { data: [] }, { status: options.headers['x-api-key'].includes('ruim') ? 401 : 200 })
    const next = answers.shift()
    return typeof next === 'function' ? next(options) : next
  }
  await ia.connect(`sk-ant-${'a'.repeat(30)}`)
  await dados.set('ia-gasto', null)
  asked = []
})

const read = (id, since = 0) => ask('GET', `/agente/conversa/${id}?desde=${since}`)
async function until(id, find) {
  for (let round = 0; round < 200; round += 1) {
    const answer = await read(id)
    if (find(answer)) return answer
    await new Promise((resolve) => setTimeout(resolve, 5))
  }
  throw new Error('Demorou demais.')
}
const quiet = (answer) => !answer.busy
const start = async (message, mode = 'ask') => (await ask('POST', '/agente/mensagem', { text: message, mode })).thread
/** Toda ferramenta pedida tem resposta logo depois, senão o Claude recusa a conversa. */
function paired(messages) {
  messages.forEach((message, index) => {
    if (message.role !== 'assistant') return
    for (const { id } of message.content.filter((block) => block.type === 'tool_use')) {
      assert.ok(messages[index + 1]?.content.some((block) => block.tool_use_id === id), `sem resposta: ${id}`)
    }
  })
}

test('uma chave errada não é guardada', async () => {
  await ia.disconnect()
  await assert.rejects(ia.connect('abc'), /sk-ant-/)
  await assert.rejects(ia.connect(`sk-ant-ruim${'a'.repeat(30)}`), /não aceitou a chave/)
  assert.equal(ia.ready(), false)
  assert.deepEqual((await ask('GET', '/agente')).engines, [])
})

test('o agente cria uma tarefa e reenvia a conversa sem mudar nada', async () => {
  answers = [stream([{ type: 'thinking', thinking: '', signature: '' }, call('criar_tarefa', { texto: 'Comprar pão amanhã 9h' })], 'tool_use'), stream([text('Está anotado, às 9h.')], 'end_turn')]
  const id = await start('Lembra do pão')
  const { messages } = await until(id, quiet)
  assert.deepEqual(messages.map((item) => item.role), ['user', 'tool', 'agent'])
  assert.equal(messages[2].text, 'Está anotado, às 9h.')
  assert.equal(regras.tasks()[0].title, 'Comprar pão')
  const [first, second] = asked.map((item) => item.body)
  assert.deepEqual(second.messages.slice(0, first.messages.length), first.messages)
  assert.deepEqual([second.system, second.tools], [first.system, first.tools])
  assert.equal(second.messages[1].content[0].signature, 'assinado')
  paired(second.messages)
  assert.ok(!('temperature' in first))
  assert.equal(asked[0].headers['anthropic-version'], '2026-10-21')
  assert.ok(Math.abs(ia.spent() - 2 * (1000 * 4 + 500 * 20) / 1e6) < 1e-9)
})

test('uma conversa antiga recebe uma vez as ferramentas que mudaram', async () => {
  const { schemas } = await import('../src/agente/ferramentas.js')
  const say = async (thread, message) => { await ask('POST', '/agente/mensagem', { thread, text: message }); await until(thread, quiet) }
  answers = [stream([text('Oi!')], 'end_turn')]
  const id = await start('Oi')
  await until(id, quiet)
  const at = schemas.findIndex(({ name }) => name === 'montar_treino')
  const [before] = schemas.splice(at, 1, { ...schemas[at], description: 'Com campos novos.' })
  const [gone] = schemas.splice(0, 1)
  try {
    // Sem resposta, o aviso não pode ficar no meio: ele vai de novo no fim.
    answers = [new Response('{}', { status: 400 }), stream([text('Certo.')], 'end_turn'), stream([text('Sim.')], 'end_turn')]
    for (const message of ['Monte', 'De novo', 'E agora?']) await say(id, message)
    const [first, failed, second, third] = asked.map(({ body }) => body)
    assert.deepEqual(failed.messages.at(-1).content.map(({ type, tool }) => [type, tool.name ?? tool.definition.description]), [['tool_addition', 'Com campos novos.'], ['tool_removal', gone.name]])
    assert.deepEqual(second.messages.map(({ role }) => role), ['user', 'assistant', 'user', 'user', 'system'])
    assert.deepEqual(third.messages.slice(0, 5), second.messages)
    assert.deepEqual(third.messages.map(({ role }) => role).slice(5), ['assistant', 'user'])
    for (const body of [failed, second, third]) assert.deepEqual(body.tools, first.tools)
    assert.doesNotMatch(asked[0].headers['anthropic-beta'], /inline-tools/)
    assert.match(asked[3].headers['anthropic-beta'], /^server-side-fallback-[\d-]+,inline-tools-2026-09-15$/)
  } finally {
    schemas.unshift(gone)
    schemas[at] = before
  }
})

test('mudar e apagar esperam a pessoa, e um não é respeitado', async () => {
  const uid = await regras.newTask({ title: 'Importante' })
  answers = [stream([call('apagar_tarefa', { id: uid.slice(0, 8) })], 'tool_use'), stream([text('Deixei como estava.')], 'end_turn')]
  const id = await start('Apaga', 'free')
  const waiting = await until(id, (answer) => answer.asked.length)
  assert.match(waiting.asked[0].detail, /Importante/)
  assert.equal((await ask('GET', '/agente')).threads.find((item) => item.id === id).state, 'waiting')
  await assert.rejects(ask('POST', '/agente/mensagem', { thread: id, text: 'E aí?' }), /ainda está trabalhando/)
  await ask('POST', '/agente/resposta', { thread: id, request: 'toolu_1', option: 'deny' })
  await until(id, quiet)
  assert.equal(dados.find(uid).deleted_at, null)
  assert.equal(asked[1].body.messages.at(-1).content[0].is_error, true)

  answers = [stream([call('mudar_tarefa', { id: uid.slice(0, 8), titulo: 'Outro' })], 'tool_use'), stream([text('Mudei.')], 'end_turn')]
  const other = await start('Muda', 'free')
  await until(other, quiet)
  assert.equal(dados.find(uid).title, 'Outro')

  // Dinheiro sempre pergunta, mesmo com as mudanças liberadas.
  answers = [stream([call('lancar_dinheiro', { tipo: 'gasto', titulo: 'Padaria', valor: '10' })], 'tool_use'), stream([text('Certo.')], 'end_turn')]
  const money = await start('Lança', 'free')
  assert.match((await until(money, (answer) => answer.asked.length)).asked[0].detail, /Padaria/)
  assert.equal(dados.list('money_entry').length, 0)
  await ask('POST', '/agente/resposta', { thread: money, request: 'toolu_1', option: 'allow' })
  await until(money, quiet)
  assert.equal(dados.list('money_entry')[0].cents, -1000)
})

test('dados ruins de uma ferramenta voltam como erro e não executam nada', async () => {
  const before = regras.tasks().length
  answers = [
    stream([{ ...call('criar_tarefa', {}), raw: '{"texto": "Cort' }], 'tool_use'), stream([call('criar_tarefa', { texto: 5 })], 'tool_use'),
    stream([call('toString', {})], 'tool_use'), stream([call('criar_tarefa', { texto: 'Pela metade' })], 'max_tokens'),
  ]
  const id = await start('Cria')
  const { messages } = await until(id, quiet)
  assert.equal(messages.at(-1).role, 'error')
  assert.equal(regras.tasks().length, before)
  assert.match(asked[1].body.messages.at(-1).content[0].content, /INVALID_JSON/)
  answers = [stream([text('Certo.')], 'end_turn')]
  await ask('POST', '/agente/mensagem', { thread: id, text: 'Continue' })
  await until(id, quiet)
  paired(asked.at(-1).body.messages)
  assert.ok(!JSON.stringify(asked.at(-1).body.messages).includes('"broken"'))
})

test('parar durante um pedido encerra, e a conversa continua depois', async () => {
  const uid = await regras.newTask({ title: 'Fica' })
  answers = [stream([call('apagar_tarefa', { id: uid.slice(0, 8) })], 'tool_use')]
  const id = await start('Apaga')
  await until(id, (answer) => answer.asked.length)
  await ask('POST', '/agente/parar', { thread: id })
  const stopped = await until(id, quiet)
  assert.equal(stopped.messages.at(-1).text, 'Parado.')
  assert.equal(dados.find(uid).deleted_at, null)
  answers = [stream([text('Oi.')], 'end_turn')]
  await ask('POST', '/agente/mensagem', { thread: id, text: 'Oi' })
  await until(id, quiet)
  paired(asked.at(-1).body.messages)
  await ask('DELETE', `/agente/conversa/${id}`)
  await assert.rejects(read(id), /não existe mais/)
})

test('queda no meio, recusa e limite avisam a pessoa', async () => {
  answers = [stream([text('Resposta que cai')], 'end_turn', { cutAt: 3 })]
  assert.match((await until(await start('A'), quiet)).messages.at(-1).text, /caiu no meio/)
  answers = [stream([], 'refusal')]
  assert.match((await until(await start('B'), quiet)).messages.at(-1).text, /não quis responder/)
  answers = [() => { throw new TypeError('sem rede') }]
  assert.match((await until(await start('C'), quiet)).messages.at(-1).text, /Confira a internet/)
  await ia.configure({ limit: 0.001 })
  await assert.rejects(start('D'), /limite de gasto/)
  await ia.configure({ limit: 5 })
})

test('as fontes da internet aparecem com a resposta', async () => {
  answers = [stream([text('Hoje choveu.', [{ type: 'web_search_result_location', url: 'https://exemplo.com/a_(b)', title: 'Jornal [1]' }])], 'end_turn')]
  assert.match((await until(await start('Choveu?'), quiet)).messages.at(-1).text, /Fontes:\n\n- \[Jornal 1\]\(https:\/\/exemplo\.com\/a_%28b%29\)/)
})

test('a IA responde a um caderno citando os trechos', async () => {
  const notebook = await dados.save(null, 'notebook', { name: 'Bio' })
  await cadernos.addSource(notebook, 'Aula', 'text', [['A célula tem núcleo.', 'p. 1'], ['A mitocôndria produz energia.', 'p. 2']], 1)
  answers = [stream([text('Produz energia [1], e nada mais [9].')], 'end_turn')]
  await cadernos.askAi(notebook, 'O que a mitocôndria faz?')
  const [entry] = cadernos.entries(notebook)
  assert.equal(entry.kind, 'answer')
  assert.equal(entry.body, 'Produz energia [1], e nada mais .')
  assert.equal(entry.citations[0].place, 'p. 2')
})

test('a memória vai no começo de cada conversa, e notas são lidas, escritas e apagadas', async () => {
  answers = [stream([call('lembrar', { assunto: 'Gostos', resumo: 'Prefere respostas curtas', texto: 'Sempre.' })], 'tool_use'), stream([text('Guardei.')], 'end_turn')]
  await until(await start('Prefiro respostas curtas'), quiet)
  assert.doesNotMatch(asked[0].body.system, /- Gostos/)
  assert.equal(asked[1].body.system, asked[0].body.system)

  answers = [stream([call('escrever_nota', { nota: 'Ideias/App', texto: '# Um\na\n# Dois\nb' })], 'tool_use'), stream([call('ler_nota', { nota: 'App', secao: 'dois' })], 'tool_use'), stream([text('Pronto.')], 'end_turn')]
  await until(await start('Anota', 'free'), quiet)
  assert.match(asked[2].body.system, /- Gostos: Prefere respostas curtas/)
  assert.match(JSON.stringify(asked[4].body.messages.at(-1)), /# Dois\\\\nb|# Dois\\nb/)

  // Apagar sempre pergunta e diz qual nota é.
  answers = [stream([call('apagar_nota', { nota: 'App' })], 'tool_use'), stream([text('Certo.')], 'end_turn')]
  const id = await start('Apaga', 'free')
  assert.match((await until(id, (answer) => answer.asked.length)).asked[0].detail, /Ideias\/App\.md/)
  await ask('POST', '/agente/resposta', { thread: id, request: 'toolu_1', option: 'allow' })
  await until(id, quiet)
  assert.equal(dados.list('note').filter((note) => !note.deleted_at).length, 1)
})

test('o agente estuda com a pessoa: fontes e cartões', async () => {
  const { run } = await import('../src/agente/ferramentas.js')
  assert.match(await run('adicionar_ao_caderno', { caderno: 'Redes', titulo: 'Aula', texto: 'VPN é um túnel.' }), /Redes/)
  await run('criar_cartoes', { baralho: 'Redes', cartoes: [{ frente: 'O que é VPN?', verso: 'Um túnel' }] })
  const id = (await run('listar_cartoes', { baralho: 'redes', so_para_hoje: true })).split('.')[0]
  assert.match(await run('responder_cartao', { id, resultado: 'errei' }), /ainda hoje/)
  assert.match(await run('responder_cartao', { id, resultado: 'bom' }), /amanhã/)
  assert.equal(await run('listar_cartoes', { baralho: 'Redes', so_para_hoje: true }), 'Nenhum cartão.')
  await assert.rejects(run('responder_cartao', { id, resultado: 'toString' }))
})
