import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import { button, card, chips, confirm, empty, field, h, iconButton, input, row, sheet, textarea, warn } from '../tela.js'
import { formatMoment } from '../tempo.js'

export const [title, tab, parent] = ['Agente', 'mais', 'mais']
export const STATES = { waiting: 'Sua vez', busy: 'Trabalhando' }
export const actions = () => (computer() ? iconButton('Novo projeto', 'folder', () => editProject(computer().id)) : null)

// A última resposta de cada computador, para a lista aparecer na hora enquanto a nova não chega.
const known = new Map()
export const overview = (id) => known.get(id)
const computers = () => conexao.peers().filter((peer) => peer.port)

function computer() {
  const all = computers()
  return all.find((peer) => peer.id === dados.get('agent')) ?? all.find((peer) => conexao.isOnline(peer.id)) ?? all[0]
}

export async function load(id) {
  const answer = await conexao.ask(id, 'GET', '/agente')
  known.set(id, answer)
  return answer
}

export const number = (value) => value.toLocaleString('pt-BR')

export function render(place) {
  const chosen = computer()
  if (!chosen) {
    return void place.append(empty('agent', 'O agente trabalha no computador', 'Conecte um computador para conversar com o agente dele por aqui.',
      button('Conectar um computador', () => { location.hash = '#/aparelhos' }, { kind: 'primary' })))
  }
  if (computers().length > 1) {
    place.append(chips('Computador', computers().map((peer) => [peer.id, peer.name]), chosen.id, (id) => dados.set('agent', id)))
  }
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
      box.replaceChildren(empty('devices', `Agente de ${chosen.name}`, error.message, button('Tentar de novo', update)))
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
  if (!answer.engines.length) {
    return [empty('agent', 'Nenhuma IA conectada', `Em ${peer.name}, abra Agente, Conexões, e conecte uma IA.`)]
  }
  const start = (project) => () => { location.hash = `#/conversa/${peer.id}/nova${project ? `/${project}` : ''}` }
  const groups = [...answer.projects.map((project) => [project, answer.threads.filter((thread) => thread.project_id === project.id)]),
    [null, answer.threads.filter((thread) => !thread.project_id)]]
  return [
    button('Nova conversa', start(), { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100' }),
    ...groups.filter(([project, threads]) => project || threads.length).map(([project, threads]) => h('section', {},
      h('div', { class: 'grupo' }, h('h2', { class: 'secao' }, project?.name ?? 'Sem projeto'),
        project && iconButton(`Nova conversa em ${project.name}`, 'plus', start(project.id)),
        project && iconButton(`Opções de ${project.name}`, 'more', () => projectMenu(peer.id, project))),
      threads.length ? h('div', { class: 'lista' }, threads.map((thread) => row({
        name: 'agent', title: thread.title, detail: formatMoment(thread.updated_at),
        end: thread.state && h('span', { class: `selo ${thread.state}` }, STATES[thread.state]),
        onclick: () => { location.hash = `#/conversa/${peer.id}/${thread.id}` },
      }))) : h('p', { class: 'text-secondary' }, 'Nenhuma conversa ainda.'))),
    h('h2', { class: 'secao' }, 'Este mês'),
    spending(answer),
    h('div', { class: 'lista' }, row({ name: 'list', title: 'Plugins e skills', detail: `Do Claude Code em ${peer.name}`, onclick: () => { location.hash = `#/plugins/${peer.id}` } })),
  ]
}

function spending({ tokens, limit }) {
  const percent = limit ? Math.min(100, Math.floor((tokens * 100) / limit)) : 0
  return card(h('p', { class: limit ? 'mb-2' : 'mb-0' }, limit ? `${number(tokens)} de ${number(limit)} tokens` : `${number(tokens)} tokens, sem limite definido`),
    limit > 0 && h('div', { class: 'barra', role: 'img', 'aria-label': `${percent}% do limite` }, h('div', { style: `width:${percent}%` })))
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
