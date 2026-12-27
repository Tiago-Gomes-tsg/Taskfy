import * as conexao from '../conexao.js'
import * as ligacao from '../ligacao.js'
import { ponte } from '../ponte.js'
import { button, empty, h, row, sheet, warn } from '../tela.js'

export const [title, tab, parent] = ['Celular e computador', 'mais', 'mais']

const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))

function toggle(label, checked, change, disabled) {
  const box = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked, disabled, 'aria-label': label })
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

/** Uma parte. Copiar e achar dependem de continuar ligado. */
function part(name, icon, text, detail) {
  const { [name]: chosen, keep } = ligacao.choices()
  return row({ name: icon, title: text, detail, end: toggle(text, chosen && keep, (on) => ligacao.choose({ [name]: on }), name !== 'keep' && !keep) })
}

export async function render(place) {
  const computers = conexao.peers().filter((peer) => peer.port)
  if (!computers.length) {
    place.append(empty('devices', 'Nenhum computador conectado', 'Conecte o seu em Aparelhos para usar os dois juntos.',
      button('Abrir Aparelhos', () => { location.hash = '#/aparelhos' }, { kind: 'primary', icon: 'devices' })))
    return undefined
  }
  const state = await ponte.linkState()
  const { keep, clip } = ligacao.choices()
  place.append(...[
    h('p', { class: 'text-secondary' }, 'Tudo passa direto entre os seus aparelhos, com a mesma proteção da conexão.'),
    ligacao.on() && status(computers, state),
    h('div', { class: 'lista' },
      part('keep', 'devices', 'Continuar ligado com o aplicativo fechado', 'Um aviso fixo mostra que a ligação está de pé'),
      part('data', 'globe', 'Usar também os dados do celular', 'Desligado, a ligação com o aplicativo fechado espera o Wi-Fi'),
      keep && !state.free && row({ name: 'timer', title: 'Tirar o limite de bateria', detail: 'Para ela não cair com a tela apagada', onclick: battery }),
      row({ name: 'shield', title: 'O que ainda pode cortar a ligação', onclick: limits })),
    h('div', { class: 'lista' },
      part('clip', 'copy', 'Copiar e colar', 'Copiou em um, cola no outro. Ligue também no PC, na página Celular'),
      keep && clip && row({ name: 'more', title: 'Como mandar daqui para o PC', onclick: how })),
    h('div', { class: 'lista' }, part('ring', 'search', 'Achar meu celular', 'O PC faz ele tocar alto, mesmo no silencioso')),
    keep && !state.shows && h('p', { class: 'dica' }, 'As notificações do Taskfy estão desligadas no Android. A ligação funciona, mas sem elas você não vê os botões Copiar para o PC e Parar.'),
  ].filter(Boolean))
  // Quem foi às configurações do Android volta e já vê o resultado.
  const back = () => document.hidden || again()
  document.addEventListener('visibilitychange', back)
  window.addEventListener('focus', back)
  const looking = ligacao.on() && !state.computers.some((item) => item.on) ? setTimeout(again, 4000) : 0
  return () => {
    clearTimeout(looking)
    document.removeEventListener('visibilitychange', back)
    window.removeEventListener('focus', back)
  }
}

function status(computers, { computers: known }) {
  return h('div', { class: 'lista' }, computers.map((peer) => {
    const now = known.find((item) => item.id === peer.id)
    return row({ name: 'devices', title: peer.name, detail: now?.on ? 'Ligado agora' : now?.problem || 'Procurando. O Taskfy precisa estar aberto nele.' })
  }))
}

function battery() {
  sheet('Tirar o limite de bateria', h('p', {}, 'Com a tela apagada, o Android e alguns fabricantes fecham os aplicativos para poupar bateria. Sem o limite, a ligação com o computador dura mais e volta sozinha. O gasto aumenta um pouco.'),
    button('Tirar o limite', () => ponte.settings('battery'), { kind: 'primary', class: 'btn btn-primary w-100' }))
}

function limits() {
  sheet('O que ainda pode cortar a ligação',
    h('ul', {}, [
      'Forçar a parada do Taskfy nas configurações, ou tocar em Parar na lista de aplicativos ativos do Android. Ela só volta quando você abrir o Taskfy.',
      'Reiniciar o celular. Ela volta sozinha depois que você desbloquear a tela.',
      'O limite de bateria. Xiaomi, Samsung, Motorola e outros têm ainda um controle próprio, nos detalhes do aplicativo: procure Bateria, Sem restrições ou Início automático.',
      'Ficar sem rede, ou o computador suspender ou desligar. Ela volta quando os dois se encontrarem.',
    ].map((text) => h('li', { class: 'mb-2' }, text))),
    h('p', { class: 'dica' }, 'Tirar o Taskfy da lista de abertos não corta a ligação na maioria dos celulares. Com ele fechado, os seus dados sincronizam quando você abrir de novo.'),
    button('Abrir os detalhes do Taskfy', () => ponte.settings('taskfy'), { icon: 'right', class: 'btn btn-secondary w-100' }))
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
