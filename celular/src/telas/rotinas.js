// As rotinas do computador: um toque abre os programas, acerta o som e o papel de parede e fala com o Discord, o OBS e a casa.
import { fold } from '../adicionar.js'
import { ask, ready } from '../pc.js'
import { button, card, confirm, empty, field, h, icon, iconButton, input, select, sheet, toast } from '../tela.js'
import { chosen } from './controle.js'

export const [title, tab, parent, still] = ['Rotinas', 'mais', 'mais', true]
const NEW = { id: '', name: '', icon: 'routine', programs: [], volume: null, wallpaper: null, scene: '', record: '', mic: '', home: [] }
let screen = null
export const actions = () => chosen() && iconButton('Nova rotina', 'plus', () => screen?.edit(NEW))

export function render(place) {
  const root = h('div', {})
  place.append(root)
  const problems = new Map() // O que não funcionou da última vez, por rotina.
  let state = { routines: [] }
  const act = async (data) => { state = await ask('POST', 'rotinas', data); draw() }
  const options = () => ask('GET', 'rotinas/opcoes')

  async function run(item) {
    problems.delete(item.id)
    const answer = await ask('POST', 'rotinas', { action: 'run', id: item.id })
    if (answer.problems.length) problems.set(item.id, answer.problems)
    else toast(`${item.name}: tudo pronto.`)
    draw()
  }
  const edit = async (item) => form(item, await options(), act)
  const remove = async (item) => {
    if (await confirm(`Apagar ${item.name}?`, 'Só a rotina some. Os programas e os aparelhos continuam como estão.', 'Apagar')) await act({ action: 'remove', id: item.id })
  }
  async function model(index) {
    const found = await options()
    const chosenModel = found.models[index]
    const names = new Set(chosenModel.programs.map(fold))
    form({ ...NEW, ...chosenModel, programs: found.programs.filter((item) => names.has(fold(item.name))) }, found, act)
  }

  function draw() {
    if (!state.routines.length) {
      root.replaceChildren(empty('routine', 'Nenhuma rotina ainda', `Um toque prepara ${chosen().name}. Comece por uma destas e escolha os programas antes de salvar.`,
        h('div', { class: 'acoes' }, button('Modo jogo', () => model(0), { icon: 'gamepad', kind: 'primary' }), button('Modo estudo', () => model(1), { icon: 'notebook', kind: 'primary' }))))
      return
    }
    root.replaceChildren(h('p', { class: 'dica' }, `Um toque prepara ${chosen().name}.`), ...state.routines.map((item) => card(
      h('div', { class: 'rotina' }, icon(item.icon), h('div', {}, h('h2', {}, item.name), h('p', { class: 'linha-detalhe mb-0' }, item.summary))),
      problems.has(item.id) && h('div', { class: 'mt-2', role: 'alert' }, h('p', { class: 'mb-1 fw-semibold' }, 'O resto foi feito, mas isto não funcionou:'), problems.get(item.id).map((text) => h('p', { class: 'mb-1' }, text))),
      h('div', { class: 'acoes' }, button('Usar', () => run(item), { icon: 'play', kind: 'primary', 'aria-label': `Usar ${item.name}` }),
        iconButton(`Editar ${item.name}`, 'edit', () => edit(item)), iconButton(`Apagar ${item.name}`, 'delete', () => remove(item))))))
  }

  screen = { edit }
  ready(root, 'routine', () => ask('GET', 'rotinas'), (first) => { state = first; draw() })
  return () => { screen = null }
}

/** O mesmo painel cria e edita. Os programas e papéis são os que o computador ofereceu. */
function form(item, options, act) {
  const name = input({ value: item.name, maxlength: 40, placeholder: 'Como Modo jogo' })
  let picture = item.icon
  const drawings = h('div', { class: 'opcoes', role: 'group', 'aria-label': 'Desenho' })
  const pick = () => drawings.replaceChildren(...options.icons.map(([key, text]) =>
    h('button', { type: 'button', class: 'opcao', 'aria-label': text, 'aria-pressed': String(key === picture), onclick: () => { picture = key; pick() } }, icon(key, 22))))
  pick()

  let level = item.volume ?? 50
  const value = h('span', { class: 'estado' })
  const bar = h('input', { type: 'range', min: 0, max: 100, value: level, 'aria-label': 'Volume do computador', oninput: () => { level = Number(bar.value); tell() } })
  const change = h('input', { type: 'checkbox', class: 'form-check-input', checked: item.volume !== null, onchange: () => tell() })
  const tell = () => { bar.hidden = !change.checked; value.textContent = change.checked ? `${level}%` : '' }
  tell()

  let paper = item.wallpaper
  const papers = [...options.wallpapers, ...(paper && !options.wallpapers.some((one) => one.id === paper.id) ? [paper] : [])]
  const paperButton = button('', () => choosePaper(), { icon: 'image', class: 'btn btn-secondary w-100', disabled: !papers.length })
  const showPaper = () => paperButton.lastChild.replaceWith(paper ? paper.title : papers.length ? 'Não mudar' : 'Precisa do Wallpaper Engine')
  showPaper()
  const choosePaper = () => {
    const panel = sheet('Papel de parede', searchList([{ id: '', title: 'Não mudar' }, ...papers], (one) => one.title, 'Procurar papel de parede', (one) =>
      h('button', { type: 'button', class: 'linha', 'aria-pressed': String((paper?.id ?? '') === one.id), onclick: () => { paper = one.id ? one : null; showPaper(); panel.close() } }, h('span', { class: 'linha-texto' }, one.title))))
  }

  const wanted = new Map(item.programs.map((one) => [one.id, one]))
  const programs = [...wanted.values(), ...options.programs.filter((one) => !wanted.has(one.id))]
  const many = h('h2', { class: 'secao' })
  const count = () => { many.textContent = `Programas que abrem${wanted.size ? ` (${wanted.size})` : ''}` }
  count()
  const list = searchList(programs, (one) => one.name, 'Procurar programa', (one) => h('label', { class: 'linha escolha' },
    h('input', { type: 'checkbox', class: 'form-check-input', checked: wanted.has(one.id), onchange: (event) => { event.target.checked ? wanted.set(one.id, one) : wanted.delete(one.id); count() } }), one.name))

  const live = options.home && liveSteps(item, options) // Um computador antigo não conhece estes passos.

  const problem = h('p', { class: 'atrasada', role: 'alert' })
  const { close } = sheet(item.id ? 'Editar rotina' : 'Nova rotina', h('form', { onsubmit: async () => {
    problem.textContent = ''
    try {
      await act({ action: 'save', id: item.id, name: name.value, icon: picture, programs: [...wanted.keys()], volume: change.checked ? level : null, wallpaper: paper?.id ?? '', ...live?.values() })
      close()
      toast('Rotina guardada.')
    } catch (error) {
      problem.textContent = error.message
    }
  } }, field('Nome', name), drawings,
  h('label', { class: 'escolha' }, change, h('span', { class: 'flex-grow-1' }, 'Mudar o volume'), value), bar,
  h('h2', { class: 'secao' }, 'Papel de parede'), paperButton, live?.parts, many, list,
  h('div', { class: 'rodape-painel' }, problem, h('button', { class: 'btn btn-primary w-100' }, 'Salvar'))))
}

/** O microfone do Discord, o OBS e a casa. O que já estava escolhido continua, mesmo desconectado agora. */
function liveSteps(item, options) {
  const step = (label, connected, choices, value) => {
    const off = !connected && !value
    const control = select([['', off ? 'Conecte antes, no computador' : 'Não mudar'], ...choices], value)
    control.disabled = off
    return [control, field(label, control)]
  }
  const scenes = [...new Set([...options.scenes, item.scene].filter(Boolean))]
  const [mic, micField] = step('Microfone do Discord', options.discord, [['mute', 'Desligar'], ['unmute', 'Ligar']], item.mic)
  const [scene, sceneField] = step('Cena do OBS', options.obs, scenes.map((name) => [name, name]), item.scene)
  const [record, recordField] = step('Gravação do OBS', options.obs, [['start', 'Começar a gravar'], ['stop', 'Parar de gravar']], item.record)

  const wanted = new Map(item.home.map((one) => [one.id, one.on]))
  const devices = [...item.home, ...options.home.filter((one) => !wanted.has(one.id))]
  const open = button('', () => sheet('Casa', searchList(devices, (one) => one.name, 'Procurar aparelho', (one) => {
    const choices = one.id.startsWith('scene.') ? [['on', 'Usar']] : [['on', 'Ligar'], ['off', 'Desligar']]
    const control = select([['', 'Não mudar'], ...choices], wanted.has(one.id) ? (wanted.get(one.id) ? 'on' : 'off') : '')
    control.setAttribute('aria-label', one.name)
    control.classList.add('w-auto')
    control.addEventListener('change', () => { control.value ? wanted.set(one.id, control.value === 'on') : wanted.delete(one.id); tell() })
    return h('div', { class: 'linha' }, h('span', { class: 'linha-texto' }, one.name), control)
  })), { icon: 'lamp', class: 'btn btn-secondary w-100', disabled: !devices.length })
  const tell = () => open.lastChild.replaceWith(!devices.length ? 'Conecte antes, no computador' : wanted.size ? `${wanted.size} ${wanted.size === 1 ? 'escolhido' : 'escolhidos'}` : 'Não mudar')
  tell()
  return {
    parts: [h('h2', { class: 'secao' }, 'Casa'), h('div', { class: 'mb-3' }, open), micField, sceneField, recordField],
    values: () => ({ mic: mic.value, scene: scene.value, record: record.value, home: [...wanted].map(([id, on]) => ({ id, on })) }),
  }
}

/** Uma lista com busca. O que foi marcado continua marcado enquanto se procura. */
function searchList(items, nameOf, placeholder, draw) {
  const rows = items.map((item) => [fold(nameOf(item)), draw(item)])
  const nothing = h('p', { class: 'dica', hidden: true }, 'Nada com este nome.')
  const search = input({ type: 'search', placeholder, 'aria-label': placeholder, class: 'form-control mb-2', oninput: () => {
    let seen = 0
    for (const [name, row] of rows) if (!(row.hidden = !name.includes(fold(search.value)))) seen += 1
    nothing.hidden = seen > 0
  } })
  // Enter na busca não salva a rotina.
  search.addEventListener('keydown', (event) => event.key === 'Enter' && event.preventDefault())
  return h('div', {}, search, nothing, h('div', { class: 'lista rolar' }, rows.map(([, row]) => row)))
}
