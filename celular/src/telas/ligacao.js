import * as conexao from '../conexao.js'
import * as ligacao from '../ligacao.js'
import { ponte } from '../ponte.js'
import { button, card, confirm, count, empty, h, input, row, sheet, toast, warn } from '../tela.js'

export const [title, tab, parent] = ['Celular e computador', 'mais', 'mais']

const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))

function toggle(label, checked, change) {
  const box = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked, 'aria-label': label })
  box.addEventListener('change', async () => {
    box.disabled = true
    try {
      await change(box.checked)
    } catch (error) {
      warn(error.message)
    }
    again()
  })
  return h('span', { class: 'form-switch' }, box)
}

const part = (name, text, detail, more = {}) =>
  row({ name: more.icon, title: text, detail, end: toggle(text, ligacao.choices()[name], more.change ?? ((on) => ligacao.choose({ [name]: on }))) })

export async function render(place) {
  const computers = conexao.peers().filter((peer) => peer.port)
  if (!computers.length) {
    place.append(empty('devices', 'Nenhum computador conectado', 'Conecte o seu em Aparelhos para usar os dois juntos.',
      button('Abrir Aparelhos', () => { location.hash = '#/aparelhos' }, { kind: 'primary', icon: 'devices' })))
    return undefined
  }
  const state = await ponte.linkState()
  const { notices, clip, ring, apps } = ligacao.choices()
  const reading = notices && state.access
  place.append(...[
    h('p', { class: 'text-secondary' }, 'Tudo passa direto entre os seus aparelhos, com a mesma proteção da conexão. Ligue também no computador, na página Celular.'),
    ligacao.on() && status(computers, state),
    h('div', { class: 'lista' },
      part('notices', 'Avisos no computador', notices && !state.access ? 'Falta permitir no Android' : reading && !apps.length ? 'Nenhum aplicativo escolhido' : reading ? count(apps.length, 'aplicativo escolhido', 'aplicativos escolhidos') : 'Você escolhe de quais aplicativos',
        { icon: 'notification', change: (wanted) => (wanted && !state.reads ? otherVersion() : ligacao.choose({ notices: wanted })) }),
      notices && !state.access && state.reads && row({ name: 'shield', title: 'Permitir no Android', detail: 'Em dois passos', onclick: allow }),
      reading && row({ name: 'list', title: 'Escolher os aplicativos', detail: apps.length ? undefined : 'Nenhum ainda, então nada é mandado', onclick: pick })),
    h('div', { class: 'lista' },
      part('clip', 'Copiar e colar', 'Copiou em um, cola no outro', { icon: 'copy' }),
      clip && row({ name: 'more', title: 'Como mandar daqui para o PC', onclick: how })),
    h('div', { class: 'lista' }, part('ring', 'Achar meu celular', 'O PC faz ele tocar alto, mesmo no silencioso', { icon: 'search' })),
    ligacao.on() && !state.shows && h('p', { class: 'dica' }, 'As notificações do Taskfy estão desligadas no Android. Sem elas você não vê os botões Copiar para o PC e Parar.'),
    ligacao.on() && !state.free && h('div', { class: 'lista' },
      row({ name: 'timer', title: 'Se a ligação cair com a tela apagada', detail: 'Tire o limite de bateria do Taskfy', onclick: battery })),
  ].filter(Boolean))
  // Quem foi às configurações do Android volta e já vê o resultado.
  const back = () => document.hidden || again()
  document.addEventListener('visibilitychange', back)
  const looking = ligacao.on() && !state.computers.some((item) => item.on) ? setTimeout(again, 4000) : 0
  return () => {
    clearTimeout(looking)
    document.removeEventListener('visibilitychange', back)
  }
}

function status(computers, { computers: known }) {
  return h('div', { class: 'lista' }, computers.map((peer) => {
    const now = known.find((item) => item.id === peer.id)
    return row({ name: 'devices', title: peer.name, detail: now?.on ? 'Ligado agora' : now?.problem || 'Procurando. O Taskfy precisa estar aberto nele.' })
  }))
}

function otherVersion() {
  sheet('Esta versão não lê os avisos',
    h('p', {}, 'O Google pode bloquear a instalação de aplicativos de fora da loja que pedem para ler os avisos. Por isso esta versão do Taskfy não pede.'),
    h('p', {}, 'Existe outra com essa parte, chamada Taskfy com avisos. Ela instala por cima desta e mantém os seus dados. Copiar e colar e Achar meu celular funcionam nas duas.'))
}

function allow() {
  const step = (number, title, text, action, page) => card(h('h2', {}, `${number}. ${title}`), h('p', {}, text),
    button(action, () => ponte.settings(page), { icon: 'right', class: 'btn btn-secondary w-100' }))
  sheet('Permitir no Android',
    step(1, 'Dar o acesso', 'Toque em Taskfy e ligue. O Android avisa que o aplicativo vai ler todos os avisos. O Taskfy só manda ao computador os dos aplicativos que você escolher.', 'Abrir o acesso aos avisos', 'notifications'),
    step(2, 'Se aparecer "configuração restrita"', 'O Android faz isso com o que não veio da loja. Nos detalhes do Taskfy, toque nos três pontos no alto e em Permitir configurações restritas. Depois volte ao passo 1.', 'Abrir os detalhes do Taskfy', 'taskfy'))
}

function battery() {
  sheet('Tirar o limite de bateria', h('p', {}, 'Alguns fabricantes fecham os aplicativos com a tela apagada. Procure o Taskfy na lista e escolha não otimizar, ou Sem restrições. Ele passa a gastar um pouco mais de bateria.'),
    button('Abrir a lista', () => ponte.settings('battery'), { kind: 'primary', class: 'btn btn-primary w-100' }))
}

function how() {
  sheet('Do celular para o PC',
    h('p', {}, 'O Android não deixa nenhum aplicativo ver o que você copia enquanto está fechado. Por isso, daqui para o PC é preciso um toque. Do PC para cá é sozinho.'),
    h('ul', {}, [
      'Em qualquer aplicativo, toque em Compartilhar e em Copiar para o PC. Serve para links, textos e fotos.',
      'Selecione um texto e, no menu que aparece, toque em Copiar para o PC.',
      'Depois de copiar, desça a barra de avisos e toque em Copiar para o PC no aviso do Taskfy.',
      'Você também pode editar o painel rápido do Android e colocar o botão Copiar para o PC nele.',
    ].map((text) => h('li', { class: 'mb-2' }, text))),
    h('p', { class: 'dica' }, 'O que parece ser senha, código ou número de cartão só vai depois de você confirmar. Uma foto que vem do PC fica pronta para colar, e o aviso dela guarda na galeria.'))
}

async function pick() {
  const all = ligacao.sortApps(await ponte.linkApps())
  let chosen = new Set(ligacao.choices().apps)
  const list = h('div', { class: 'lista' })
  const search = input({ type: 'search', placeholder: 'Procurar aplicativo', 'aria-label': 'Procurar aplicativo' })
  const draw = () => {
    const text = search.value.trim().toLowerCase()
    list.replaceChildren(...all.filter((app) => app.name.toLowerCase().includes(text)).map((app) => {
      const box = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked: chosen.has(app.id), 'aria-label': app.name })
      box.addEventListener('change', async () => {
        const reserved = box.checked && ligacao.isPrivate(app)
        if (reserved && !(await confirm(`Mostrar ${app.name} no computador?`, 'Ele parece cuidar de dinheiro, senhas ou códigos. Quem estiver perto do computador pode ver os avisos.', 'Mostrar'))) {
          box.checked = false
          return
        }
        chosen = new Set(chosen)
        if (box.checked) chosen.add(app.id)
        else chosen.delete(app.id)
      })
      return row({ title: app.name, detail: ligacao.isPrivate(app) && 'Dinheiro, senhas ou códigos', end: h('span', { class: 'form-switch' }, box) })
    }))
  }
  search.addEventListener('input', draw)
  draw()
  const save = async () => {
    await ligacao.choose({ apps: [...chosen] })
    panel.close()
    toast('Escolha guardada.')
    again()
  }
  const panel = sheet('Avisos de quais aplicativos?',
    h('p', { class: 'dica' }, 'Um aviso com código de verificação ou senha chega ao computador sem o texto, mesmo de um aplicativo escolhido.'),
    search, list, h('div', { class: 'acoes' }, button('Guardar', save, { kind: 'primary' })))
}
