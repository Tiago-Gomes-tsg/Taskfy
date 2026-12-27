// Fala com o Claude direto deste celular, com a chave da própria pessoa. A chave fica só aqui e não é sincronizada.
import * as dados from './dados.js'
import { secret, setSecret } from './internet.js'

const API = 'https://api.anthropic.com/v1'
const KEY = 'claude'
// Dólares por milhão de tokens: entrada, saída, leitura do que já foi enviado. Conferido em dezembro de 2026.
const MODELS = {
  'claude-opus-5-6': ['Claude Opus 5.6, o mais capaz', 4, 20, 0.2],
  'claude-sonnet-5-6': ['Claude Sonnet 5.6, metade do preço', 2, 10, 0.1],
  'claude-haiku-5-5': ['Claude Haiku 5.5, o mais barato', 0.1, 0.5, 0.01],
}
const SEARCH_PRICE = 0.01
const DEFAULT_LIMIT = 5

export const models = Object.entries(MODELS).map(([key, [name]]) => [key, name])
export const ready = () => Boolean(secret(KEY))
export const model = () => (dados.get('ia', {}).model in MODELS ? dados.get('ia').model : models[0][0])
export const limit = () => dados.get('ia', {}).limit ?? DEFAULT_LIMIT
export const configure = (changes) => dados.set('ia', { ...dados.get('ia', {}), ...changes })
export const money = (value) => `US$ ${value.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

const month = () => new Date().toISOString().slice(0, 7)
/** O gasto calculado aqui. O valor cobrado é o que aparece na conta da Anthropic. */
export const spent = () => (dados.get('ia-gasto')?.month === month() ? dados.get('ia-gasto').dollars : 0)

async function charge(name, usage) {
  const [, input, output, cached] = MODELS[name]
  const long = name === 'claude-haiku-5-5' && usage.input_tokens + (usage.cache_read_input_tokens ?? 0) + (usage.cache_creation_input_tokens ?? 0) > 100_000 ? 5 : 1
  const tokens = usage.input_tokens * input + (usage.cache_creation_input_tokens ?? 0) * input * 1.25 + (usage.cache_read_input_tokens ?? 0) * cached + usage.output_tokens * output
  const dollars = tokens * long / 1e6 + (usage.server_tool_use?.web_search_requests ?? 0) * SEARCH_PRICE
  await dados.set('ia-gasto', { month: month(), dollars: spent() + dollars })
}

const headers = (key) => ({
  'content-type': 'application/json', 'x-api-key': key, 'anthropic-version': '2026-10-21', 'anthropic-dangerous-direct-browser-access': 'true',
})

function problem(status, about) {
  const text = about?.error?.message ?? ''
  if (/credit balance/i.test(text)) return 'A sua conta da Anthropic está sem créditos. Compre em platform.claude.com, em Billing.'
  if (status === 401) return /CORS/.test(text) ? 'A sua organização na Anthropic não aceita pedidos feitos por um aplicativo.' : 'A Anthropic não aceitou a chave. Confira em Agente, Chave e limite.'
  if (status === 403) return 'Esta chave não tem permissão para usar o Claude.'
  if (status === 429) return 'O limite de uso da sua chave foi atingido. Tente de novo em um minuto.'
  if (status >= 500) return 'O Claude está ocupado agora. Tente de novo em instantes.'
  return `O Claude recusou o pedido (${status}). ${text.slice(0, 300)}`.trim()
}

async function send(path, key, options = {}) {
  let reply
  try {
    reply = await fetch(API + path, { headers: { ...headers(key), ...options.headers }, method: options.method, body: options.body, signal: options.signal })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error('Não consegui falar com o Claude. Confira a internet.', { cause: error })
  }
  if (!reply.ok) throw new Error(problem(reply.status, await reply.json().catch(() => null)))
  return reply
}

/** Confere a chave com um pedido que não é cobrado e a guarda. */
export async function connect(key) {
  key = key.trim()
  if (!/^sk-ant-[\w-]{20,}$/.test(key)) throw new Error('A chave começa com sk-ant- e tem que ser copiada inteira.')
  await send('/models?limit=1', key)
  await setSecret(KEY, key)
}
export const disconnect = () => setSecret(KEY, null)

/** Lê os eventos da resposta, que chega aos poucos. */
async function* events(body) {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let rest = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      const lines = (rest + decoder.decode(value, { stream: true })).split('\n')
      rest = lines.pop()
      for (const line of lines) if (line.startsWith('data:')) yield JSON.parse(line.slice(5))
    }
  } finally {
    reader.cancel().catch(() => {})
  }
}

function change(block, delta) {
  if (delta.type === 'text_delta') block.text += delta.text
  else if (delta.type === 'thinking_delta') block.thinking = (block.thinking ?? '') + delta.thinking
  else if (delta.type === 'signature_delta') block.signature = delta.signature
  else if (delta.type === 'citations_delta') (block.citations ??= []).push(delta.citation)
}

/**
 * Um pedido ao Claude. `tell` recebe o texto escrito até agora.
 * Devolve { content, stop }. Uma ferramenta com dados ilegíveis vem com `broken`, que quem chama tira antes de reenviar.
 */
export async function create({ model: name = model(), system, messages, tools, signal, tell = () => {} }) {
  const body = {
    model: name, max_tokens: 32_000, stream: true, system, messages, tools,
    thinking: { type: 'adaptive' }, output_config: { effort: 'medium' }, cache_control: { type: 'ephemeral' },
  }
  const extra = {}
  // Se uma proteção recusar por engano, outro modelo responde no mesmo pedido. O Haiku não tem isso.
  if (name !== 'claude-haiku-5-5') {
    body.fallbacks = 'default'
    extra['anthropic-beta'] = 'server-side-fallback-2026-07-01'
  }
  // Ferramentas que mudaram no meio da conversa.
  if (messages.some(({ role }) => role === 'system')) extra['anthropic-beta'] = [extra['anthropic-beta'], 'inline-tools-2026-09-15'].filter(Boolean).join(',')
  const reply = await send('/messages', secret(KEY), { method: 'POST', body: JSON.stringify(body), headers: extra, signal })
  const content = []
  const inputs = new Map()
  let usage = {}
  let stop = null
  let ended = false
  try {
    for await (const event of events(reply.body)) {
      if (event.type === 'error') throw new Error(event.error?.type === 'overloaded_error' ? problem(529) : problem(400, event))
      if (event.type === 'message_start') usage = event.message.usage
      else if (event.type === 'content_block_start') content[event.index] = event.content_block
      else if (event.type === 'content_block_delta') {
        if (event.delta.type === 'input_json_delta') inputs.set(event.index, (inputs.get(event.index) ?? '') + event.delta.partial_json)
        else change(content[event.index], event.delta)
        if (event.delta.type === 'text_delta') tell(textOf(content))
      } else if (event.type === 'message_delta') {
        stop = event.delta.stop_reason ?? stop
        usage = { ...usage, ...event.usage }
      } else if (event.type === 'message_stop') ended = true
    }
  } catch (error) {
    if (signal?.aborted || error.message.startsWith('O Claude')) throw error
    throw new Error('A conexão com o Claude caiu no meio da resposta. Tente de novo.', { cause: error })
  } finally {
    if (usage.input_tokens !== undefined) await charge(name, { output_tokens: 0, ...usage })
  }
  if (!ended) throw new Error('A conexão com o Claude caiu no meio da resposta. Tente de novo.')
  for (const [index, text] of inputs) {
    if (!text) continue
    try { content[index].input = JSON.parse(text) } catch { content[index].broken = text }
  }
  return { content: afterSwitch(content.filter(Boolean)), stop }
}

/** Quando outro modelo assumiu no meio, o pensamento e os pedidos do primeiro não podem ser reenviados. */
function afterSwitch(content) {
  const last = content.findLastIndex((block) => block.type === 'fallback')
  if (last < 0) return content
  const answered = new Set(content.slice(0, last).map((block) => block.tool_use_id).filter(Boolean))
  return content.filter((block, index) => index >= last || ['text', 'fallback'].includes(block.type) || block.tool_use_id || (block.type === 'server_tool_use' && answered.has(block.id)))
}

export const textOf = (content) => content.filter((block) => block?.type === 'text').map((block) => block.text).join('').trim()

/** Os sites citados, que precisam aparecer junto da resposta. */
export function sourcesOf(content) {
  const found = new Map()
  for (const block of content) {
    for (const { url, title } of block.citations ?? []) if (/^https?:/.test(url ?? '')) found.set(url, title || new URL(url).hostname)
  }
  return [...found]
}

/** Uma pergunta só, sem conversa. */
export async function answer(system, text) {
  const { content, stop } = await create({ system, messages: [{ role: 'user', content: text }] })
  if (stop === 'refusal') throw new Error('O Claude não quis responder a este pedido.')
  if (stop === 'max_tokens') throw new Error('A resposta ficou grande demais. Peça algo menor.')
  const said = textOf(content)
  if (!said) throw new Error('A IA não respondeu. Tente de novo.')
  return said
}
