import './estilo.css'
import * as ameaca from './ameaca/modo.js'
import * as aparencia from './aparencia.js'
import * as avisos from './avisos.js'
import * as chamada from './chamada.js'
import * as companhia from './companhia.js'
import * as conexao from './conexao.js'
import * as contas from './contas.js'
import * as cronograma from './cronograma.js'
import * as dados from './dados.js'
import * as guardar from './guardar.js'
import { openSecrets } from './internet.js'
import * as ligacao from './ligacao.js'
import * as perfil from './perfil.js'
import * as widgets from './widgets.js'
import { sendSometimes } from './saude.js'
import { answerTouches, h, icon, iconButton, keepRows, loading, move } from './tela.js'
import * as agenda from './telas/agenda.js'
import * as agente from './telas/agente.js'
import * as agentes from './telas/agentes.js'
import * as mundo from './telas/mundo.js'
import * as musica from './telas/musica.js'
import * as bases from './telas/bases.js'
import * as notas from './telas/notas.js'
import * as anime from './telas/anime.js'
import * as assistir from './telas/assistir.js'
import * as aparelhos from './telas/aparelhos.js'
import * as arquivos from './telas/arquivos.js'
import * as estante from './telas/estante.js'
import * as extensoes from './telas/extensoes.js'
import * as aula from './telas/aula.js'
import * as avisosTela from './telas/avisos.js'
import * as cadernos from './telas/cadernos.js'
import * as deveres from './telas/deveres.js'
import * as materiais from './telas/materiais.js'
import * as premios from './telas/premios.js'
import * as camera from './telas/camera.js'
import * as calendario from './telas/calendario.js'
import * as categorias from './telas/categorias.js'
import * as conta from './telas/conta.js'
import * as controle from './telas/controle.js'
import * as cronogramaTela from './telas/cronograma.js'
import * as conversa from './telas/conversa.js'
import * as estudar from './telas/estudar.js'
import * as ferramentas from './telas/ferramentas.js'
import * as foco from './telas/foco.js'
import * as hoje from './telas/hoje.js'
import * as jogos from './telas/jogos.js'
import * as ligacaoTela from './telas/ligacao.js'
import * as leitor from './telas/leitor.js'
import * as ler from './telas/ler.js'
import * as lixeira from './telas/lixeira.js'
import * as mais from './telas/mais.js'
import * as aovivo from './telas/aovivo.js'
import * as casa from './telas/casa.js'
import * as papeis from './telas/papeis.js'
import * as plugins from './telas/plugins.js'
import * as relatorio from './telas/relatorio.js'
import * as revisar from './telas/revisar.js'
import * as rotinas from './telas/rotinas.js'
import * as transmissao from './telas/transmissao.js'
import * as seguranca from './telas/seguranca.js'
import * as servidores from './telas/servidores.js'
import * as spotify from './telas/spotify.js'
import * as tarefas from './telas/tarefas.js'
import * as academia from './telas/academia.js'
import * as widgetsTela from './telas/widgets.js'
import * as financas from './telas/financas.js'
import * as github from './telas/github.js'

// Cada tela tem title, tab (aba acesa), render(lugar, ...partes do endereço) e, se quiser,
// parent (para onde o voltar vai), actions, full (sem a barra de baixo) e still (não se redesenha sozinha).
const views = {
  academia, agenda, financas, github, hoje, tarefas, estudar, arquivos, estante, extensoes, mais, mundo, musica, notas, anime, assistir, aparelhos, aula, cadernos, deveres, materiais, bases, premios, calendario, categorias, ferramentas, foco, leitor, ler, lixeira,
  avisos: avisosTela, conta, cronograma: cronogramaTela, ligacao: ligacaoTela, relatorio, revisar, agente, agentes, conversa, plugins, servidores, camera, seguranca, controle, jogos, papeis, rotinas, transmissao, casa, spotify, aovivo, widgets: widgetsTela,
}
const tabs = [['hoje', 'Hoje', 'home'], ['tarefas', 'Tarefas', 'tasks'], ['estudar', 'Estudar', 'copy'], ['arquivos', 'Arquivos', 'folder'], ['mais', 'Mais', 'more']]

const app = document.getElementById('app')
let shown = ''
let leave = null
let pending = false

const nextFrame = () => new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve)))

async function show({ keep = false } = {}) {
  const [name, ...parts] = decodeURIComponent(location.hash.slice(2)).split('/')
  const view = views[name] ?? hoje
  const address = location.hash
  const scroll = keep ? app.scrollTop : 0
  leave?.()
  leave = null
  const body = h('div', {})
  document.body.classList.toggle('cheia', Boolean(view.full))
  document.body.classList.toggle('compacta', Boolean(view.compact))
  for (const link of document.querySelectorAll('#nav a')) {
    if (link.dataset.tab === (view.tab ?? name)) link.setAttribute('aria-current', 'page')
    else link.removeAttribute('aria-current')
  }
  // A aba acende e o botão responde antes de a tela nova começar a ser montada.
  if (!keep) await nextFrame()
  if (address !== location.hash) return
  let finish
  const slow = keep ? 0 : setTimeout(() => address === location.hash && app.replaceChildren(top(view, parts), loading()), 150)
  keepRows(keep ? app : null)
  try {
    finish = await view.render(body, ...parts)
  } catch (error) {
    body.replaceChildren(h('p', { class: 'vazio', role: 'alert' }, error.message))
  }
  clearTimeout(slow)
  if (address !== location.hash) return finish?.()
  leave = finish
  app.replaceChildren(top(view, parts), body)
  app.scrollTop = scroll
  if (address !== shown) move(body, [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], 140)
  if (address !== shown) app.focus({ preventScroll: true })
  shown = address
  companhia.arrive()
}

/** O título pode depender do que a tela acabou de buscar. */
function top(view, parts) {
  const title = typeof view.title === 'function' ? view.title(...parts) : view.title
  const parent = typeof view.parent === 'function' ? view.parent(...parts) : view.parent
  document.title = `${title} · Taskfy`
  return h('header', { class: 'topo' },
    parent && iconButton('Voltar', 'left', () => { location.hash = `#/${parent}` }),
    h('h1', {}, title), view.actions?.(...parts))
}

/** O botão Voltar do Android. Devolve falso quando não há para onde voltar. */
window.voltar = () => {
  if (document.fullscreenElement) {
    document.exitFullscreen()
    return true
  }
  const open = [...document.querySelectorAll('dialog[open]')].at(-1)
  const back = open ?? document.querySelector('.topo [aria-label="Voltar"]')
  if (open) open.close()
  else back?.click()
  if (!back && location.hash.length > 2 && !location.hash.startsWith('#/hoje')) location.hash = '#/hoje'
  else return Boolean(back)
  return true
}

/** Redesenha depois de uma mudança, sem atrapalhar quem está digitando ou lendo. */
function refresh() {
  if (pending) return
  pending = true
  setTimeout(() => {
    pending = false
    const view = views[location.hash.slice(2).split('/')[0]] ?? hoje
    const typing = app.contains(document.activeElement) && document.activeElement.matches('input, textarea, select')
    if (!view.still && !typing) show({ keep: true })
  }, app.querySelector('.marcou') ? 320 : 60)
}

async function start() {
  await dados.open()
  await openSecrets()
  contas.start()
  perfil.start()
  aparencia.apply()
  navigator.storage?.persist?.()
  document.getElementById('nav').append(...tabs.map(([key, text, name]) => {
    const link = h('a', { href: `#/${key}`, 'data-tab': key }, icon(name), text)
    return link
  }))
  let waiting
  dados.onChange((source) => {
    refresh()
    if (source !== 'here') return
    clearTimeout(waiting)
    waiting = setTimeout(conexao.sync, 1500)
  })
  // O que muda em uma tarefa, aqui ou no computador, também é do cronograma.
  let following
  const follow = () => cronograma.follow().catch((error) => console.warn(error))
  dados.onChange(() => {
    clearTimeout(following)
    following = setTimeout(follow, 400)
  })
  setInterval(() => document.hidden || follow(), 60_000)
  follow()
  let status = conexao.summary()
  conexao.onStatus((files) => {
    const before = status
    status = conexao.summary()
    // Sincronizar sem novidade não redesenha a tela. Só Aparelhos mostra que está sincronizando.
    if (files || status !== before || location.hash === '#/aparelhos') refresh()
  })
  // Um depois do outro: os dois podem precisar perguntar se o Taskfy mostra notificações.
  ligacao.tell().catch(() => {}).then(avisos.start)
  widgets.start()
  answerTouches()
  chamada.start()
  companhia.start()
  ameaca.start()
  window.addEventListener('hashchange', () => {
    document.querySelectorAll('dialog[open]').forEach((dialog) => dialog.close())
    show()
  })
  document.addEventListener('visibilitychange', () => {
    // Ao sair também: o que acabou de mudar chega ao computador antes de o Android parar a página.
    if (!document.hidden) follow().then(refresh)
    conexao.sync()
  })
  setInterval(() => document.hidden || conexao.sync().then(guardar.run), 30_000)
  await show()
  conexao.sync().then(sendSometimes).then(guardar.run)
}

start()
