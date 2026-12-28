import * as conexao from '../conexao.js'
import { falar } from '../fala.js'
import { marcacao } from '../marcacao.js'
import * as estado from '../olho/estado.js'
import { bigEye } from '../olho/olho.js'
import { follow } from '../olho/seguir.js'
import * as persona from '../persona.js'
import { button, confirm, field, h, icon, iconButton, input, select, sheet, textarea, toast, warn } from '../tela.js'
import { load, overview } from './agente.js'

export const [tab, parent, full, still, compact] = ['mais', 'agente', true, true, true]
const thread = (device, id) => overview(device)?.threads.find((item) => String(item.id) === id)
export const title = (device, id) => (id === 'nova' ? 'Nova conversa' : thread(device, id)?.title ?? 'Conversa')
export const actions = (device, id) => id !== 'nova' && iconButton('Opções da conversa', 'more', () => menu(device, id))
// A conversa em que a última pergunta foi falada. A resposta dela também é.
let aloud = ''
const HERE = 'aqui'
// O pedido que outra tela deixou pronto para a próxima conversa. A pessoa confere e envia.
let prepared = ''
export const prepare = (text) => { prepared = text }
const goBack = () => { location.hash = '#/agente' }

export async function render(place, device, id, chosenProject, chosenAgent) {
  const project = chosenProject === '0' ? '' : chosenProject
  const about = overview(device) ?? await load(device)
  const fresh = id === 'nova'
  const messages = h('div', { class: 'conversa', role: 'log', 'aria-label': 'Conversa' })
  const writing = h('div', { class: 'fala agente', hidden: true })
  const asking = h('div', {})
  const status = h('p', { class: 'situacao', role: 'status' })
  const problem = h('p', { class: 'situacao atrasada', role: 'alert' })
  const text = textarea({ rows: 1, 'aria-label': 'Mensagem', placeholder: 'Mensagem' })
  if (id === 'nova') {
    text.value = prepared
    text.rows = prepared ? 5 : 1
    prepared = ''
  }
  const views = new Map()
  const limits = h('p', { class: 'situacao atrasada', role: 'status' })
  let next = 0
  let busy = false
  let asked = ''
  let waiting
  let running = null
  let open = true
  let hearing = ''
  let working = ''
  let last = null
  let known = false
  // Quem está lendo mais acima não é puxado de volta.
  const app = document.getElementById('app')
  const atEnd = () => app.scrollHeight - app.scrollTop - app.clientHeight < 80
  const toEnd = () => { app.scrollTop = app.scrollHeight }

  const engine = select(about.engines.map((item) => [item.key, item.name]), about.engine)
  const model = select([], '')
  const fillModels = () => {
    const models = about.engines.find((item) => item.key === engine.value)?.models ?? []
    const all = models.some(([value]) => value === 'default') ? models : [['', 'Modelo padrão'], ...models]
    model.replaceChildren(...all.map(([value, name]) => h('option', { value }, name)))
  }
  engine.addEventListener('change', fillModels)
  fillModels()
  const mode = select([], '')
  const fillModes = () => {
    const all = modesOf(about, engine.value)
    mode.replaceChildren(...all.map(([value, name]) => h('option', { value }, name)))
    mode.value = all.some(([value]) => value === about.mode) ? about.mode : 'ask'
  }
  engine.addEventListener('change', fillModes)
  fillModes()
  const weight = select(WEIGHTS, '')
  const own = about.projects.find((item) => String(item.id) === project)
  const agent = select(agentsOf(about), chosenAgent ?? own?.agent ?? '')
  const files = attachments(device)
  // Um computador ainda sem atualizar não conhece as conversas leves.
  const knowsLight = device !== HERE && typeof about.light === 'boolean'
  const weightField = field('Conversa', weight, WEIGHT_HINT)
  const fillWeight = () => {
    weightField.hidden = !knowsLight || engine.value !== 'claude'
    weight.value = about.light && !project && !agent.value ? 'light' : 'full'
  }
  engine.addEventListener('change', fillWeight)
  agent.addEventListener('change', fillWeight)
  fillWeight()
  // O Claude abre no computador enquanto a pessoa escreve. Nada é enviado a ele, e uma falha aqui não atrapalha.
  let preparing
  const prepareSoon = (content) => {
    if (!knowsLight) return
    clearTimeout(preparing)
    preparing = setTimeout(() => conexao.ask(device, 'POST', '/agente/preparar', content()).catch(() => {}), 400)
  }
  const choices = () => ({ project: project ? Number(project) : null, engine: engine.value, model: model.value, mode: mode.value, agent: agent.value,
    ...(knowsLight && engine.value === 'claude' ? { light: weight.value === 'light' } : {}) })
  if (fresh) {
    for (const item of [engine, agent, model, mode, weight]) item.addEventListener('change', () => prepareSoon(choices))
    prepareSoon(choices)
    const name = own?.name
    const heading = h('h2', { class: 'text-center' })
    const greet = () => { heading.textContent = agent.value ? `Conversa com ${agent.selectedOptions[0].text}` : `Sou a ${persona.name()}. O que vamos fazer?` }
    agent.addEventListener('change', greet)
    greet()
    messages.append(bigEye(), heading, h('p', { class: 'text-secondary' }, device === HERE
      ? 'Eu trabalho neste celular, com a sua chave, e peço a sua confirmação antes de apagar algo.'
      : `${name ? `Projeto ${name}. ` : ''}Eu trabalho no computador, e em Permissões você escolhe quando eu pergunto antes de agir.`),
      ...(device === HERE ? [] : [field('IA', engine)]), ...(about.agents?.length ? [field('Agente', agent)] : []), field('Modelo', model), field('Permissões', mode), ...(knowsLight ? [weightField] : []))
  }

  const sendButton = button('Enviar', () => send(), { kind: 'primary', class: 'btn btn-primary' })
  const stopButton = button('Parar', async () => {
    await conexao.ask(device, 'POST', '/agente/parar', { thread: Number(id) })
    await update()
  }, { icon: 'stop', hidden: true })
  const skills = iconButton('Skills e comandos', 'list', () => chooseSkill(device, thread(device, id)?.engine ?? engine.value, text), { hidden: device === HERE })
  const attach = iconButton('Anexar arquivos', 'upload', files.pick, { hidden: device === HERE || !about.agents })
  const engineNow = () => thread(device, id)?.engine ?? engine.value
  // Estas só conversam e obedecem a comandos: não leem arquivos nem têm skills.
  const fitButtons = () => {
    const simple = ['gemini', 'local'].includes(engineNow())
    skills.hidden = device === HERE || simple
    attach.hidden = device === HERE || !about.agents || simple
  }
  engine.addEventListener('change', fitButtons)
  fitButtons()
  const here = `#/conversa/${device}/${id}`
  const talk = falar({
    agent: engineNow,
    before: () => text.value.trim(),
    show: (content) => {
      text.value = content
      text.dispatchEvent(new Event('input'))
    },
    note: (content) => {
      hearing = content
      sendButton.hidden = busy || Boolean(content) // Um botão de enviar por vez.
      showStatus()
    },
    // Com algo já escrito, ou com o agente trabalhando, a pessoa decide quando enviar.
    done: (started) => (started || busy ? text.focus() : send(true)),
  })
  const reserve = h('div', { class: 'acoes', hidden: true })
  const foot = h('div', { class: 'escrever' }, problem, limits, reserve, asking, status, talk.meter, files.view, text, h('div', { class: 'botoes' }, skills, attach, h('span', {}), talk.button, stopButton, sendButton))
  let wrote = false
  text.addEventListener('input', () => {
    if (!fresh && !wrote && text.value) prepareSoon(() => ({ thread: Number(id) }))
    wrote = Boolean(text.value)
    text.style.height = 'auto'
    text.style.height = `${Math.min(160, text.scrollHeight + 2)}px`
  })

  async function send(spoken = false) {
    aloud = ''
    const typed = text.value.trim()
    const content = files.with(typed)
    if (!content) return text.focus()
    let over = false
    if (about.limit && (overview(device) ?? about).tokens >= about.limit) {
      over = await confirm('Limite do mês atingido', device === HERE ? 'O gasto deste mês chegou ao valor que você definiu. Enviar mesmo assim?' : 'Você já usou os tokens que definiu para este mês. Enviar mesmo assim?', 'Enviar')
      if (!over) return
    }
    const message = fresh
      ? choices()
      : { thread: Number(id) }
    const answer = await conexao.ask(device, 'POST', '/agente/mensagem', { ...message, text: content, over_limit: over })
    if (spoken) {
      aloud = String(answer.thread ?? id)
      last = null // O que já estava na tela não é a resposta.
    }
    if (text.value.trim() === typed) text.value = ''
    files.clear()
    text.style.height = ''
    if (fresh) {
      await load(device).catch(() => {})
      // O voltar vai para a lista, não para uma conversa nova vazia.
      if (open) location.replace(`#/conversa/${device}/${answer.thread}`)
      return
    }
    await update()
    toEnd()
  }

  function draw(message) {
    const view = messageView(message)
    if (views.has(message.id)) {
      const old = views.get(message.id)
      if (old.open) view.open = true
      old.replaceWith(view)
    } else {
      messages.append(view)
    }
    views.set(message.id, view)
    if (message.role !== 'tool') last = message
  }

  function show(answer) {
    const follow = atEnd()
    if (!next && answer.earlier) messages.append(h('p', { class: 'text-secondary' }, `As ${answer.earlier} mensagens anteriores estão no computador.`))
    answer.messages.forEach(draw)
    next = answer.next
    busy = answer.busy
    writing.hidden = !answer.writing
    if (answer.writing) writing.replaceChildren(...marcacao(answer.writing))
    const request = answer.asked[0]
    // O pedido inteiro é comparado: o que está na tela é sempre o que a resposta aceita.
    const now = request ? JSON.stringify(request) : ''
    if (now !== asked) {
      asked = now
      asking.replaceChildren(...(request ? [permission(request, reply)] : []))
      if (request && aloud === id) talk.say(`Preciso da sua confirmação na tela: ${request.title}`)
    }
    // O erro de uma conversa antiga não é novidade.
    const failed = known && answer.messages.some((item) => item.role === 'error')
    known = true
    estado.show(failed ? 'error' : !busy ? 'idle' : request ? 'waiting' : answer.writing ? 'speaking' : 'thinking', { agent: engineNow(), source: 'agent', where: here })
    working = !busy ? '' : request ? 'Esperando a sua resposta.' : answer.opening ? 'Abrindo…' : 'Trabalhando…'
    showStatus()
    showLimits()
    showReserve(busy ? '' : answer.reserve)
    stopButton.hidden = !busy
    sendButton.hidden = busy || Boolean(hearing)
    if (follow) toEnd()
    if (aloud === id && !busy && last && last.role !== 'user') {
      aloud = ''
      talk.say(last.role === 'agent' ? last.text : 'Não deu certo. O motivo está na tela.')
    }
  }

  /** Quando o Claude não pode responder, o computador diz quem pode assumir a pergunta. */
  function showReserve(name) {
    reserve.hidden = !name
    reserve.replaceChildren(...(name ? [button(`Usar ${name} nesta pergunta`, async () => {
      const answer = await conexao.ask(device, 'POST', '/agente/reserva', { thread: Number(id) })
      if (aloud === id) aloud = String(answer.thread)
      await load(device).catch(() => {})
      if (open) location.hash = `#/conversa/${device}/${answer.thread}`
    }, { icon: 'branch' })] : []))
  }

  function showLimits() {
    const engineUsed = thread(device, id)?.engine ?? engine.value
    const found = engineUsed === 'claude' ? (overview(device) ?? about).limits ?? [] : []
    limits.textContent = found.map((limit) => limit.warning).filter(Boolean).join(' ')
  }

  function showStatus() {
    status.textContent = hearing || working
  }

  async function reply(request, option, answers) {
    await conexao.ask(device, 'POST', '/agente/resposta', { thread: Number(id), request: request.id, option, answers })
    await update()
  }

  /** Uma consulta por vez. Quem chama durante uma espera por ela e por mais uma. */
  function update() {
    const before = running ?? Promise.resolve()
    const mine = before.then(ask)
    running = mine
    return mine.finally(() => { if (running === mine) running = null })
  }

  async function ask() {
    clearTimeout(waiting)
    if (!open) return
    try {
      const answer = await conexao.ask(device, 'GET', `/agente/conversa/${id}?desde=${next}`)
      if (!open) return
      problem.textContent = ''
      show(answer)
    } catch (error) {
      if (!open) return
      problem.textContent = error.message
    }
    if (!document.hidden) waiting = setTimeout(update, busy ? (device === HERE ? 300 : 1000) : 6000)
  }

  const seen = () => document.hidden || update()
  showLimits()
  place.classList.add('bate-papo')
  place.append(messages, writing, foot)
  if (!fresh) {
    document.addEventListener('visibilitychange', seen)
    status.textContent = 'Abrindo a conversa…'
    await update()
    setTimeout(toEnd)
  }
  return () => {
    open = false
    clearTimeout(preparing)
    talk.close()
    if (busy) follow(device, id, here)
    clearTimeout(waiting)
    document.removeEventListener('visibilitychange', seen)
  }
}

function messageView({ role, text, detail }) {
  if (role === 'user') return h('div', { class: 'fala voce' }, text)
  if (role === 'agent') return h('div', { class: 'fala agente' }, ...marcacao(text), detail && h('p', { class: 'text-secondary small mb-0' }, `Respondido por ${detail}`))
  if (role === 'tool') {
    return h('details', { class: 'passo' }, h('summary', {}, icon('right', 18), h('span', {}, text)), detail && h('pre', { tabindex: 0 }, detail))
  }
  return h('p', { class: 'fala erro' }, text)
}

function permission(request, reply) {
  const box = h('section', { class: 'pedido', 'aria-label': `${persona.name()} espera a sua resposta` }, h('h2', {}, request.title),
    request.detail && h('pre', { tabindex: 0 }, request.detail))
  if (!request.questions.length) {
    const main = request.options.find((option) => option.allow)
    const options = [...request.options].sort((a, b) => a.allow - b.allow)
    const buttons = options.map((option) => button(option.text, () => reply(request, option.id), { kind: option === main ? 'primary' : 'secondary' }))
    box.append(h('div', { class: 'acoes' }, buttons))
    // Um segundo toque, dado para o pedido de antes, não pode aceitar este.
    const allow = buttons.filter((_, index) => options[index].allow)
    allow.forEach((item) => { item.disabled = true })
    setTimeout(() => allow.forEach((item) => { item.disabled = false }), 700)
    return box
  }
  const fields = request.questions.map((question, index) => {
    const boxes = question.choices.map((choice) => {
      const check = h('input', { type: question.many ? 'checkbox' : 'radio', name: `pergunta-${index}`, class: 'form-check-input', value: choice })
      return [check, h('label', { class: 'escolha' }, check, choice)]
    })
    const other = input({ placeholder: 'Outra resposta', 'aria-label': `Outra resposta: ${question.text}` })
    // Escrever outra resposta desfaz a escolha única.
    if (!question.many) other.addEventListener('input', () => other.value && boxes.forEach(([check]) => { check.checked = false }))
    box.append(h('fieldset', {}, h('legend', {}, question.text), boxes.map(([, label]) => label), other))
    return () => [...boxes.filter(([check]) => check.checked).map(([check]) => check.value), other.value.trim()].filter(Boolean).join(', ')
  })
  const answer = () => {
    const answers = Object.fromEntries(request.questions.map((question, index) => [question.text, fields[index]()]))
    if (Object.values(answers).some((value) => !value)) return toast('Responda todas as perguntas.')
    return reply(request, 'allow', answers)
  }
  box.append(h('div', { class: 'acoes' }, button('Não responder', () => reply(request, 'deny')), button('Responder', answer, { kind: 'primary' })))
  return box
}

const WEIGHTS = [['light', 'Leve'], ['full', 'Completa']]
const WEIGHT_HINT = 'A leve responde mais rápido e gasta menos. A completa carrega as skills, os plugins e os servidores MCP do Claude Code.'
// O Livre só é ligado no computador, mas quem já está nele aparece e pode sair.
const modesOf = (about, engine, now) => {
  const own = about.engines.find((item) => item.key === engine)?.modes
  const found = about.modes.filter(([key]) => !own || own.includes(key))
  return now === 'free' ? [...found, ['free', 'Livre, sem perguntar']] : found
}
const agentsOf = (about) => [['', persona.name()], ...(about.agents ?? []).map((item) => [item.id, item.title])]

/** Arquivos do celular que vão com a próxima mensagem. Eles são guardados no computador, onde o agente lê. */
function attachments(device) {
  const LIMIT = 20 * 1024 * 1024
  let list = []
  const view = h('div', { class: 'anexos', hidden: true })
  const draw = () => {
    view.hidden = !list.length
    view.replaceChildren(...list.map((item) => button(item.name, () => { list = list.filter((other) => other !== item); draw() }, { icon: 'close', 'aria-label': `Tirar ${item.name}` })))
  }
  const read = (file) => new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result.split(',')[1] ?? '')
    reader.onerror = () => reject(new Error(`Não foi possível ler ${file.name}.`))
    reader.readAsDataURL(file)
  })
  const add = async (chosen) => {
    for (const file of chosen) {
      if (!file.size || file.size > LIMIT) { warn(`${file.name} precisa ter até 20 MB.`); continue }
      toast(`Enviando ${file.name}…`)
      try {
        const { path } = await conexao.ask(device, 'POST', '/agente/anexo', { name: file.name, data: await read(file) })
        list.push({ name: file.name, path })
      } catch (error) { warn(error.message) }
      draw()
    }
  }
  const pick = () => {
    const picker = h('input', { type: 'file', multiple: true, hidden: true, onchange: () => { picker.remove(); add([...picker.files]) } })
    document.body.append(picker)
    picker.click()
  }
  return {
    view, pick,
    clear: () => { list = []; draw() },
    with: (text) => (list.length ? `${text || 'Veja os arquivos.'}\n\nArquivos anexados:\n${list.map((item) => `- ${item.path}`).join('\n')}` : text),
  }
}

async function chooseSkill(device, engine, text) {
  const { commands } = await conexao.ask(device, 'GET', `/agente/skills/${engine}`)
  if (!commands.length) return toast('As skills aparecem aqui depois da primeira mensagem.')
  const search = input({ type: 'search', placeholder: 'Buscar', 'aria-label': 'Buscar skills' })
  const list = h('div', { class: 'lista' })
  const fill = () => {
    const words = search.value.toLowerCase().split(/\s+/)
    const found = commands.filter((item) => words.every((word) => `${item.name} ${item.description}`.toLowerCase().includes(word)))
    list.replaceChildren(...found.slice(0, 60).map((item) => h('button', { type: 'button', class: 'linha', onclick: () => {
      text.value = `/${item.name} ${text.value}`
      panel.close()
      text.focus()
    } }, h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, `/${item.name}`), h('span', { class: 'linha-detalhe duas' }, item.description)))))
    if (!found.length) list.append(h('p', { class: 'vazio' }, 'Nada encontrado.'))
  }
  search.addEventListener('input', fill)
  fill()
  const panel = sheet('Skills e comandos', h('div', { class: 'mb-3' }, search), list)
}

function menu(device, id) {
  const now = thread(device, id)
  if (!now) return toast('Esta conversa ainda não abriu.')
  const about = overview(device)
  const name = input({ value: now.title, maxlength: 120, required: true })
  const mode = select(modesOf(about, now.engine, now.mode), now.mode)
  const models = about.engines.find((item) => item.key === now.engine)?.models ?? []
  const model = select([...(models.some(([value]) => value === now.model) ? [] : [[now.model, now.model || 'Modelo padrão']]), ...models], now.model)
  const claude = now.engine === 'claude' && Boolean(about.agents)
  const weighs = claude && typeof now.light === 'boolean'
  const weight = select(WEIGHTS, now.light ? 'light' : 'full')
  const agents = agentsOf(about)
  const agent = select(agents.some(([key]) => key === (now.agent ?? '')) ? agents : [...agents, [now.agent, 'Agente removido']], now.agent)
  const project = select([['', 'Sem projeto'], ...about.projects.map((item) => [String(item.id), item.name])], String(now.project_id ?? ''))
  const branch = async () => {
    panel.close()
    toast('Copiando a conversa…')
    try {
      const copy = await conexao.ask(device, 'POST', '/agente/copia', { thread: Number(id) })
      await load(device)
      location.hash = `#/conversa/${device}/${copy.thread}`
      toast('Esta é a cópia. A outra conversa ficou como estava.')
    } catch (error) { warn(error.message) }
  }
  const save = async () => {
    if (!name.reportValidity()) return
    const wanted = { title: name.value.trim(), mode: mode.value, model: model.value }
    if (about.agents) wanted.project_id = project.value ? Number(project.value) : null
    if (claude) wanted.agent = agent.value
    if (weighs) wanted.light = weight.value === 'light'
    const changes = Object.fromEntries(Object.entries(wanted).filter(([key, value]) => value !== now[key]))
    if (Object.keys(changes).length) {
      await conexao.ask(device, 'POST', `/agente/conversa/${id}`, changes)
      await load(device)
      document.querySelector('.topo h1').textContent = title(device, id)
    }
    panel.close()
  }
  const remove = async () => {
    panel.close()
    if (!(await confirm('Excluir conversa?', `“${now.title}” sai do Taskfy. O que o agente já fez nos arquivos continua feito.`, 'Excluir'))) return
    try {
      await conexao.ask(device, 'DELETE', `/agente/conversa/${id}`)
      await load(device).catch(() => {})
      goBack()
    } catch (error) { warn(error.message) }
  }
  const panel = sheet('Opções da conversa', field('Nome', name), field('Modelo', model), field('Permissões', mode), weighs && field('Conversa', weight, WEIGHT_HINT),
    claude && agents.length > 1 && field('Agente', agent), about.agents && about.projects.length > 0 && field('Projeto', project),
    claude && button('Continuar em uma cópia', branch, { icon: 'copy', class: 'btn btn-secondary w-100 mb-3' }),
    h('div', { class: 'acoes' }, button('Excluir', remove, { kind: 'danger', icon: 'delete' }), button('Salvar', save, { kind: 'primary' })))
}
