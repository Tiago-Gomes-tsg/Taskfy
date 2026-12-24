// Os jogos da Steam do computador. Eles abrem lá, e não no celular.
import { fold } from '../adicionar.js'
import { ask, picture, ready } from '../pc.js'
import { chips, empty, formatSize, h, input, longList, row, sheet, button, toast } from '../tela.js'
import { chosen } from './controle.js'

export const [title, tab, parent, still] = ['Jogos', 'mais', 'mais', true]
let search = ''
let view = 'installed'

export function played(game) {
  const hours = game.minutes / 60
  return [
    game.minutes > 0 && `${hours.toLocaleString('pt-BR', { maximumFractionDigits: hours >= 10 ? 0 : 1 })} h jogadas`,
    game.last_played > 0 && `última vez em ${new Date(game.last_played * 1000).toLocaleDateString('pt-BR')}`,
  ].filter(Boolean).join(' · ') || 'Ainda não jogado'
}

export function render(place) {
  const root = h('div', {})
  place.append(root)
  ready(root, 'gamepad', () => ask('GET', 'jogos'), ({ games }) => {
    if (!games.length) return void root.replaceChildren(empty('gamepad', 'Nenhum jogo', 'Os jogos instalados pela Steam no computador aparecem aqui.'))
    const list = h('div', {})
    const whole = games.some((game) => !game.installed)
    const draw = () => {
      const found = games.filter((game) => (game.installed || (whole && view === 'all')) && fold(game.name).includes(fold(search)))
      list.replaceChildren(found.length
        ? longList(found, (game) => row({ picture: picture('game', game.id, 'gamepad'), title: game.name, detail: game.installed ? played(game) : 'Não instalado', onclick: () => details(game) }))
        : empty('search', 'Nada encontrado', 'Nenhum jogo tem esse nome.'))
    }
    const bar = h('div', {})
    const choose = () => whole && bar.replaceChildren(chips('Jogos', [['installed', 'Instalados'], ['all', 'Biblioteca']], view, (key) => { view = key; choose(); draw() }))
    root.replaceChildren(h('div', { class: 'mb-2' }, input({ type: 'search', placeholder: 'Procurar jogo', 'aria-label': 'Procurar jogo', value: search, oninput: (event) => { search = event.target.value; draw() } })), bar, list)
    choose()
    draw()
  })
}

function details(game) {
  const { name } = chosen()
  const act = async (action, done) => {
    await ask('POST', 'jogos', { action, id: game.id })
    panel.close()
    toast(done)
  }
  const panel = sheet(game.name,
    h('div', { class: 'd-flex gap-3 mb-3' }, picture('game', game.id, 'gamepad', { class: 'capa grande' }),
      h('div', {}, h('p', { class: 'mb-1' }, played(game)), game.size > 0 && h('p', { class: 'text-secondary' }, formatSize(game.size)))),
    game.installed
      ? button(`Jogar em ${name}`, () => act('play', `Abrindo ${game.name} em ${name}.`), { kind: 'primary', icon: 'play', class: 'btn btn-primary w-100 mb-2' })
      : button(`Instalar em ${name}`, () => act('install', `A Steam vai perguntar em ${name} onde instalar.`), { kind: 'primary', icon: 'download', class: 'btn btn-primary w-100 mb-2' }),
    button('Abrir a loja no computador', () => act('store', `Loja aberta em ${name}.`), { class: 'btn btn-secondary w-100' }))
}
