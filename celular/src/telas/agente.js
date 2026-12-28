import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as ia from '../ia.js'
import { bigEye } from '../olho/olho.js'
import * as persona from '../persona.js'
import { button, card, chips, confirm, count, empty, field, h, icon, iconButton, input, row, select, sheet, textarea, toast, warn } from '../tela.js'
import { fold } from '../adicionar.js'
import { formatMoment } from '../tempo.js'

export const [title, tab, parent] = ['Agente', 'mais', 'mais']
export const STATES = { waiting: 'Sua vez', busy: 'Trabalhando' }
export const actions = () => (computer() !== PHONE ? iconButton('Novo projeto', 'folder', () => editProject(computer().id))
  : ia.ready() ? iconButton('Chave e limite', 'more', setup) : null)

// A última resposta de cada computador, para a lista aparecer na hora enquanto a nova não chega.
const known = new Map()
export const overview = (id) => known.get(id)
// O próprio celular também tem um agente, que não precisa do computador.
const PHONE = { id: 'aqui', name: 'Este celular' }
const computers = () => conexao.peers().filter((peer) => peer.port)

export function computer() {
  const all = [PHONE, ...computers()]
  return all.find((peer) => peer.id === dados.get('agent')) ?? computers().find((peer) => conexao.isOnline(peer.id))
    ?? (ia.ready() ? PHONE : computers()[0]) ?? PHONE
}

export async function load(id) {
  const answer = await conexao.ask(id, 'GET', '/agente')
  known.set(id, answer)
  persona.heard(answer.name)
  return answer
}

export const number = (value) => value.toLocaleString('pt-BR')

export function render(place) {
  const chosen = computer()
  const choose = async (id) => {
    await dados.set('agent', id)
    again()
  }
  if (computers().length) {
    place.append(chips('Onde o agente trabalha', [PHONE, ...computers()].map((peer) => [peer.id, peer.name]), chosen.id, choose))
  }
  if (chosen === PHONE && !ia.ready()) return void place.append(welcome())
  const box = h('div', {})
  place.append(box)
  let drawn = ''
  let waiting
  let open = true
  const draw = (answer) => {
    const text = JSON.stringify(answer)
    if (text === drawn) return
    drawn = text
    box.replaceChildren(...list(chosen, answer))
  }
  const update = async () => {
    clearTimeout(waiting)
    let next = 15_000
    try {
      const answer = await load(chosen.id)
      if (!open) return
      draw(answer)
      next = answer.threads.some((thread) => thread.state) ? 3000 : 15_000
    } catch (error) {
      if (!open) return
      drawn = ''
      // Com um código de erro, o computador respondeu e está ligado.
      const others = computers().filter((peer) => peer !== chosen && conexao.isOnline(peer.id))
      box.replaceChildren(empty('devices', `Agente de ${chosen.name}`, error.status ? error.message : `${error.message} O Claude do seu plano trabalha nele, então ele precisa estar ligado e com o Taskfy aberto. Suas conversas estão guardadas lá.`,
        h('div', { class: 'acoes' }, others.map((peer) => button(`Usar ${peer.name}`, () => choose(peer.id))), ia.ready() && button('Usar o agente deste celular', () => choose(PHONE.id)), button('Tentar de novo', update, { kind: 'primary' }))))
    }
    waiting = setTimeout(() => (document.hidden ? null : update()), next)
  }
  const seen = () => document.hidden || update()
  document.addEventListener('visibilitychange', seen)
  if (overview(chosen.id)) draw(overview(chosen.id))
  else box.append(h('p', { class: 'vazio', role: 'status' }, `Falando com ${chosen.name}…`))
  update()
  return () => {
    open = false
    clearTimeout(waiting)
    document.removeEventListener('visibilitychange', seen)
  }
}

function list(peer, answer) {
  if (!answer.engines.length && peer !== PHONE) {
    return [empty('agent', 'Nenhuma IA conectada', `Em ${peer.name}, abra Agente, Conexões, e conecte uma IA.`)]
  }
  const start = (project) => () => { location.hash = `#/conversa/${peer.id}/nova${project ? `/${project}` : ''}` }
  const search = input({ type: 'search', placeholder: 'Buscar conversa', 'aria-label': 'Buscar conversa', value: searched })
  const threads = h('div', {})
  const fill = () => {
    searched = search.value
    const focused = document.activeElement?.dataset?.grupo
    threads.replaceChildren(...conversations(peer, answer, start, fill))
    if (focused) [...threads.querySelectorAll('[data-grupo]')].find((item) => item.dataset.grupo === focused)?.focus()
  }
  search.addEventListener('input', fill)
  fill()
  const tool = (name, title, detail, onclick) => row({ name, title, detail, onclick })
  return [
    button('Nova conversa', start(), { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100' }),
    answer.threads.length > 5 && h('div', { class: 'mt-3' }, search),
    threads,
    h('h2', { class: 'secao' }, 'Este mês'),
    answer.limits?.length > 0 && planLimits(answer.limits),
    spending(answer, peer === PHONE),
    answer.local?.places.length > 1 && modelPlace(peer, answer.local),
    peer !== PHONE && h('div', { class: 'lista' },
      answer.agents && tool('profile', 'Seus agentes', answer.agents.map((agent) => agent.title).join(', ') || 'Crie um para cada tipo de trabalho', () => { location.hash = `#/agentes/${peer.id}` }),
      answer.agents && tool('download', 'Trazer conversas', `Do Claude Code em ${peer.name}`, () => bring(peer)),
      tool('list', 'Plugins e skills', `Do Claude Code em ${peer.name}`, () => { location.hash = `#/plugins/${peer.id}` }),
      answer.mode && tool('globe', 'Servidores MCP', 'Serviços que o Claude pode usar', () => { location.hash = `#/servidores/${peer.id}` })),
  ].filter(Boolean)
}

// Fica fora da tela porque a lista é refeita quando chega uma resposta do computador.
let searched = ''
// Quantas conversas de um projeto aparecem de início, e os projetos que mostram todas. No PC é LISTED.
const LISTED = 6
const whole = new Set()

function conversations(peer, answer, start, redraw) {
  const words = fold(searched).split(/\s+/).filter(Boolean)
  const matches = (thread, project) => words.every((word) => fold(`${thread.title} ${project?.name ?? ''}`).includes(word))
  const groups = [...answer.projects.map((project) => [project, answer.threads.filter((thread) => thread.project_id === project.id && matches(thread, project))]),
    [null, answer.threads.filter((thread) => !thread.project_id && matches(thread))]]
    .filter(([project, threads]) => threads.length || (!words.length && (project || peer === PHONE)))
  if (!groups.length && words.length) return [h('p', { class: 'vazio' }, 'Nenhuma conversa encontrada.')]
  groups.sort(([first, one], [second, other]) => (other[0]?.updated_at ?? second.created_at ?? '').localeCompare(one[0]?.updated_at ?? first.created_at ?? ''))
  const latest = answer.threads[0]?.id
  const keyOf = (project) => `${peer.id}/${project?.id ?? 0}`
  // Até a pessoa escolher, só o projeto usado por último fica aberto. No PC é _is_open, em agent_page.py.
  const isOpen = (project) => words.length > 0 || groups.length === 1 || (dados.get('agentGroups')?.[keyOf(project)] ?? project === groups[0][0])
  const keep = (projects, open) => dados.set('agentGroups', { ...dados.get('agentGroups'), ...Object.fromEntries(projects.map((project) => [keyOf(project), open])) })
  const turn = async (projects, open) => {
    await keep(projects, open)
    redraw()
  }
  const line = (thread, project) => row({
    name: 'agent', title: thread.title, detail: `${thread.id === latest ? 'Mais recente · ' : ''}${formatMoment(thread.updated_at)}`,
    end: thread.state && h('span', { class: `selo ${thread.state}` }, STATES[thread.state]),
    onclick: () => {
      keep([project], true)
      location.hash = `#/conversa/${peer.id}/${thread.id}`
    },
  })
  const all = groups.map(([project]) => project)
  const some = all.some(isOpen)
  return [groups.length > 1 && !words.length && h('div', { class: 'acoes mt-3' }, button(some ? 'Recolher tudo' : 'Abrir tudo', () => turn(all, !some), { icon: some ? 'up' : 'down' })),
    ...groups.map(([project, threads]) => {
      const name = project?.name ?? (peer === PHONE ? 'Conversas neste celular' : 'Sem projeto')
      const open = isOpen(project)
      const shown = words.length || whole.has(keyOf(project)) || threads.length <= LISTED + 1 ? threads : threads.slice(0, LISTED)
      const state = !open && ['waiting', 'busy'].find((key) => threads.some((thread) => thread.state === key))
      const about = threads.length ? count(threads.length, 'conversa', 'conversas') : 'Nenhuma conversa ainda'
      const texts = h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, name),
        h('span', { class: 'linha-detalhe' }, open || !threads.length ? about : `${about} · ${formatMoment(threads[0].updated_at)}`))
      const fixed = words.length > 0 || groups.length === 1
      return h('section', {},
        h('div', { class: 'grupo' },
          h('h2', { class: 'dobra' }, fixed ? h('span', { class: 'linha' }, texts) : h('button', { type: 'button', class: 'linha', 'aria-expanded': String(open), 'data-grupo': keyOf(project), onclick: () => turn([project], !open) },
            icon(open ? 'down' : 'right'), texts, state && h('span', { class: `selo ${state}` }, STATES[state]))),
          project && iconButton(`Nova conversa em ${name}`, 'plus', start(project.id)),
          project && iconButton(`Opções de ${name}`, 'more', () => projectMenu(peer.id, project))),
        open && threads.length > 0 && h('div', { class: 'lista' }, shown.map((thread) => line(thread, project))),
        open && shown.length < threads.length && button(`Mostrar mais ${threads.length - shown.length}`, () => { whole.add(keyOf(project)); redraw() }, { icon: 'down', class: 'btn btn-secondary w-100 mt-2' }))
    })].filter(Boolean)
}

async function bring(peer) {
  toast('Procurando conversas no computador…')
  const { sessions } = await conexao.ask(peer.id, 'GET', '/agente/sessoes')
  if (!sessions.length) return toast('Não há conversas do Claude Code fora do Taskfy.')
  const wanted = new Set()
  const search = input({ type: 'search', placeholder: 'Buscar', 'aria-label': 'Buscar conversa para trazer' })
  const all = h('input', { type: 'checkbox', class: 'form-check-input' })
  const items = h('div', {})
  const found = () => {
    const words = fold(search.value).split(/\s+/).filter(Boolean)
    return sessions.filter((session) => words.every((word) => fold(`${session.title} ${session.folder}`).includes(word)))
  }
  const say = () => {
    all.checked = found().length > 0 && found().every((session) => wanted.has(session.id))
    take.textContent = wanted.size > 1 ? `Trazer ${wanted.size}` : 'Trazer'
    take.disabled = !wanted.size
  }
  const fill = () => {
    items.replaceChildren(...found().map((session) => {
      const check = h('input', { type: 'checkbox', class: 'form-check-input', checked: wanted.has(session.id) })
      check.addEventListener('change', () => { wanted[check.checked ? 'add' : 'delete'](session.id); say() })
      return h('label', { class: 'escolha' }, check, h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, session.title),
        h('span', { class: 'linha-detalhe' }, [formatMoment(session.updated_at), session.folder.split(/[\\/]/).pop()].filter(Boolean).join(' · '))))
    }))
    if (!items.childElementCount) items.append(h('p', { class: 'vazio' }, 'Nenhuma conversa encontrada.'))
    say()
  }
  all.addEventListener('change', () => { found().forEach((session) => wanted[all.checked ? 'add' : 'delete'](session.id)); fill() })
  search.addEventListener('input', fill)
  const take = button('Trazer', async () => {
    const ids = sessions.map((session) => session.id).filter((id) => wanted.has(id))
    panel.close()
    toast(ids.length > 1 ? `Trazendo ${ids.length} conversas…` : 'Trazendo a conversa…')
    try {
      // Um computador ainda sem atualizar só sabe trazer uma.
      const { thread, threads = [thread] } = await conexao.ask(peer.id, 'POST', '/agente/sessoes', { id: ids[0], ids })
      await load(peer.id)
      if (threads.length === 1) location.hash = `#/conversa/${peer.id}/${thread}`
      else {
        toast(count(threads.length, 'conversa trazida.', 'conversas trazidas.'))
        again()
      }
    } catch (error) { warn(error.message) }
  }, { kind: 'primary', class: 'btn btn-primary w-100' })
  fill()
  const panel = sheet('Trazer conversas',
    h('p', {}, 'Feitas no terminal ou no aplicativo do Claude do computador. O Taskfy continua em cópias, e as originais ficam como estão.'),
    search, h('label', { class: 'escolha' }, all, 'Selecionar todas'), items, h('div', { class: 'acoes' }, take))
}

/** Quanto do plano do Claude já foi usado, como o computador leu do Claude Code. */
const planLimits = (limits) => card(h('h3', { class: 'h6' }, 'Limites do seu plano do Claude'), limits.map((limit) => h('div', { class: 'mb-2' },
  h('p', { class: 'mb-1' }, `${limit.name}: ${limit.state === 'over' ? 'acabou' : `${Math.round(limit.percent)}% usado`}.`,
    limit.resets_at && h('span', { class: 'text-secondary' }, ` Renova ${formatMoment(limit.resets_at)}.`)),
  h('div', { class: 'barra', role: 'img', 'aria-label': `${Math.round(limit.percent)}% usado` }, h('div', { style: `width:${Math.min(100, limit.percent)}%` })))))

/** Em qual computador o modelo gratuito responde. A escolha fica no computador da conversa. */
function modelPlace(peer, { chosen, places }) {
  const nameOf = (place) => (place.id === 'aqui' ? peer.name : place.name)
  const choice = select([['', 'Automático: o mais potente'], ...places.map((place) => [place.id, nameOf(place)])], chosen)
  choice.addEventListener('change', async () => {
    try {
      const local = await conexao.ask(peer.id, 'POST', '/agente/modelo', { place: choice.value })
      known.set(peer.id, { ...known.get(peer.id), local })
      toast('Escolha guardada.')
    } catch (error) {
      choice.value = chosen
      warn(error.message)
    }
  })
  return card(h('h3', { class: 'h6' }, 'Modelo do PC'), field('Quem responde', choice, 'Se o escolhido não puder responder, outro assume. A conversa mostra quem respondeu.'),
    places.map((place) => h('p', { class: 'mb-1 text-secondary' }, `${nameOf(place)}: ${place.text}.`)))
}

function spending({ tokens, limit }, dollars) {
  const percent = limit ? Math.min(100, Math.floor((tokens * 100) / limit)) : 0
  const say = dollars ? ia.money : (value) => `${number(value)} tokens`
  return card(h('p', { class: limit ? 'mb-2' : 'mb-0' }, `${dollars ? 'Cerca de ' : ''}${limit ? `${dollars ? ia.money(tokens) : number(tokens)} de ${say(limit)}` : `${say(tokens)}, sem limite definido`}`),
    limit > 0 && h('div', { class: 'barra', role: 'img', 'aria-label': `${percent}% do limite` }, h('div', { style: `width:${percent}%` })))
}

function welcome() {
  return h('div', {}, card(bigEye(), h('h2', {}, 'Use o Claude do seu plano'),
    h('p', {}, 'O Claude do plano mensal trabalha no seu computador, e você conversa com ele por aqui, sem chave e sem pagar por mensagem.'),
    computers().length ? h('p', {}, 'Escolha o computador no alto desta tela.')
      : button('Conectar o computador', () => { location.hash = '#/aparelhos' }, { kind: 'primary', icon: 'devices', class: 'btn btn-primary w-100' })),
  card(h('h2', {}, 'Ou use sem o computador'),
    h('p', {}, 'Eu também converso, pesquiso na internet e mexo nas suas tarefas, cadernos, cartões, treinos e arquivos direto deste celular.'),
    h('p', {}, 'Para isso, preciso de uma chave da Anthropic, a empresa que faz o Claude. O uso da chave é pago à parte, por mensagem, e você define o limite do mês.'),
    h('p', { class: 'text-secondary' }, 'O que você escrever, e o que eu precisar ler para responder, vai para a Anthropic.'),
    button('Cadastrar a chave', setup, { class: 'btn btn-secondary w-100' })))
}

export function setup() {
  const key = input({ type: 'password', autocomplete: 'off', autocapitalize: 'off', spellcheck: false, placeholder: ia.ready() ? 'Chave cadastrada' : 'sk-ant-…' })
  const model = select(ia.models, ia.model())
  const limit = input({ type: 'number', inputmode: 'decimal', min: 0, step: 'any', value: ia.limit() })
  const problem = h('p', { class: 'atrasada', role: 'alert' })
  const save = async () => {
    problem.textContent = ''
    try {
      if (key.value.trim() || !ia.ready()) await ia.connect(key.value)
    } catch (error) {
      problem.textContent = error.message
      return
    }
    await ia.configure({ model: model.value, limit: Math.max(0, Number(limit.value) || 0) })
    panel.close()
    toast(`${persona.name()} está pronta neste celular.`)
    again()
  }
  const forget = async () => {
    if (!(await confirm('Remover a chave?', 'Ela sai deste celular e o agente daqui para de funcionar. As conversas ficam. Para cancelar a chave de vez, apague-a também no site da Anthropic.', 'Remover'))) return
    await ia.disconnect()
    panel.close()
    again()
  }
  const panel = sheet('Chave e limite',
    h('p', {}, 'Crie a chave em ', h('a', { href: 'https://platform.claude.com/settings/keys', target: '_blank', rel: 'noopener noreferrer' }, 'platform.claude.com'), ' e cole aqui. Ela fica só neste celular.'),
    field('Chave da Anthropic', key), field('Modelo', model),
    field('Limite do mês, em dólares', limit, 'Ao chegar nele, o agente para e pergunta. O valor é calculado aqui e é aproximado. Zero tira o limite.'),
    problem, h('div', { class: 'acoes' }, ia.ready() && button('Remover a chave', forget, { kind: 'danger', icon: 'delete' }), button('Salvar', save, { kind: 'primary' })))
}

function projectMenu(id, project) {
  const remove = async () => {
    panel.close()
    if (!(await confirm('Excluir projeto?', `“${project.name}” e as conversas dele saem do Taskfy. A pasta e os arquivos ficam onde estão.`, 'Excluir'))) return
    try {
      await conexao.ask(id, 'DELETE', `/agente/projeto/${project.id}`)
      again()
    } catch (error) { warn(error.message) }
  }
  const panel = sheet(project.name, h('div', { class: 'acoes' },
    button('Editar', () => { panel.close(); editProject(id, project) }, { icon: 'edit' }),
    button('Excluir', remove, { kind: 'danger', icon: 'delete' })))
}

function editProject(id, project) {
  const name = input({ value: project?.name ?? '', maxlength: 80, required: true })
  const folder = input({ value: project?.folder ?? '', maxlength: 400, autocapitalize: 'off', placeholder: 'D:\\Projetos\\site' })
  const instructions = textarea({ value: project?.instructions ?? '', rows: 4 })
  const agents = overview(id)?.agents ?? []
  const agent = select([['', persona.name()], ...agents.map((item) => [item.id, item.title])], project?.agent)
  const problem = h('p', { class: 'atrasada', role: 'alert' })
  const save = async () => {
    if (!name.reportValidity()) return
    try {
      await conexao.ask(id, 'POST', '/agente/projeto', { id: project?.id, name: name.value, folder: folder.value, instructions: instructions.value, agent: agent.value })
    } catch (error) {
      problem.textContent = error.message
      return
    }
    panel.close()
    again()
  }
  const panel = sheet(project ? 'Editar projeto' : 'Novo projeto', field('Nome', name),
    field('Pasta', folder, 'O caminho de uma pasta que já existe no computador. Pode ficar vazio.'),
    field('Instruções', instructions, 'O que o agente deve saber em todas as conversas deste projeto.'),
    agents.length > 0 && field('Agente', agent),
    problem, button('Salvar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
}

const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))
