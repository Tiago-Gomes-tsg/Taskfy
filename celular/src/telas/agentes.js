import * as conexao from '../conexao.js'
import { button, confirm, empty, field, h, iconButton, input, row, select, sheet, textarea, toast, warn } from '../tela.js'
import { load } from './agente.js'

export const [title, tab, parent] = ['Seus agentes', 'mais', 'agente']
export const actions = (device) => iconButton('Novo agente', 'plus', async () => edit(device, null, await read(device)))

const read = (device) => conexao.ask(device, 'GET', '/agente/perfis')
const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))

export async function render(place, device) {
  let answer
  try {
    answer = await read(device)
  } catch (error) {
    return void place.append(empty('agent', 'Os agentes não abriram', error.message, button('Tentar de novo', again)))
  }
  place.append(h('p', { class: 'text-secondary' }, 'Cada agente tem o próprio papel, modelo e permissões. Converse direto com um deles, ou peça na conversa que ele faça uma parte do trabalho.'))
  if (!answer.agents.length) {
    return void place.append(empty('agent', 'Nenhum agente criado', 'Crie, por exemplo, um professor que explica com perguntas, ou um revisor que só lê e aponta erros.',
      button('Criar agente', () => edit(device, null, answer), { kind: 'primary', icon: 'plus' })))
  }
  place.append(h('div', { class: 'lista' }, answer.agents.map((agent) => row({
    name: 'profile', title: agent.title, detail: agent.description, onclick: () => open(device, agent, answer),
  }))))
}

function open(device, agent, answer) {
  const remove = async () => {
    panel.close()
    if (!(await confirm(`Remover ${agent.title}?`, 'O Claude Code deixa de usar este agente. As conversas com ele ficam, e pedem outro agente para continuar.', 'Remover'))) return
    try {
      await conexao.ask(device, 'DELETE', `/agente/perfis/${agent.id}`)
      await load(device).catch(() => {})
      again()
    } catch (error) { warn(error.message) }
  }
  const panel = sheet(agent.title, agent.description && h('p', {}, agent.description), h('p', { class: 'text-secondary', style: 'white-space:pre-wrap' }, agent.instructions),
    h('div', { class: 'acoes' },
      button('Remover', remove, { kind: 'danger', icon: 'delete' }),
      button('Editar', () => { panel.close(); edit(device, agent, answer) }, { icon: 'edit' }),
      button('Conversar', () => { panel.close(); location.hash = `#/conversa/${device}/nova/0/${agent.id}` }, { kind: 'primary', icon: 'agent' })))
}

function edit(device, agent, { models, reading }) {
  const now = agent ?? { id: '', title: '', description: '', instructions: '', model: '', tools: '' }
  const keep = (options, value, text) => (options.some(([key]) => key === value) ? options : [...options, [value, text]])
  const name = input({ value: now.title, maxlength: 80, required: true, placeholder: 'Professor de História' })
  const when = input({ value: now.description, maxlength: 400 })
  const instructions = textarea({ value: now.instructions, rows: 6, maxlength: 20_000, required: true })
  const model = select(keep(models, now.model, now.model), now.model)
  const tools = select(keep([['', 'Tudo, pedindo confirmação'], [reading, 'Só ler arquivos e pesquisar na internet']], now.tools, 'Como está no arquivo do agente'), now.tools)
  const problem = h('p', { class: 'atrasada', role: 'alert' })
  const save = async () => {
    if (!name.reportValidity() || !instructions.reportValidity()) return
    try {
      await conexao.ask(device, 'POST', '/agente/perfis', { id: now.id, title: name.value, description: when.value, instructions: instructions.value, model: model.value, tools: tools.value })
    } catch (error) {
      problem.textContent = error.message
      return
    }
    panel.close()
    toast('Agente pronto.')
    await load(device).catch(() => {})
    again()
  }
  const panel = sheet(agent ? 'Editar agente' : 'Novo agente', field('Nome', name),
    field('Quando usar', when, 'Para o Claude saber quando chamar este agente em outra conversa.'),
    field('Instruções', instructions, 'Quem ele é, o que sabe e como deve responder.'),
    field('Modelo', model), field('Pode fazer', tools), problem,
    button(agent ? 'Salvar' : 'Criar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
}
