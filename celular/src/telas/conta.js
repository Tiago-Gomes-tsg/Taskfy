import * as contas from '../contas.js'
import { small } from '../foto.js'
import * as perfil from '../perfil.js'
import { button, card, count, field, h, iconButton, input, row, toast, warn } from '../tela.js'

export const [title, tab, parent] = ['Sua conta', 'mais', 'mais']
const WHERE = { here: 'Pronta neste celular', enter: 'Falta entrar uma vez neste celular', soon: 'Ainda não chegou', computer: 'O celular usa pelo computador' }
const PAGES = { google: 'agenda', spotify: 'spotify' }

/** A foto da pessoa ou a primeira letra do nome. */
export function avatar(large = false) {
  const picture = perfil.photo()
  return h('span', { class: `retrato${large ? ' retrato-grande' : ''}` }, picture ? h('img', { src: picture, alt: '' }) : perfil.name().slice(0, 1).toUpperCase() || 'T')
}

export function describe() {
  const { level, streak } = perfil.level()
  return `Nível ${level}${streak ? `, ${count(streak, 'dia seguido', 'dias seguidos')}` : ''}`
}

export function render(place) {
  const name = input({ value: perfil.name(), maxlength: perfil.LONGEST, placeholder: 'Seu nome', autocomplete: 'off', required: true })
  const file = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: async () => {
    const [chosen] = file.files
    file.value = ''
    if (!chosen) return
    try {
      await perfil.setPhoto(await small(chosen, perfil.SIDE, perfil.MOST) ?? 'nada')
      toast('Foto salva.')
    } catch {
      warn('Não foi possível usar esta imagem.')
    }
  } })
  const save = async () => {
    await perfil.rename(name.value)
    name.blur()
    toast('Nome salvo.')
  }
  const { into } = perfil.level()
  place.append(card(
    h('div', { class: 'd-flex align-items-center gap-3 mb-3' }, avatar(true),
      h('div', { class: 'flex-fill' }, h('h2', { class: 'mb-1' }, perfil.name() || 'Sem nome ainda'), h('p', { class: 'text-secondary mb-2' }, describe()),
        h('div', { class: 'progress', role: 'progressbar', 'aria-label': 'Caminho até o próximo nível', 'aria-valuenow': into, 'aria-valuemin': 0, 'aria-valuemax': 100 }, h('div', { class: 'progress-bar', style: `width:${into}%` })))),
    h('div', { class: 'd-flex gap-2 mb-3' }, file, button(perfil.photo() ? 'Trocar foto' : 'Escolher foto', () => file.click(), { icon: 'camera', class: 'btn btn-secondary flex-fill' }),
      perfil.photo() && iconButton('Tirar a foto', 'delete', () => perfil.setPhoto(null))),
    h('form', { onsubmit: save }, field('Nome', name, 'O nome e a foto valem em todos os seus aparelhos conectados.'), h('button', { class: 'btn btn-primary w-100' }, 'Salvar nome'))))
  const offers = contas.offers()
  for (const offer of offers) place.append(...account(offer))
  if (!offers.length) {
    place.append(card(h('h2', {}, 'Contas conectadas'), h('p', { class: 'mb-0' },
      'Para trazer as contas do computador, como GitHub e servidores de leitura, abra Aparelhos nele e clique em Passar contas, ao lado deste celular. Depois volte aqui e aceite.')))
  }
}

function account({ peer, wanted, list }) {
  if (!wanted) {
    const receive = async () => {
      const came = await contas.take(peer.id)
      toast(came.length ? `Recebido: ${came.join(', ')}.` : 'Nada novo para receber agora.')
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    }
    return [card(h('h2', {}, `Contas de ${peer.name}`), h('p', {}, `Este computador pode passar: ${list.map((item) => item.name).join(', ')}.`),
      h('p', { class: 'dica' }, 'Elas vêm direto do computador, cifradas, e ficam no cofre deste celular. As que você conectar lá depois também vêm.'),
      h('div', { class: 'acoes' }, wanted === null && button('Agora não', async () => { await contas.refuse(peer.id); window.dispatchEvent(new HashChangeEvent('hashchange')) }),
        button('Receber', receive, { kind: 'primary', icon: 'check' })))]
  }
  return [h('h2', { class: 'secao' }, `Contas de ${peer.name}`), h('div', { class: 'lista' }, list.map((item) => {
    const where = contas.place(item)
    return row({ name: where === 'here' ? 'check' : where === 'computer' ? 'devices' : 'right', title: item.name, detail: WHERE[where],
      onclick: where === 'enter' ? () => { location.hash = `#/${PAGES[item.id]}` } : undefined })
  })), button('Parar de receber', async () => {
    await contas.refuse(peer.id)
    toast('As próximas contas não vêm mais. As que já chegaram continuam aqui.')
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  }, { class: 'btn btn-secondary w-100' })]
}
