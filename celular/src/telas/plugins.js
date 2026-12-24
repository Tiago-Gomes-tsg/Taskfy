import * as conexao from '../conexao.js'
import { button, confirm, count, empty, h, icon, input, sheet, toast, warn } from '../tela.js'
import { number } from './agente.js'

export const [title, tab, parent, still] = ['Plugins e skills', 'mais', 'agente', true]

const STATES = { waiting: 'Na fila', running: 'Instalando…', done: 'Instalado', failed: 'Não instalado', stopped: 'Cancelado' }

export async function render(place, device) {
  const search = input({ type: 'search', placeholder: 'Buscar para instalar', 'aria-label': 'Buscar plugins para instalar' })
  const box = h('div', {})
  const progress = h('section', { class: 'cartao', role: 'status', hidden: true })
  const bar = h('div', { class: 'instalar', hidden: true })
  const chosen = new Map()
  let offered = []
  let following
  let open = true
  let asked = 0
  let waiting

  const change = async (action, plugin) => {
    toast('O computador está fazendo a mudança…')
    await conexao.ask(device, 'POST', '/agente/plugins', { action, id: plugin.id })
    toast('Pronto. Vale a partir da próxima mensagem.')
    await fill()
  }

  // Instalar vários: uma pergunta só, e o andamento de cada um no alto da tela.
  const install = async () => {
    const plugins = chosen.size ? [...chosen.values()] : offered.filter((plugin) => !plugin.owned)
    const names = plugins.slice(0, 12).map((plugin) => plugin.name).join(', ') + (plugins.length > 12 ? ` e mais ${plugins.length - 12}` : '')
    const origin = plugins.length === 1 ? `Origem: ${plugins[0].source || `catálogo ${plugins[0].marketplace}`}.`
      : `${names}. Catálogo: ${[...new Set(plugins.map((plugin) => plugin.marketplace))].join(', ')}.`
    const title = plugins.length === 1 ? `Instalar ${plugins[0].name}?` : `Instalar ${plugins.length} plugins?`
    if (!await confirm(title, `${origin} Um plugin pode executar programas no computador e ler o que o agente lê. Instale só o que você confia.`, 'Instalar')) return
    await start(plugins.map((plugin) => plugin.id))
  }
  const start = async (ids) => {
    progress.hidden = false
    progress.replaceChildren(h('strong', {}, 'Pedindo ao computador…'))
    place.scrollIntoView({ block: 'start' })
    try {
      const answer = await conexao.ask(device, 'POST', '/agente/plugins/instalacao', { ids })
      chosen.clear()
      box.querySelectorAll('input:checked').forEach((item) => { item.checked = false })
      countChosen()
      follow(answer)
    } catch (error) {
      progress.hidden = true
      warn(error.message)
    }
  }
  const stop = () => conexao.ask(device, 'DELETE', '/agente/plugins/instalacao').then(follow).catch((error) => warn(error.message))

  function follow({ active, steps }, was = active) {
    if (!open) return
    if (!active) steps.sort((one, other) => (one.state === 'done') - (other.state === 'done'))
    clearTimeout(following)
    progress.hidden = !steps.length
    const of = (...states) => steps.filter((step) => states.includes(step.state))
    const ended = steps.length - of('waiting', 'running').length
    const left = of('failed', 'stopped')
    const title = active ? `Instalando ${Math.min(ended + 1, steps.length)} de ${steps.length}`
      : [count(of('done').length, 'instalado', 'instalados'), of('failed').length && count(of('failed').length, 'não instalado', 'não instalados'),
        of('stopped').length && count(of('stopped').length, 'cancelado', 'cancelados')].filter(Boolean).join(', ')
    const scrolled = progress.querySelector('.etapas')?.scrollTop ?? 0
    progress.replaceChildren(h('strong', {}, title),
      active && h('progress', { class: 'andamento', max: steps.length, value: ended, 'aria-label': 'Andamento da instalação' }) || '',
      h('ul', { class: 'etapas' }, steps.map((step) => h('li', { class: step.state }, h('span', {}, step.name),
        h('span', { class: 'linha-detalhe' }, [STATES[step.state], step.reason].filter(Boolean).join('. '))))),
      h('div', { class: 'acoes' }, active ? of('waiting').length > 0 && button('Parar', stop)
        : [button('Fechar', stop), left.length > 0 && button('Tentar de novo', () => start(left.map((step) => step.id)), { kind: 'primary' })]))
    progress.querySelector('.etapas').scrollTop = scrolled
    if (active) following = setTimeout(watch, 800)
    else if (was) fill()
  }
  // Uma consulta que falha não quer dizer que a instalação parou no computador.
  const watch = () => conexao.ask(device, 'GET', '/agente/plugins/instalacao').then((answer) => follow(answer, true))
    .catch(() => { if (open) following = setTimeout(watch, 3000) })

  function countChosen() {
    const all = offered.filter((plugin) => !plugin.owned).length
    bar.hidden = !offered.length || !(chosen.size || all)
    bar.replaceChildren(button(chosen.size > 1 ? `Instalar os ${chosen.size} selecionados` : chosen.size ? 'Instalar o selecionado' : `Instalar todos (${all})`, install, { kind: 'primary', icon: 'download' }))
  }
  const choices = (list) => {
    offered = list
    countChosen()
    return h('div', { class: 'lista' }, list.map((plugin) => h('label', { class: 'linha escolha' },
      h('input', { type: 'checkbox', class: 'form-check-input', checked: chosen.has(plugin.id), onchange: (event) => {
        if (event.target.checked) chosen.set(plugin.id, plugin); else chosen.delete(plugin.id)
        countChosen()
      } }),
      h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, plugin.name), h('span', { class: 'linha-detalhe duas' },
        [plugin.owned ? 'Você já tem um com este nome pela conta' : plugin.installs ? `${number(plugin.installs)} instalações` : '', plugin.description.slice(0, 140)].filter(Boolean).join(' · '))))))
  }
  const remove = async (plugin) => {
    if (await confirm(`Remover ${plugin.name}?`, 'O plugin e os dados que ele guardou são apagados. Você pode instalar de novo depois.', 'Remover')) await change('uninstall', plugin)
  }
  const details = (plugin) => {
    const run = (work) => () => { panel.close(); work().catch((error) => warn(error.message)) }
    const panel = sheet(plugin.name, h('p', {}, plugin.description || 'Sem descrição.'), h('div', { class: 'acoes' },
      button('Remover', run(() => remove(plugin)), { kind: 'danger', icon: 'delete' }),
      button('Atualizar', run(() => change('update', plugin)), { icon: 'restore' }),
      button(plugin.enabled ? 'Desligar' : 'Ligar', run(() => change(plugin.enabled ? 'disable' : 'enable', plugin)), { kind: 'primary' })))
  }

  async function fill() {
    const mine = ++asked
    const text = search.value.trim()
    box.setAttribute('aria-busy', 'true')
    let views
    try {
      const answer = await conexao.ask(device, 'GET', `/agente/plugins${text ? `?busca=${encodeURIComponent(text)}` : ''}`)
      views = text ? found(answer) : installed(answer)
    } catch (error) {
      views = [empty('list', 'Os plugins não abriram', error.message, button('Tentar de novo', fill))]
    }
    if (!open || mine !== asked) return
    box.removeAttribute('aria-busy')
    box.replaceChildren(...views.filter(Boolean))
  }

  const line = (name, detail, end, onclick) => h(onclick ? 'button' : 'div', { class: 'linha', type: onclick && 'button', onclick },
    h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, name), detail && h('span', { class: 'linha-detalhe duas' }, detail)), end)

  const found = ({ found: list }) => (list.length ? [choices(list)] : [choices([]), empty('search', 'Nenhum plugin encontrado', 'Tente outra palavra.')])

  const installed = ({ installed: list, managed, account = [], offered: most = [], skills }) => [
    h('h2', { class: 'secao' }, 'Instalados'),
    list.length ? h('div', { class: 'lista' }, list.map((plugin) => line(plugin.name, plugin.description,
      h('span', { class: 'selo' }, plugin.enabled ? 'Ligado' : 'Desligado'), () => details(plugin)))) : h('p', { class: 'text-secondary' }, 'Nenhum plugin instalado por você.'),
    managed > 0 && h('details', { class: 'dobra' }, h('summary', {}, icon('right', 20), `Da conta Claude e do Claude Code (${managed})`),
      h('p', { class: 'text-secondary' }, 'Já funcionam no agente. Para mudar um deles, use o aplicativo do Claude.'),
      h('div', { class: 'lista' }, account.map((plugin) => line(plugin.name, plugin.description)))),
    most.length > 0 && h('h2', { class: 'secao' }, 'Mais usados, para instalar'),
    choices(most),
    h('h2', { class: 'secao' }, 'Skills deste computador'),
    skills.length ? h('div', { class: 'lista' }, skills.map((skill) => line(`/${skill.name}`, skill.description))) : h('p', { class: 'text-secondary' }, 'Nenhuma skill.'),
  ]

  search.addEventListener('input', () => {
    clearTimeout(waiting)
    waiting = setTimeout(fill, 400)
  })
  place.append(h('div', { class: 'mb-3' }, search), progress, box, bar)
  box.append(h('p', { class: 'vazio', role: 'status' }, 'Lendo os plugins do computador…'))
  fill()
  conexao.ask(device, 'GET', '/agente/plugins/instalacao').then((answer) => answer.steps.length && follow(answer)).catch(() => {})
  return () => { open = false; clearTimeout(waiting); clearTimeout(following) }
}
