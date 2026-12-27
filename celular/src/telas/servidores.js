import * as conexao from '../conexao.js'
import { button, confirm, empty, field, h, iconButton, input, sheet, toast, warn } from '../tela.js'

export const [title, tab, parent, still] = ['Servidores MCP', 'mais', 'agente', true]

const STATES = { ready: 'Conectado', sign_in: 'Falta entrar, no computador', failed: 'Não respondeu' }
const GROUPS = [['user', 'Seus servidores'], ['account', 'Da sua conta Claude'], ['plugin', 'De plugins']]

export async function render(place, device) {
  const box = h('div', {}, h('p', { class: 'vazio', role: 'status' }, 'O computador está verificando cada servidor…'))
  let open = true

  const fill = async () => {
    try {
      const { servers } = await conexao.ask(device, 'GET', '/agente/mcp')
      if (open) box.replaceChildren(...list(servers))
    } catch (error) {
      if (open) box.replaceChildren(empty('globe', 'Os servidores não abriram', error.message, button('Tentar de novo', fill)))
    }
  }

  const remove = async (server) => {
    if (!await confirm('Remover servidor?', `O Claude deixa de usar “${server.title}”, no Taskfy e no Claude Code do computador.`, 'Remover')) return
    try {
      await conexao.ask(device, 'DELETE', `/agente/mcp/${encodeURIComponent(server.name)}`)
      toast('Servidor removido.')
      await fill()
    } catch (error) { warn(error.message) }
  }

  const list = (servers) => {
    const groups = GROUPS.map(([origin, name]) => [name, servers.filter((server) => server.origin === origin)]).filter(([, found]) => found.length)
    if (!groups.length) return [h('p', { class: 'vazio' }, 'Nenhum servidor ainda.')]
    return groups.map(([name, found]) => h('section', {}, h('h2', { class: 'secao' }, name), h('div', { class: 'lista' }, found.map((server) =>
      h('div', { class: 'linha' }, h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, server.title),
        h('span', { class: 'linha-detalhe' }, STATES[server.state])),
      server.origin === 'user' && iconButton(`Remover ${server.title}`, 'delete', () => remove(server)))))))
  }

  const add = () => {
    const name = input({ maxlength: 64, required: true, autocapitalize: 'off', placeholder: 'github' })
    const address = input({ type: 'url', maxlength: 400, required: true, placeholder: 'https://' })
    const problem = h('p', { class: 'atrasada', role: 'alert' })
    const save = async () => {
      if (!name.reportValidity() || !address.reportValidity()) return
      try {
        await conexao.ask(device, 'POST', '/agente/mcp', { name: name.value, address: address.value })
      } catch (error) {
        problem.textContent = error.message
        return
      }
      panel.close()
      toast('Servidor adicionado.')
      await fill()
    }
    const panel = sheet('Adicionar servidor', field('Nome', name), field('Endereço', address, 'Use só serviços em que você confia.'),
      h('p', { class: 'text-secondary' }, 'Servidores que pedem chave ou que são programas só podem ser adicionados no computador.'),
      problem, button('Adicionar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
  }

  place.append(h('p', {}, 'Um servidor MCP dá ao Claude acesso a um serviço ou programa.'),
    button('Adicionar por endereço', add, { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100 mb-3' }), box)
  fill()
  return () => { open = false }
}
