import '../cronograma.css'
import * as conexao from '../conexao.js'
import * as cronograma from '../cronograma.js'
import * as dados from '../dados.js'
import * as ia from '../ia.js'
import { button, card, chips, confirm, count, empty, field, h, icon, iconButton, input, row, safeColor, select, sheet, toast } from '../tela.js'
import { prepare } from './conversa.js'

const { DAY, DAY_NAMES, FOCUS, KINDS, LIMITS, TIMES, clock, daysOf, duration } = cronograma
const VIEWS = [['dia', 'Dia'], ['semana', 'Semana'], ['rotina', 'Rotina'], ['materias', 'Matérias'], ['sequencias', 'Sequências']]
const YES_NO = [[0, 'Não'], [1, 'Sim']]
const STATES = { done: 'feito', due: 'falta hoje', free: 'não é dia', saved: 'falta perdoada', missed: 'não fez' }
const INTERVIEW = 'Monte o meu cronograma de estudos no Taskfy. Me entreviste, uma pergunta de cada vez, sobre a minha rotina, '
  + 'o que eu estudo e o que é o foco agora. Depois monte a semana e as minhas sequências.'
export const [title, tab, still] = ['Cronograma', 'mais', true]
export const parent = (view = 'dia') => (view === 'dia' ? 'mais' : 'cronograma')

const see = (view) => { location.hash = `#/cronograma/${view}` }
const capital = (text) => text.replace(/^./, (letter) => letter.toUpperCase())
const seen = { day: '', today: '' } // O dia aberto vale até virar o dia de verdade.
const later = new Set() // Perguntas deixadas para outra hora.

export function daysText(weekdays) {
  const known = { '0,1,2,3,4,5,6': 'todo dia', '0,1,2,3,4': 'de segunda a sexta', '5,6': 'no fim de semana' }
  return known[weekdays] ?? (daysOf(weekdays).map((day) => DAY_NAMES[day].slice(0, 3).toLowerCase()).join(', ') || 'nenhum dia')
}

/** Um foguinho com o número de dias. Apagado quando não há nada a contar. */
export const flame = (item, text = item.title) => h('span', { class: `foguinho ${item.today === 'done' ? 'aceso' : item.count && item.today === 'due' ? 'espera' : ''}`,
  'aria-label': `${item.title}, ${count(item.count, 'dia seguido', 'dias seguidos')}, ${STATES[item.today]}`, role: 'img' },
icon('flame', 22), h('strong', {}, String(item.count)), text)

// Formulários

function dayPicker(selected) {
  const chosen = new Set(daysOf(selected))
  const element = h('div', { class: 'dias-semana', role: 'group' }, DAY_NAMES.map((name, day) => {
    const one = h('button', { type: 'button', class: 'opcao', 'aria-label': name, 'aria-pressed': String(chosen.has(day)), onclick: () => {
      if (!chosen.delete(day)) chosen.add(day)
      one.setAttribute('aria-pressed', String(chosen.has(day)))
    } }, name.slice(0, 3))
    return one
  }))
  return { element, value: () => [...chosen].sort().join(',') }
}

/** Os campos de um formulário. Cada um é { key, label, kind, value, hint, options, max }. */
function form(fields) {
  const read = {}
  const parts = fields.map(({ key, label, kind = 'text', value, hint, options, max, placeholder }) => {
    if (kind === 'note') return h('p', { class: 'text-secondary' }, label)
    if (kind === 'days') {
      const picker = dayPicker(value)
      picker.element.setAttribute('aria-label', label)
      read[key] = picker.value
      return h('div', { class: 'mb-3' }, h('div', { class: 'form-label' }, label), picker.element)
    }
    if (kind === 'choice') {
      const control = select(options.map(([, text], index) => [index, text]), Math.max(0, options.findIndex(([one]) => one === value)))
      read[key] = () => options[Number(control.value)][0]
      return field(label, control, hint)
    }
    const props = { time: { type: 'time', required: true }, date: { type: 'date', required: true }, color: { type: 'color' }, number: { type: 'number', inputmode: 'numeric', min: 0, max } }[kind]
      ?? { maxlength: 60, autocomplete: 'off', placeholder }
    const control = input({ ...props, value: kind === 'time' ? clock(value) : value })
    read[key] = () => (kind === 'number' ? Number(control.value) : control.value)
    return field(label, control, hint)
  })
  return { parts, values: () => Object.fromEntries(Object.entries(read).map(([key, get]) => [key, get()])) }
}

function itemFields(kind, item = null) {
  const usual = KINDS[kind] ?? KINDS.other
  const now = (name) => (item ? item[name] : name === 'weekdays' ? usual.days : usual[name]) ?? 0
  const way = usual.travel || item?.going || item?.coming
  return [
    kind !== 'sleep' && { key: 'title', label: 'Nome', value: item?.title ?? (kind === 'other' ? '' : usual.name), placeholder: 'Ex.: aula de violão' },
    { key: 'weekdays', label: 'Dias', kind: 'days', value: now('weekdays') },
    { key: 'starts', label: usual.starts_name ?? 'Começa às', kind: 'time', value: now('starts') },
    { key: 'ends', label: usual.ends_name ?? 'Termina às', kind: 'time', value: now('ends') },
    { key: 'ready', label: usual.ready_name ?? 'Se arrumar antes (min)', kind: 'number', value: now('ready'), max: 240 },
    way && { key: 'going', label: 'Tempo de ida (min)', kind: 'number', value: now('going'), max: 240 },
    (way || kind === 'sleep' || now('coming') > 0) && { key: 'coming', label: usual.coming_name ?? 'Tempo de volta (min)', kind: 'number', value: now('coming'), max: 240 },
    usual.light && { key: 'light', label: 'Revisar uns cartões aqui', kind: 'choice', value: item?.light ?? 0, options: YES_NO },
    usual.travel && { key: 'travel_light', label: 'Revisar cartões na ida', kind: 'choice', value: item?.travel_light ?? 0, options: YES_NO },
  ].filter(Boolean)
}

export function render(place, view = 'dia') {
  const body = h('div', {})
  const views = { dia, semana, rotina, materias, sequencias }
  const started = () => cronograma.items().length > 0 || cronograma.subjects().length > 0
  let asking = view === 'perguntas'
  const parts = chips('Partes do cronograma', VIEWS, view, see)
  parts.classList.add('partes')
  const draw = () => {
    if (seen.today !== cronograma.today()) seen.day = seen.today = cronograma.today()
    parts.hidden = asking || !started()
    body.replaceChildren(...(asking ? interview() : started() ? (views[view] ?? dia)() : welcome()).filter(Boolean))
  }
  place.append(parts, body)
  // O que chega do computador aparece, menos enquanto a pessoa responde.
  const stop = dados.onChange((source) => source === 'other' && !asking && !body.querySelector('input:focus, select:focus') && draw())

  /** Faz, desenha de novo e conta o que mudou. */
  const change = (action, ...values) => async () => tell(await action(...values))
  const tell = (told) => {
    draw()
    if (Array.isArray(told)) told = told.join('. ')
    if (typeof told === 'string' && told) toast(told)
  }

  function ask(name, fields, action, save = 'Salvar', ...more) {
    const { parts: controls, values } = form(fields)
    const panel = sheet(name, h('form', { onsubmit: async () => {
      const told = await action(values())
      panel.close()
      tell(told)
    } }, controls, h('div', { class: 'acoes' }, h('button', { class: 'btn btn-primary' }, save))), ...more.map((make) => make(() => panel.close())))
  }

  function menu(name, options) {
    const panel = sheet(name, h('div', { class: 'lista' }, options.filter(Boolean).map(([text, action, about]) => row({ title: text, detail: about, onclick: async () => {
      panel.close()
      await action()
    } }))))
  }

  // O começo

  function welcome() {
    return [empty('schedule', 'O seu tempo, do jeito que ele é',
      'Responda como é a sua rotina e o que você estuda. O cronograma encaixa o estudo no tempo que sobra, cria as tarefas e acende um foguinho para cada matéria. Tudo pode ser mudado depois.',
      h('div', { class: 'acoes' }, button('Começar as perguntas', start, { kind: 'primary' }), button('Montar com a IA', askAgent, { icon: 'agent' })))]
  }

  function start() {
    asking = true
    later.clear()
    draw()
    document.getElementById('app').scrollTop = 0
  }

  function askAgent() {
    const device = ia.ready() ? 'aqui' : conexao.peers().find((peer) => peer.port)?.id
    prepare(INTERVIEW)
    location.hash = device ? `#/conversa/${device}/nova` : '#/agente'
  }

  function interview() {
    const waiting = cronograma.questions().filter((kind) => !later.has(kind.key))
    const all = cronograma.DATA.kinds.filter((kind) => kind.base).length
    const leave = (to) => async () => {
      asking = false
      if (view === to) draw()
      else see(to)
      if (cronograma.subjects().length) toast(cronograma.summary())
    }
    const top = (text) => h('div', { class: 'd-flex align-items-center mb-2' }, h('span', { class: 'flex-fill text-secondary' }, text), button('Terminar depois', leave('rotina')))
    if (waiting.length) {
      const [kind] = waiting
      const always = kind.key === 'sleep'
      const { parts: controls, values } = form(itemFields(kind.key))
      return [top(`Pergunta ${all - waiting.length + 1} de ${all}`), card(h('h2', {}, kind.question), kind.help && h('p', { class: 'text-secondary' }, kind.help),
        h('form', { onsubmit: async () => {
          await cronograma.saveItem({ kind: kind.key, ...values() })
          draw()
          document.getElementById('app').scrollTop = 0
        } }, controls, h('div', { class: 'acoes' },
          button(always ? 'Pular' : 'Não tenho', async () => {
            if (always) later.add(kind.key)
            else await cronograma.answerNo(kind.key)
            draw()
          }),
          h('button', { class: 'btn btn-primary' }, 'Salvar e continuar'))))]
    }
    const mine = [...new Set(cronograma.items().map((item) => item.title))]
    return [top('Só mais duas coisas'),
      card(h('h2', {}, 'Tem mais alguma coisa na sua semana?'), h('p', { class: 'text-secondary' }, 'Escolha o que existe na sua rotina, ou “Outra coisa” para escrever com as suas palavras.'),
        kindButtons(false), mine.length > 0 && h('p', { class: 'text-secondary mt-3 mb-0' }, `Já está na rotina: ${mine.join(', ')}.`)),
      card(h('h2', {}, 'O que você estuda?'), h('p', { class: 'text-secondary' }, 'Coloque uma matéria de cada vez. A que estiver em Foco ganha mais tempo, e as outras ficam menores.'),
        h('div', {}, cronograma.balance().map(subjectRow)),
        h('div', { class: 'acoes' }, button('Adicionar matéria', () => editSubject(), { icon: 'plus' }),
          cronograma.subjects().length > 0 && button('Ver o meu cronograma', leave('semana'), { kind: 'primary' })))]
  }

  const kindButtons = (base) => h('div', { class: 'd-flex flex-wrap gap-2' }, cronograma.DATA.kinds.filter((kind) => kind.base === base).map((kind) =>
    button(kind.name, () => addItem(kind), { icon: kind.icon })))

  const addItem = (kind) => ask(kind.question || kind.name, itemFields(kind.key), (values) => cronograma.saveItem({ kind: kind.key, ...values }), 'Adicionar')

  // Um dia

  function dia() {
    const { day, today } = seen
    const [fires, sessions] = [cronograma.streaks(), cronograma.agenda(day)]
    const go = (to) => () => { seen.day = to; draw() }
    const next = sessions.find((session) => !session.done_at && !session.skipped_at) // Só um botão chama a atenção.
    const near = cronograma.dayText(day)
    const date = `${day.slice(8)}/${day.slice(5, 7)}`
    const weekday = DAY_NAMES[cronograma.weekdayOf(day)]
    const heading = ['hoje', 'amanhã', 'ontem'].includes(near) ? `${capital(near)}, ${weekday.toLowerCase()} ${date}` : `${weekday}, ${date}`
    const parts = [...cronograma.dayItems(day).map((part) => [part.first, 0, itemLine(part)]), ...sessions.map((session) => [session.start, 1, sessionCard(session, session === next)])]
      .sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(([, , element]) => element)
    return [
      fires.length > 0 && h('button', { type: 'button', class: 'cartao foguinhos', 'aria-label': 'Ver sequências', onclick: () => see('sequencias') }, fires.map((item) => flame(item))),
      h('div', { class: 'd-flex align-items-center mb-2' }, iconButton('Dia anterior', 'left', go(cronograma.shift(day, -1))),
        h('h2', { class: 'flex-fill text-center m-0', 'aria-live': 'polite' }, heading), iconButton('Próximo dia', 'right', go(cronograma.shift(day, 1)))),
      day !== today && button('Voltar para hoje', go(today), { class: 'btn btn-secondary w-100 mb-3' }),
      !cronograma.subjects().length ? card(h('p', {}, 'Falta dizer o que você estuda.'), button('Adicionar matéria', () => editSubject(), { kind: 'primary', icon: 'plus' }))
        : cronograma.questions().length > 0 && card(h('p', {}, 'Ainda há perguntas sobre a sua rotina.'), button('Responder', start, { kind: 'primary' })),
      day >= today && cronograma.paused(day) && h('p', { class: 'text-secondary' }, 'Este dia está em pausa: não há estudo e nenhuma sequência se perde.'),
      h('div', { class: 'linha-do-dia' }, parts),
      ...cronograma.calledOff(day).map((item) => h('div', { class: 'd-flex align-items-center text-secondary' }, h('span', { class: 'flex-fill' }, `${item.title}: neste dia não tem`), button('Desfazer', change(cronograma.undoDate, item.uid)))),
      !sessions.length && h('p', { class: 'vazio' }, 'Nenhum estudo marcado para este dia. Descansar também faz parte.'),
      h('div', { class: 'acoes' }, day >= today && button('Surgiu um compromisso', addDate, { icon: 'plus' }),
        day <= today && cronograma.subjects().length > 0 && button('Estudei fora do plano', recordStudy, { icon: 'check' })),
    ]
  }

  function itemLine(part) {
    const { item } = part
    let when = `${clock(((part.first % DAY) + DAY) % DAY)} às ${clock(part.last % DAY)}`
    if (part.first < 0) when = `até ${clock(part.last)}`
    else if (part.last > DAY) when = `desde ${clock(part.first)}`
    const about = [when]
    if (part.first >= 0 && part.start !== part.first) about.push(`${part.kind === 'sleep' ? 'desacelera' : item.ready ? 'começa a se arrumar' : 'sai'} às ${clock(((part.start % DAY) + DAY) % DAY)}`)
    if (item.coming && part.kind !== 'sleep') about.push(`volta às ${clock(part.end % DAY)}`)
    if (part.changed) about.push('só neste dia')
    return row({ title: part.title, detail: about.join(', '), onclick: seen.day >= seen.today ? () => itemMenu(part) : null })
  }

  function itemMenu(part) {
    const { item } = part
    const date = `${seen.day.slice(8)}/${seen.day.slice(5, 7)}`
    menu(part.title, [
      ['Outro horário só neste dia', () => ask(`${part.title} em ${date}`, [
        { key: 'starts', label: 'Começa às', kind: 'time', value: ((part.first % DAY) + DAY) % DAY }, { key: 'ends', label: 'Termina às', kind: 'time', value: part.last % DAY },
        { kind: 'note', label: 'Só este dia muda. Se um estudo ficar no caminho, ele acha outro lugar.' },
      ], ({ starts, ends }) => cronograma.changeDate(item.uid, seen.day, starts, ends))],
      part.changed && ['Voltar ao de sempre', change(cronograma.undoDate, item.uid)],
      (!item.day || item.replaces) && ['Neste dia não tem', change(cronograma.changeDate, item.uid, seen.day)],
      !item.day && ['Mudar em todas as semanas', () => editItem(item)],
    ])
  }

  const addDate = () => ask('Surgiu um compromisso', [
    { key: 'title', label: 'O que é', value: '', placeholder: 'Ex.: dentista' }, { key: 'day', label: 'Dia', kind: 'date', value: seen.day },
    { key: 'starts', label: 'Começa às', kind: 'time', value: 14 * 60 }, { key: 'ends', label: 'Termina às', kind: 'time', value: 15 * 60 },
  ], (values) => cronograma.addDate(values.title, values.day, values.starts, values.ends), 'Adicionar')

  const recordStudy = () => {
    const options = cronograma.subjects().map((item) => [item.uid, item.name])
    ask('Estudei fora do plano', [
      { key: 'subject', label: 'Matéria', kind: 'choice', value: options[0][0], options }, { key: 'minutes', label: 'Quanto tempo (min)', kind: 'number', value: 30, max: 1440 },
      { key: 'day', label: 'Dia', kind: 'date', value: seen.day },
    ], (values) => cronograma.record(values.subject, values.minutes, values.day))
  }

  function sessionCard(session, next) {
    const { today } = seen
    const late = session.day < today
    const loose = session.mark.startsWith('x')
    const about = session.kind === 'gym' ? [] : loose ? [duration(session.done_minutes)] : [`${clock(session.start)} às ${clock(session.start + session.minutes)}`,
      session.done_at && session.done_minutes && session.done_minutes !== session.minutes ? `${duration(session.done_minutes)} estudados` : duration(session.minutes)]
    if (session.day !== session.planned_day) about.push(`era ${cronograma.dayText(session.planned_day)}`)
    if (session.done_at || session.skipped_at || late) about.push(session.done_at ? 'feito' : session.skipped_at ? 'pulado' : 'não feito')
    const name = cronograma.titleOf(session)
    const open = !session.done_at && !session.skipped_at
    const focus = async () => { location.hash = `#/foco/${await cronograma.taskFor(session.mark)}` }
    return h('section', { class: `cartao estudo${open ? '' : ' feita'}`, style: `--cor:${safeColor(dados.find(session.subject_id)?.color)}` },
      h('div', { class: 'd-flex align-items-start' }, h('div', { class: 'flex-fill' }, h('h2', { class: 'linha-titulo' }, name), h('p', { class: 'text-secondary mb-0' }, about.join(', '))),
        open && iconButton(`Mais ações de ${name}`, 'more', () => sessionMenu(session))),
      h('div', { class: 'acoes' }, !open ? button('Desfazer', change(cronograma.reopen, session.mark)) : session.day <= today && [
        session.day === today && (session.kind === 'cards' ? button('Revisar', () => { location.hash = '#/revisar/todos/rever' }, { icon: 'cards' }) : button('Focar', focus, { icon: 'play' })),
        button('Feito', async () => { await cronograma.finish(session.mark); draw() }, { kind: next ? 'primary' : 'secondary', icon: 'check' })]))
  }

  function sessionMenu(session) {
    const { today } = seen
    const tomorrow = cronograma.shift(today, 1)
    const move = (day) => change(cronograma.move, session.mark, day)
    const name = cronograma.titleOf(session)
    menu(name, [
      ...(session.day >= today ? [15, 30, 60].map((minutes) => [`Atrasar ${duration(minutes)}`, change(cronograma.delay, session.mark, minutes)]) : []),
      session.day !== today && ['Passar para hoje', move(today)],
      session.day !== tomorrow && ['Passar para amanhã', move(tomorrow)],
      ['Escolher dia e hora', () => ask(name, [
        { key: 'day', label: 'Dia', kind: 'date', value: session.day < today ? today : session.day }, { key: 'start', label: 'Começa às', kind: 'time', value: session.start },
        { key: 'minutes', label: 'Duração (min)', kind: 'number', value: session.minutes, max: 720 }, { kind: 'note', label: 'Só esta vez. Para mudar toda semana, use a parte Semana.' },
      ], async (values) => {
        const over = cronograma.crossing(values.day, cronograma.minutesOf(values.start), values.minutes, session.mark).filter((text) => text.includes(' às '))
        const told = await cronograma.move(session.mark, values.day, values.start, values.minutes)
        return [...told, ...over.map((text) => `Ficou por cima de ${text}`)]
      })],
      session.day <= today && ['Fiz, mas em outro tempo', () => ask(name, [{ key: 'minutes', label: 'Quanto tempo (min)', kind: 'number', value: session.minutes, max: 1440 }], ({ minutes }) => cronograma.finish(session.mark, minutes))],
      ['Pular', change(cronograma.skip, session.mark)],
    ])
  }

  // A semana

  function semana() {
    const names = new Map(cronograma.subjects().map((item) => [item.uid, item]))
    const all = cronograma.blocks()
    const first = Math.min(6 * 60, ...all.map((block) => Math.floor(block.start / 60) * 60))
    const top = (minute) => `${((Math.max(first, minute) - first) * 100) / (DAY - first)}%`
    const piece = (day, start, end, color) => end > first && h('i', { style: `grid-column:${day + 1} / ${day + 2};top:${top(start)};bottom:calc(100% - ${top(end)});${color ? `background:${color}` : ''}` })
    const busy = cronograma.items().flatMap((item) => daysOf(item.weekdays).flatMap((day) => {
      const length = (item.ends - item.starts + DAY) % DAY
      const begin = item.kind === 'sleep' ? item.ends - length : item.starts
      const [from, to] = [day * DAY + begin - item.going, day * DAY + begin + length + (item.kind === 'sleep' ? 0 : item.coming)]
      const found = []
      for (let at = from; at < to; at = (Math.floor(at / DAY) + 1) * DAY) { // O que passa da meia-noite segue no dia seguinte.
        const base = Math.floor(at / DAY) * DAY
        found.push(piece(((base / DAY) + 7) % 7, at - base, Math.min(to - base, DAY)))
      }
      return found
    }))
    const nameOf = (block) => (block.kind === 'free' ? 'Livre' : `${block.kind === 'cards' ? 'Cartões: ' : ''}${names.get(block.subject_id)?.name ?? ''}`)
    return [
      h('p', {}, cronograma.summary()),
      h('div', { class: 'semana-nomes', 'aria-hidden': 'true' }, DAY_NAMES.map((name) => h('span', {}, name.slice(0, 3).toLowerCase()))),
      h('div', { class: 'semana mb-3', 'aria-hidden': 'true' }, busy, all.filter((block) => block.kind !== 'free').map((block) => piece(block.weekday, block.start, block.start + block.minutes, safeColor(names.get(block.subject_id)?.color)))),
      h('div', { class: 'acoes' }, button('Novo horário', () => editBlock(), { icon: 'plus' }), button('Ajustes', editRoutine, { icon: 'settings' }), button('Montar de novo', rebuild, { icon: 'routine' })),
      ...DAY_NAMES.flatMap((name, day) => {
        const mine = all.filter((block) => block.weekday === day)
        return mine.length ? [h('h2', { class: 'secao' }, name), h('div', { class: 'lista' }, mine.map((block) => row({
          name: 'book', color: block.kind === 'free' ? null : names.get(block.subject_id)?.color, title: nameOf(block),
          detail: `${clock(block.start)}, ${duration(block.minutes)}${block.fixed && block.kind !== 'free' ? ', posto por você' : ''}`, onclick: () => editBlock(block),
        })))] : []
      }),
    ]
  }

  async function editBlock(block = null) {
    if (block?.kind === 'free') {
      const sure = await confirm('Horário livre', `Você deixou ${DAY_NAMES[block.weekday].toLowerCase()} às ${clock(block.start)} sem estudo. Quer deixar o cronograma usar esse horário de novo?`, 'Usar de novo')
      return sure && change(cronograma.releaseBlock, block.uid)()
    }
    const options = cronograma.subjects().map((item) => [item.uid, item.name])
    if (!options.length) return editSubject()
    const leave = (action) => (close) => async () => {
      close()
      tell(await action(block.uid))
    }
    return ask('Estudo de toda semana', [
      { key: 'subject_id', label: 'Matéria', kind: 'choice', value: block?.subject_id ?? options[0][0], options },
      { key: 'weekday', label: 'Dia', kind: 'choice', value: block?.weekday ?? 0, options: DAY_NAMES.map((name, day) => [day, name]) },
      { key: 'start', label: 'Começa às', kind: 'time', value: block?.start ?? 19 * 60 },
      { key: 'minutes', label: 'Duração (min)', kind: 'number', value: block?.minutes ?? cronograma.routine().block_minutes, max: 720 },
      { key: 'kind', label: 'O que fazer', kind: 'choice', value: block?.kind ?? 'study', options: [['study', 'Estudar'], ['cards', 'Só revisar cartões']] },
    ], (values) => cronograma.saveBlock(values, block?.uid), 'Salvar',
    ...(block ? [(close) => h('div', { class: 'acoes' }, button('Tirar da semana', leave(cronograma.freeBlock)(close), { kind: 'danger', icon: 'delete' }),
      block.fixed > 0 && button('Deixar o cronograma escolher', leave(cronograma.releaseBlock)(close)))] : []))
  }

  function rebuild() {
    const mine = cronograma.blocks().filter((block) => block.fixed).length
    if (!mine) return change(cronograma.rebuild)()
    return ask('Montar a semana de novo', [{ key: 'everything', label: 'O que você mudou à mão', kind: 'choice', value: false, options: [[false, `Manter (${mine})`], [true, 'Refazer também']] }],
      ({ everything }) => cronograma.rebuild(everything), 'Montar')
  }

  function editRoutine() {
    const now = cronograma.routine()
    ask('Como você gosta de estudar', [
      ...Object.entries(LIMITS).map(([key, item]) => ({ key, label: `${item.name}${item.unit ? ` (${item.unit})` : ''}`, kind: 'number', value: now[key], max: item.max, hint: item.help })),
      { key: 'best_time', label: 'Quando você rende mais', kind: 'choice', value: now.best_time, options: TIMES }, { key: 'rest_days', label: 'Dias de descanso', kind: 'days', value: now.rest_days },
      { key: 'make_tasks', label: 'Criar as tarefas sozinho', kind: 'choice', value: now.make_tasks, options: YES_NO },
    ], (values) => cronograma.saveRoutine(values))
  }

  // Rotina

  function rotina() {
    const waiting = cronograma.questions().length
    const short = (day) => `${day.slice(8)}/${day.slice(5, 7)}`
    return [
      h('p', { class: 'text-secondary' }, 'O estudo só entra no tempo que sobra daqui.'),
      waiting > 0 && button(`Responder (${waiting})`, start, { kind: 'primary', class: 'btn btn-primary w-100 mb-3' }),
      ...cronograma.pauses().filter((pause) => pause.last_day >= seen.today).map((pause) => card(h('p', {}, `${pause.reason || 'Pausa'}, de ${short(pause.first_day)} a ${short(pause.last_day)}`),
        button('Cancelar pausa', change(cronograma.removePause, pause.uid)))),
      h('div', { class: 'lista' }, cronograma.items().map((item) => row({ name: KINDS[item.kind]?.icon ?? 'edit', title: item.title, detail: itemText(item), onclick: () => editItem(item) }))),
      button('Pausar para férias', addPause, { icon: 'pause', class: 'btn btn-secondary w-100 mt-3' }),
      h('h2', { class: 'secao' }, 'Adicionar à rotina'), kindButtons(true), h('div', { class: 'mt-2' }, kindButtons(false)),
    ]
  }

  function itemText(item) {
    const sleep = item.kind === 'sleep'
    return [`${clock(item.starts)} às ${clock(item.ends)}`, daysText(item.weekdays), item.ready && `${duration(item.ready)} ${sleep ? 'para desacelerar' : 'para se arrumar'}`,
      item.going && `${duration(item.going)} de ida`, item.coming && `${duration(item.coming)} ${sleep ? 'para começar o dia' : 'de volta'}`, (item.light || item.travel_light) && 'com revisão de cartões'].filter(Boolean).join(', ')
  }

  const editItem = (item) => ask(item.title, itemFields(item.kind, item), (values) => cronograma.saveItem(values, item.uid), 'Salvar',
    (close) => button('Tirar da rotina', async () => {
      if (!await confirm(`Tirar ${item.title}?`, 'O horário volta a ficar livre para o estudo.', 'Tirar')) return
      close()
      tell(await cronograma.removeItem(item.uid))
    }, { kind: 'danger', icon: 'delete', class: 'btn btn-danger w-100 mt-2' }))

  const addPause = () => ask('Pausar o cronograma', [
    { key: 'first', label: 'Primeiro dia', kind: 'date', value: seen.today }, { key: 'last', label: 'Último dia', kind: 'date', value: seen.today },
    { key: 'reason', label: 'Motivo', value: '', placeholder: 'Férias, doença, feriado' }, { kind: 'note', label: 'Nesses dias não há tarefas de estudo e nenhuma sequência se perde.' },
  ], (values) => cronograma.addPause(values.first, values.last, values.reason), 'Pausar')

  // Matérias

  function materias() {
    const parts = cronograma.balance()
    if (!parts.length) return [empty('book', 'O que você estuda?', 'Coloque cada matéria e diga qual é o foco. Ela ganha mais tempo, e as outras diminuem.', button('Adicionar matéria', () => editSubject(), { kind: 'primary', icon: 'plus' }))]
    return [h('p', {}, cronograma.summary()), h('div', { class: 'lista' }, parts.map(subjectRow)),
      button('Nova matéria', () => editSubject(), { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100 mt-3' })]
  }

  function subjectRow({ subject, minutes, count: studies }) {
    const time = !subject.focus ? 'fora do cronograma por enquanto' : minutes ? `${duration(minutes)} por semana, em ${count(studies, 'estudo', 'estudos')}` : 'não coube na semana'
    return row({ name: 'book', color: subject.color, title: subject.name, detail: `${FOCUS.find(([value]) => value === subject.focus)[1]}, ${time}`, onclick: () => editSubject(subject) })
  }

  function editSubject(subject = null) {
    const linked = (kind) => [[null, 'Nenhum'], ...dados.list(kind).sort((a, b) => a.name.localeCompare(b.name, 'pt-BR')).map((item) => [item.uid, item.name])]
    const [books, decks] = [linked('notebook'), linked('deck')]
    ask(subject?.name ?? 'Nova matéria', [
      { key: 'name', label: 'Matéria', value: subject?.name ?? '', placeholder: 'Ex.: matemática' },
      { key: 'focus', label: 'Quanto importa agora', kind: 'choice', value: subject?.focus ?? 2, options: FOCUS },
      { key: 'weekdays', label: 'Dias em que pode cair', kind: 'days', value: subject?.weekdays ?? cronograma.EVERY_DAY },
      { key: 'minutes', label: 'Cada estudo (min)', kind: 'number', value: subject?.minutes ?? 0, max: 240, hint: '0 usa o tempo de sempre.' },
      { key: 'weekly_minutes', label: 'Por semana (min)', kind: 'number', value: subject?.weekly_minutes ?? 0, max: 5000, hint: '0 deixa o cronograma dividir pelo foco.' },
      ...(subject ? [{ key: 'color', label: 'Cor', kind: 'color', value: subject.color }] : []),
      ...(books.length > 1 ? [{ key: 'notebook_id', label: 'Caderno', kind: 'choice', value: subject?.notebook_id ?? null, options: books }] : []),
      ...(decks.length > 1 ? [{ key: 'deck_id', label: 'Cartões', kind: 'choice', value: subject?.deck_id ?? null, options: decks }] : []),
    ], (values) => cronograma.saveSubject(values, subject?.uid), 'Salvar',
    ...(subject ? [(close) => button('Tirar matéria', async () => {
      if (!await confirm(`Tirar ${subject.name}?`, 'Ela sai do cronograma. O que você já estudou fica guardado, e volta se você a adicionar de novo.', 'Tirar')) return
      close()
      tell(await cronograma.removeSubject(subject.uid))
    }, { kind: 'danger', icon: 'delete', class: 'btn btn-danger w-100 mt-2' })] : []))
  }

  // Sequências

  function sequencias() {
    const all = cronograma.streaks({ hidden: true })
    const [shown, off] = [all.filter((item) => item.rule.active), all.filter((item) => !item.rule.active)]
    return [
      h('p', { class: 'text-secondary' }, 'Dia que não é da matéria e dia de descanso nunca apagam o foguinho.'),
      !shown.length && h('p', { class: 'vazio' }, 'As sequências aparecem quando o cronograma tiver um estudo, ou quando a academia tiver dias marcados.'),
      ...shown.map(streakCard),
      button('Treinei hoje', change(cronograma.recordGym), { icon: 'dumbbell', class: 'btn btn-secondary w-100' }),
      off.length > 0 && h('h2', { class: 'secao' }, 'Desligadas'),
      off.length > 0 && h('div', { class: 'd-flex flex-wrap gap-2' }, off.map((item) => button(item.title, change(cronograma.setStreak, item.key, { active: true }), { icon: 'plus' }))),
    ]
  }

  function streakCard(item) {
    const { rule } = item
    const about = [{ done: 'Hoje já conta', due: 'Falta o de hoje', free: 'Hoje não é dia' }[item.today], `recorde de ${count(item.best, 'dia', 'dias')}`, daysText(rule.weekdays),
      rule.grace > 0 && (item.grace ? `perdoa mais ${item.grace} nesta semana` : 'já usou o perdão desta semana'), rule.minutes > 0 && `mínimo de ${duration(rule.minutes)}`]
    return card(h('div', { class: 'd-flex align-items-center' }, h('h2', { class: 'flex-fill m-0' }, item.title), iconButton(`Ajustar a sequência de ${item.title}`, 'settings', () => editStreak(item))),
      flame(item, item.count === 1 ? 'dia seguido' : 'dias seguidos'),
      h('div', { class: 'ultimos', role: 'img', 'aria-label': `${count(item.recent.filter((day) => day.state === 'done').length, 'dia feito', 'dias feitos')} nos últimos ${item.recent.length}` },
        item.recent.map((day) => h('span', { class: day.state }, day.state === 'done' && icon('flame', 18)))),
      h('p', { class: 'text-secondary mb-0' }, about.filter(Boolean).join(', ')))
  }

  const editStreak = (item) => ask(`Sequência: ${item.title}`, [
    { key: 'follows', label: 'Dias que contam', kind: 'choice', value: item.rule.follows, options: [[1, `Seguir os dias ${item.key === 'gym' ? 'da academia' : 'do cronograma'}`], [0, 'Escolher aqui']] },
    { key: 'weekdays', label: 'Escolher', kind: 'days', value: item.rule.weekdays }, { key: 'grace', label: 'Faltas perdoadas por semana', kind: 'number', value: item.rule.grace, max: 6 },
    { key: 'minutes', label: 'Mínimo no dia (min)', kind: 'number', value: item.rule.minutes, max: 600, hint: '0 aceita qualquer tempo.' },
    { key: 'active', label: 'Mostrar esta sequência', kind: 'choice', value: item.rule.active, options: YES_NO },
  ], ({ follows, weekdays, ...rest }) => {
    if (!follows && !weekdays) throw new Error('Escolha pelo menos um dia da semana.')
    return cronograma.setStreak(item.key, { ...rest, ...(follows ? { follows: true } : { weekdays }) })
  })

  draw()
  return stop
}
