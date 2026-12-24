import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as ia from '../ia.js'
import { bigEye } from '../olho/olho.js'
import * as persona from '../persona.js'
import { button, card, chips, confirm, empty, field, h, iconButton, input, row, select, sheet, textarea, toast, warn } from '../tela.js'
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

function computer() {
  const all = [PHONE, ...computers()]
  return all.find((peer) => peer.id === dados.get('agent')) ?? all.find((peer) => conexao.isOnline(peer.id)) ?? PHONE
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
      box.replaceChildren(empty('devices', `Agente de ${chosen.name}`, `${error.message} Suas conversas com ele voltam quando ele ligar.`,
        h('div', { class: 'acoes' }, button('Tentar de novo', update), button('Usar o agente deste celular', () => choose(PHONE.id), { kind: 'primary' }))))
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
  const groups = [...answer.projects.map((project) => [project, answer.threads.filter((thread) => thread.project_id === project.id)]),
    [null, answer.threads.filter((thread) => !thread.project_id)]]
  return [
    button('Nova conversa', start(), { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100' }),
    ...groups.filter(([project, threads]) => project || threads.length || peer === PHONE).map(([project, threads]) => h('section', {},
      h('div', { class: 'grupo' }, h('h2', { class: 'secao' }, project?.name ?? (peer === PHONE ? 'Conversas neste celular' : 'Sem projeto')),
        project && iconButton(`Nova conversa em ${project.name}`, 'plus', start(project.id)),
        project && iconButton(`Opções de ${project.name}`, 'more', () => projectMenu(peer.id, project))),
      threads.length ? h('div', { class: 'lista' }, threads.map((thread) => row({
        name: 'agent', title: thread.title, detail: formatMoment(thread.updated_at),
        end: thread.state && h('span', { class: `selo ${thread.state}` }, STATES[thread.state]),
        onclick: () => { location.hash = `#/conversa/${peer.id}/${thread.id}` },
      }))) : h('p', { class: 'text-secondary' }, 'Nenhuma conversa ainda.'))),
    h('h2', { class: 'secao' }, 'Este mês'),
    spending(answer, peer === PHONE),
    peer !== PHONE && h('div', { class: 'lista' }, row({ name: 'list', title: 'Plugins e skills', detail: `Do Claude Code em ${peer.name}`, onclick: () => { location.hash = `#/plugins/${peer.id}` } })),
  ].filter(Boolean)
}

function spending({ tokens, limit }, dollars) {
  const percent = limit ? Math.min(100, Math.floor((tokens * 100) / limit)) : 0
  const say = dollars ? ia.money : (value) => `${number(value)} tokens`
  return card(h('p', { class: limit ? 'mb-2' : 'mb-0' }, `${dollars ? 'Cerca de ' : ''}${limit ? `${dollars ? ia.money(tokens) : number(tokens)} de ${say(limit)}` : `${say(tokens)}, sem limite definido`}`),
    limit > 0 && h('div', { class: 'barra', role: 'img', 'aria-label': `${percent}% do limite` }, h('div', { style: `width:${percent}%` })))
}

function welcome() {
  return card(bigEye(), h('h2', {}, `Sou a ${persona.name()}, e não preciso do computador`),
    h('p', {}, 'Eu converso, pesquiso na internet e mexo nas suas tarefas, cadernos, cartões, treinos e arquivos direto deste celular.'),
    h('p', {}, 'Para isso, preciso de uma chave da Anthropic, a empresa que faz o Claude. O uso da chave é pago à parte, por mensagem, e você define o limite do mês.'),
    h('p', { class: 'text-secondary' }, 'O que você escrever, e o que eu precisar ler para responder, vai para a Anthropic.'),
    button('Cadastrar a chave', setup, { kind: 'primary', class: 'btn btn-primary w-100' }))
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
  const problem = h('p', { class: 'atrasada', role: 'alert' })
  const save = async () => {
    if (!name.reportValidity()) return
    try {
      await conexao.ask(id, 'POST', '/agente/projeto', { id: project?.id, name: name.value, folder: folder.value, instructions: instructions.value })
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
    problem, button('Salvar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
}

const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))
