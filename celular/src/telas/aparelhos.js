import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import { ponte } from '../ponte.js'
import { scan } from '../qr.js'
import { button, card, confirm, empty, field, h, icon, iconButton, input, row, sheet, toast } from '../tela.js'
import { formatMoment } from '../tempo.js'

export const [title, tab, parent] = ['Aparelhos', 'mais', 'mais']
export const actions = () => conexao.peers().length > 0 && iconButton('Sincronizar agora', 'restore', () => conexao.sync(), { disabled: conexao.syncing() })

export function render(place) {
  const peers = conexao.peers()
  place.append(card(h('h2', {}, conexao.deviceName()), h('p', { class: 'text-secondary' }, 'Este celular'),
    button('Mudar o nome', rename, { icon: 'edit' })))
  if (peers.length) {
    place.append(h('div', { class: 'lista' }, peers.map((peer) => row({
      name: 'devices', title: peer.name, detail: describe(peer), onclick: () => details(peer) }))))
  } else {
    place.append(empty('devices', 'Nenhum aparelho conectado', 'Abra o Taskfy no computador, ligue a conexão em Aparelhos e toque em Conectar.'))
  }
  const gone = conexao.takenOut()
  if (gone.length) {
    place.append(h('h2', { class: 'secao' }, 'Removidos por outro aparelho'), h('div', { class: 'lista' }, gone.map((item) => row({
      name: 'devices', title: item.peer.name, detail: `Removido por ${item.by}, ${formatMoment(item.at)}`, onclick: () => decide(item) }))))
  }
  if (peers.some((peer) => peer.port)) {
    const ready = peers.some(conexao.awayAddress)
    place.append(h('div', { class: 'lista' }, row({ name: 'home', title: 'Usar fora de casa', detail: ready ? 'Pronto, pelo Tailscale' : 'Precisa do Tailscale, que é gratuito', onclick: () => away(peers) })))
  }
  place.append(button('Conectar um computador', connect, { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100' }))
}

function describe(peer) {
  if (!peer.port) return 'Celular'
  if (conexao.isOnline(peer.id)) return peer.problem || 'Conectado agora'
  return peer.problem || (peer.lastSeen ? `Visto ${formatMoment(peer.lastSeen)}` : 'Ainda não respondeu')
}

function away(peers) {
  const ready = peers.filter(conexao.awayAddress)
  sheet('Usar fora de casa',
    h('p', {}, 'Na mesma rede tudo já funciona. Fora dela, o Tailscale liga seus aparelhos por um caminho particular, sem abrir portas no roteador.'),
    ready.length
      ? h('p', { class: 'fw-semibold' }, `Pronto em ${ready.map((peer) => peer.name).join(' e ')}. Fora de casa, deixe o Tailscale ligado neste celular.`)
      : h('ol', {}, ['Instale o Tailscale no computador e entre com uma conta sua.', 'Instale o Tailscale neste celular, entre com a mesma conta e aceite o pedido de VPN.',
        'Feche e abra o Taskfy no computador.', 'Ainda em casa, volte aqui e toque em Sincronizar agora. O celular aprende o endereço novo.',
        'Para testar, desligue o Wi-Fi do celular e sincronize de novo.'].map((step) => h('li', { class: 'mb-2' }, step))),
    h('p', { class: 'dica' }, 'O Tailscale é de outra empresa e só faz o caminho. O que passa entre os aparelhos vai cifrado pelo Taskfy, e só entra quem você permitiu.'),
    h('a', { class: 'btn btn-secondary w-100', href: 'https://tailscale.com/download', target: '_blank', rel: 'noopener' }, 'Site do Tailscale'))
}

function rename() {
  const name = input({ value: conexao.deviceName(), maxlength: 60, required: true })
  const save = async () => {
    if (!name.value.trim()) return
    await dados.set('name', name.value.trim())
    panel.close()
    conexao.sync()
  }
  const panel = sheet('Nome deste celular', h('form', { onsubmit: save }, field('Nome', name), h('button', { class: 'btn btn-primary w-100' }, 'Salvar')))
}

function decide({ peer, by }) {
  const panel = sheet(peer.name, h('p', {}, `${by} o removeu, e ele já não vale aqui. Se foi perdido ou não é seu, deixe fora. Se você não fez essa remoção, desconecte ${by} também.`),
    h('div', { class: 'acoes' },
      button('Manter fora', async () => { await conexao.keepOut(peer.id); panel.close() }, { kind: 'primary' }),
      button('Trazer de volta', async () => { await conexao.bringBack(peer.id); panel.close() })))
}

function details(peer) {
  const remove = async () => {
    const brought = conexao.broughtBy(peer.id)
    const marks = brought.map((item) => [item.id, h('input', { type: 'checkbox', class: 'form-check-input' }), item.name])
    const check = brought.length ? 'Os aparelhos abaixo entraram por meio dele. Marque os que você não reconhece, para saírem juntos. '
      : conexao.peers().some((item) => item.via === undefined) ? 'Confira também a lista: um aparelho que ele trouxe para o grupo só sai se você o desconectar. ' : ''
    if (!(await confirm(`Desconectar ${peer.name}?`, `O que já está neste celular continua aqui. ${check}Para ele não entrar mais em nenhum aparelho, remova este celular também na página Aparelhos do computador.`, 'Desconectar', marks.map(([, box, name]) => h('label', { class: 'escolha' }, box, name))))) return
    for (const [id, box] of marks) if (box.checked) await conexao.forget(id)
    await conexao.forget(peer.id)
    panel.close()
  }
  const control = async () => {
    await dados.set('controlled', peer.id)
    panel.close()
    location.hash = '#/controle'
  }
  const panel = sheet(peer.name, h('p', {}, describe(peer)), h('div', { class: 'acoes' },
    peer.port > 0 && button('Ver e usar a tela', () => { panel.close(); location.hash = `#/aovivo/${peer.id}` }, { kind: 'primary', icon: 'tv' }),
    peer.port > 0 && button('Controlar', control, { icon: 'settings' }),
    button('Desconectar', remove, { kind: 'danger', icon: 'close' })))
}

function connect() {
  const address = input({ placeholder: '192.168.0.10', inputmode: 'decimal', autocomplete: 'off', required: true })
  const port = input({ value: 47810, type: 'number', min: 1, max: 65535, inputmode: 'numeric', required: true })
  const code = input({ placeholder: 'ABCD-EFGH-JKLM', autocomplete: 'off', autocapitalize: 'characters', maxlength: 20, required: true })
  const nearby = h('div', { 'aria-live': 'polite' })
  const arrived = (peer) => {
    panel.close()
    toast(`Conectado a ${peer.name}.`)
  }
  const enter = async (invitation) => arrived(await conexao.join(invitation))
  const byCode = h('details', { class: 'dobra' }, h('summary', {}, icon('right', 20), 'Entrar com um código'),
    h('p', { class: 'dica' }, 'No computador, abra Aparelhos e clique em Conectar um aparelho. O código vale 10 minutos.'),
    h('form', { onsubmit: () => enter({ addresses: [address.value.trim()], port: Number(port.value), code: code.value }) },
      h('div', { class: 'row g-2' }, h('div', { class: 'col-8' }, field('Endereço', address)), h('div', { class: 'col-4' }, field('Porta', port))),
      field('Código', code), h('button', { class: 'btn btn-primary w-100' }, 'Conectar')))
  const ask = async (item) => {
    const peer = await waitPermission(item).catch((error) => {
      if (error.status !== 401) throw error
      // Até o 2.20.0 o computador só aceita o código.
      address.value = item.address
      port.value = item.port
      byCode.open = true
      code.focus()
      throw new Error('O Taskfy deste computador é antigo. Atualize para a versão 2.21.0 ou use um código.')
    })
    if (peer) arrived(peer)
  }
  const look = async () => {
    nearby.replaceChildren(h('p', { class: 'esperando dica' }, h('span', { class: 'girando' }), 'Procurando computadores nesta rede…'))
    const all = (await ponte.find().catch(() => [])).filter((item) => !conexao.peers().some((peer) => peer.id === item.id))
    const found = all.filter((item, index) => all.findIndex((other) => other.id === item.id) === index)
    nearby.replaceChildren(found.length
      ? h('div', { class: 'lista' }, found.map((item) => row({ name: 'devices', title: item.name, detail: 'Toque para conectar', onclick: () => ask(item) })))
      : h('p', { class: 'dica' }, 'Nenhum computador novo respondeu. Confira se o Taskfy está aberto nele, com a conexão ligada em Aparelhos, e se os dois estão na mesma rede.'),
    button('Procurar de novo', look, { icon: 'search', class: 'btn btn-secondary w-100 mb-3' }))
  }
  const panel = sheet('Conectar um computador', nearby,
    navigator.mediaDevices && button('Ler o QR code', async () => {
      const text = await scan()
      if (text) await enter(conexao.readInvitation(text))
    }, { icon: 'camera', class: 'btn btn-secondary w-100 mb-2' }), byCode)
  look()
}

/** Espera o clique em Permitir no computador. Devolve nulo se a pessoa desistir. */
async function waitPermission(item) {
  const giving = new AbortController()
  const number = h('p', { class: 'numero-igual', role: 'status' }, '··· ···')
  let agreed = false
  const same = button('O número é igual', () => {
    agreed = true
    same.disabled = true
    same.textContent = 'Confirmado. Falta clicar em Permitir no computador.'
  }, { icon: 'check', class: 'btn btn-primary w-100 mb-2' })
  same.disabled = true
  const panel = sheet(`Conectar a ${item.name}`,
    h('p', { class: 'esperando' }, h('span', { class: 'girando' }), 'Clique em Permitir no computador.'), number,
    h('p', { class: 'dica text-center' }, 'Confira se o número é o mesmo nas duas telas e confirme aqui também. Se for diferente, cancele: outra pessoa da rede pode estar no meio da conexão.'),
    same,
    button('Cancelar', () => panel.close(), { class: 'btn btn-secondary w-100' }))
  panel.dialog.addEventListener('close', () => giving.abort())
  try {
    return await conexao.askToJoin(item, (text) => {
      number.textContent = `${text.slice(0, 3)} ${text.slice(3)}`
      same.disabled = false
    }, giving.signal, () => agreed)
  } catch (error) {
    if (giving.signal.aborted) return null
    throw error
  } finally {
    panel.close()
  }
}
