import { fold } from '../adicionar.js'
import * as dados from '../dados.js'
import * as notas from '../notas.js'
import { byName } from '../ordem.js'
import * as regras from '../regras.js'
import { button, card, chips, confirm, count, empty, field, h, iconButton, input, longList, row, sheet, textarea, toast } from '../tela.js'
import { formatMoment, parse } from '../tempo.js'

const ALL = 'cartoes'
export const title = (uid) => (uid === ALL ? 'Todos os cartões' : dados.find(uid)?.name ?? 'Estudar')
export const parent = (uid) => (uid === ALL || dados.find(uid)) && 'estudar'
export const actions = (uid) => {
  const deck = dados.find(uid)
  if (uid === ALL) return null
  return deck ? iconButton('Editar baralho', 'edit', () => editDeck(deck)) : iconButton('Novo baralho', 'plus', () => editDeck())
}

let query = ''
let shelved = false
let seen = ''
const go = (deck, mode) => { location.hash = `#/revisar/${deck}/${mode}` }

export function render(place, uid) {
  const deck = dados.find(uid)
  const cards = regras.cards(deck?.uid)
  const due = regras.dueOnly(cards)
  const target = deck?.uid ?? 'todos'
  if (cards.length) {
    place.append(card(
      h('div', { class: 'numeros' }, [[due.length, 'para revisar'], [cards.length, cards.length === 1 ? 'cartão' : 'cartões'], [regras.reviewsToday(), 'revisões hoje']]
        .map(([value, name]) => h('div', {}, h('strong', {}, String(value)), h('span', {}, name)))),
      h('div', { class: 'acoes' },
        button(due.length ? 'Revisar agora' : 'Tudo revisado', () => go(target, 'rever'), { kind: 'primary', icon: 'play', disabled: !due.length }),
        button('Escolher a resposta', () => go(target, 'escolher'), { disabled: cards.length < 2 }),
        button('Digitar a resposta', () => go(target, 'digitar')))))
  }
  if (deck || uid === ALL) return renderDeck(place, deck)
  const notebooks = dados.list('notebook').length
  const notes = notas.all().length
  place.append(h('div', { class: 'lista' }, row({
    name: 'note', title: 'Notas', onclick: () => { location.hash = '#/notas' },
    detail: notes ? count(notes, 'nota', 'notas') : 'As mesmas do Obsidian, ligadas umas às outras' }), row({
    name: 'book', title: 'Cadernos', onclick: () => { location.hash = '#/cadernos' },
    detail: notebooks ? count(notebooks, 'caderno', 'cadernos') : 'Junte textos sobre um assunto e busque neles' })))
  const decks = dados.list('deck').sort((a, b) => byName(a.name, b.name))
  if (!decks.length) {
    return void place.append(empty('copy', 'Nenhum baralho', 'Um baralho junta cartões de pergunta e resposta sobre um assunto.', button('Criar baralho', () => editDeck(), { kind: 'primary', icon: 'plus' })))
  }
  const all = Map.groupBy(cards, (item) => item.deck_id)
  place.append(h('h2', { class: 'secao' }, 'Baralhos'), h('div', { class: 'lista' }, row({ name: 'search', title: 'Todos os cartões', detail: 'Procurar em todos os baralhos', onclick: () => { location.hash = `#/estudar/${ALL}` } }), decks.map((item) => {
    const inside = all.get(item.uid) ?? []
    const waiting = regras.dueOnly(inside).length
    const detail = [count(inside.length, 'cartão', 'cartões'), waiting && `${waiting} para revisar`].filter(Boolean).join(' · ')
    return row({ name: 'copy', title: item.name, detail, onclick: () => { location.hash = `#/estudar/${item.uid}` } })
  })))
}

/** Os cartões de um baralho, ou de todos, com busca e os arquivados, como deck_panel.py. */
function renderDeck(place, deck) {
  if (seen !== (deck?.uid ?? ALL)) [seen, query, shelved] = [deck?.uid ?? ALL, '', false]
  if (deck) place.append(button('Novo cartão', () => editCard(deck), { icon: 'plus', class: 'btn btn-secondary w-100 mb-3' }))
  const list = h('div', {})
  const bar = h('div', {})
  const draw = () => {
    const words = fold(query).split(/\s+/).filter(Boolean)
    const found = regras.cards(deck?.uid, shelved).filter((item) => { const text = fold(`${item.front} ${item.back}`); return words.every((word) => text.includes(word)) })
    found.sort((a, b) => byName(a.front, b.front))
    bar.replaceChildren(chips('Quais cartões', [['', 'Em uso'], ['shelved', 'Arquivados']], shelved ? 'shelved' : '', (key) => { shelved = key === 'shelved'; draw() }))
    if (!found.length) {
      return list.replaceChildren(words.length ? empty('search', 'Nenhum cartão encontrado', 'Mude a busca.')
        : shelved ? empty('archive', 'Nada arquivado', 'Os cartões arquivados ficam aqui, fora das revisões.')
          : empty('copy', deck ? 'Baralho vazio' : 'Nenhum cartão', 'Crie o primeiro cartão com uma pergunta e uma resposta.'))
    }
    list.replaceChildren(longList(found, (item) => row({ title: item.front, detail: [item.back, !deck && dados.find(item.deck_id)?.name, !shelved && parse(item.due_at) > new Date() && `revisar ${formatMoment(item.due_at)}`].filter(Boolean).join(' · '),
      onclick: () => editCard(dados.find(item.deck_id), item) })))
  }
  place.append(h('div', { class: 'mb-2' }, input({ type: 'search', value: query, placeholder: 'Procurar nas perguntas e respostas', 'aria-label': 'Procurar cartão', oninput: (event) => { query = event.target.value; draw() } })), bar, list)
  draw()
}

function editDeck(deck) {
  const name = input({ value: deck?.name ?? '', maxlength: 80, required: true })
  const about = textarea({ value: deck?.description ?? '', maxlength: 500 })
  const save = async (event) => {
    event.preventDefault()
    const value = name.value.trim()
    if (!value) return
    if (dados.list('deck').some((item) => item.uid !== deck?.uid && fold(item.name) === fold(value))) return toast('Já existe um baralho com esse nome.')
    await dados.save(deck?.uid ?? (await dados.uidOf('deck', '', fold(value))), 'deck', { name: value, description: about.value.trim() })
    panel.close()
  }
  const remove = async () => {
    const cards = dados.list('card').filter((item) => item.deck_id === deck.uid)
    if (!(await confirm('Excluir baralho?', `O baralho e ${count(cards.length, 'cartão somem', 'cartões somem')} de todos os aparelhos. Não dá para desfazer.`, 'Excluir'))) return
    await regras.removeDeck(deck.uid)
    panel.close()
    location.hash = '#/estudar'
  }
  const panel = sheet(deck ? 'Baralho' : 'Novo baralho', h('form', { onsubmit: save }, field('Nome', name), field('Descrição', about),
    h('div', { class: 'acoes' }, deck && button('Excluir', remove, { kind: 'danger', icon: 'delete' }), h('button', { class: 'btn btn-primary' }, 'Salvar'))))
}

function editCard(deck, item) {
  const front = textarea({ value: item?.front ?? '', maxlength: 2000, required: true })
  const back = textarea({ value: item?.back ?? '', maxlength: 4000, required: true })
  const save = async (event) => {
    event.preventDefault()
    const data = { front: front.value.trim(), back: back.value.trim() }
    if (!data.front || !data.back) return
    if (item) {
      await dados.save(item.uid, 'card', data)
      return panel.close()
    }
    await dados.save(null, 'card', { deck_id: deck.uid, interval_days: 0, due_at: null, archived_at: null, ...data })
    front.value = back.value = ''
    front.focus()
    toast('Cartão criado. Você pode escrever o próximo.')
  }
  const remove = async () => {
    if (!(await confirm('Excluir cartão?', 'Ele some de todos os aparelhos. Não dá para desfazer.', 'Excluir'))) return
    await dados.erase(item.uid)
    panel.close()
  }
  const shelve = async () => {
    await dados.save(item.uid, 'card', { archived_at: item.archived_at ? null : dados.utcNow() })
    panel.close()
    toast(item.archived_at ? 'O cartão voltou para as revisões.' : 'Cartão arquivado, fora das revisões.')
  }
  const panel = sheet(item ? 'Cartão' : 'Novo cartão', h('form', { onsubmit: save }, field('Pergunta', front), field('Resposta', back),
    h('div', { class: 'acoes' }, item && button('Excluir', remove, { kind: 'danger', icon: 'delete' }), item && button(item.archived_at ? 'Desarquivar' : 'Arquivar', shelve, { icon: 'archive' }), h('button', { class: 'btn btn-primary' }, 'Salvar'))))
}
