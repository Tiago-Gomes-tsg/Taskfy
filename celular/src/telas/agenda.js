// A Google Agenda e os e-mails importantes, direto deste celular.
import * as dados from '../dados.js'
import * as google from '../google.js'
import * as persona from '../persona.js'
import { ponte } from '../ponte.js'
import { isPublic } from '../versao.js'
import { button, card, confirm, field, h, iconButton, input, row, select, sheet, textarea, toast } from '../tela.js'
import { addDays, dayKey, formatDay, localIso } from '../tempo.js'

export const [title, tab, parent] = ['Agenda e e-mails', 'mais', 'mais']
const WHOLE = 0 // A duração que quer dizer o dia todo.
const LENGTHS = [[30, '30 minutos'], [60, '1 hora'], [90, '1 hora e meia'], [120, '2 horas'], [180, '3 horas'], [WHOLE, 'O dia todo']]
const PARTS = [
  ['calendar', 'Agenda', 'Ver, criar e mudar eventos da sua agenda principal. O Taskfy não apaga eventos nem convida pessoas.'],
  ['mail', 'E-mails importantes', 'Ver só quem mandou e o assunto. O Taskfy não lê o texto, não envia e não apaga e-mails.'],
]
const two = (number) => String(number).padStart(2, '0')
const clock = (date) => `${two(date.getHours())}:${two(date.getMinutes())}`
const upper = (text) => text.replace(/^./, (letter) => letter.toUpperCase())
const again = () => window.dispatchEvent(new HashChangeEvent('hashchange'))
const visit = (url) => { if (/^https:\/\//.test(url)) window.open(url, '_blank', 'noopener') }

export const actions = () => google.connected() && [
  google.can('calendar') && iconButton('Novo evento', 'plus', () => editEvent()),
  iconButton('Conta do Google', 'more', account),
]

export function render(place) {
  if (!google.connected()) return place.append(connection())
  const status = h('p', { class: 'dica', role: 'status' })
  const agenda = h('div', {})
  const mail = h('div', {})
  place.append(status, agenda, mail)
  let open = true
  const draw = (problems, waiting) => {
    if (!open) return
    if (!google.connected()) return again() // O acesso foi retirado no Google.
    status.textContent = waiting ? 'Vendo…' : ''
    if (google.can('calendar')) agenda.replaceChildren(...days(google.kept(), problems.calendar))
    if (google.can('mail')) mail.replaceChildren(...mails(google.keptMail(), problems.mail))
  }
  draw({}, true)
  google.look().then((problems) => draw(problems))
  return () => { open = false }
}

const trouble = (text) => h('p', { class: 'dica', role: 'alert' }, text)

export function hours(event, day) {
  if (event.allDay) return 'Dia todo'
  const [starts, ends] = [event.start, event.end].map((moment) => dayKey(moment) === dayKey(day))
  if (starts && ends) return `${clock(event.start)} às ${clock(event.end)}`
  return starts ? `Desde ${clock(event.start)}` : ends ? `Até ${clock(event.end)}` : 'Dia todo'
}

function days(kept, problem) {
  const now = new Date()
  const found = kept ? Array.from({ length: google.DAYS }, (_, ahead) => addDays(now, ahead)).flatMap((day) => {
    const list = kept.list.filter((event) => google.isOn(event, day))
    return list.length ? [h('h2', { class: 'secao' }, `${upper(formatDay(day))}, ${two(day.getDate())}/${two(day.getMonth() + 1)}`),
      h('div', { class: 'lista' }, list.map((event) => row({
        name: 'calendar', title: event.title, detail: [hours(event, day), event.place].filter(Boolean).join(', '), onclick: () => editEvent(event),
      })))] : []
  }) : []
  return [
    problem && trouble(kept ? `${problem} Esta é a agenda vista ${formatDay(new Date(kept.seen))} às ${clock(new Date(kept.seen))}.` : problem),
    ...found, kept && !found.length && h('p', { class: 'vazio' }, 'Nenhum compromisso nos próximos sete dias.'),
  ].filter(Boolean)
}

function mails(kept, problem) {
  return [
    h('h2', { class: 'secao' }, 'E-mails importantes sem ler'), problem && trouble(problem),
    kept?.list.length > 0 && h('div', { class: 'lista' }, kept.list.map((mail) => row({
      name: 'gmail', title: mail.subject, detail: `${mail.sender}, ${formatDay(mail.when)} às ${clock(mail.when)}`, onclick: () => visit(mail.link),
    }))),
    kept && !kept.list.length && h('p', { class: 'dica' }, 'Nenhum nos últimos três dias.'),
  ].filter(Boolean)
}

/** O que o serviço da agenda recebe do formulário. */
export function eventFrom({ title: name, day, hour, length, place, notes }, before) {
  if (!name.trim()) throw new Error('Escreva um título.')
  if (!day || (length !== WHOLE && !hour)) throw new Error('Escolha o dia e a hora.')
  const base = { title: name, place, notes }
  if (length === WHOLE) {
    const lasts = before?.allDay ? Math.round((before.end - before.start) / 86400_000) : 1
    return { ...base, start: day, end: dayKey(addDays(new Date(`${day}T12:00`), lasts - 1)) }
  }
  const begins = new Date(`${day}T${hour}`)
  return { ...base, start: localIso(begins), end: localIso(new Date(+begins + length * 60_000)) }
}

function editEvent(event) {
  const soon = new Date(new Date().setMinutes(60, 0, 0))
  const minutes = event ? (event.allDay ? WHOLE : Math.round((event.end - event.start) / 60_000)) : 60
  const lengths = LENGTHS.some(([key]) => key === minutes) ? LENGTHS : [[minutes, 'Como está agora'], ...LENGTHS]
  const start = event?.start ?? soon
  const name = input({ value: event?.title ?? '', maxlength: 200, placeholder: 'Como Consulta no dentista', autocomplete: 'off' })
  const day = input({ type: 'date', value: dayKey(start) })
  const hour = input({ type: 'time', value: clock(event?.allDay ? soon : start) })
  const length = select(lengths, String(minutes))
  const place = input({ value: event?.place ?? '', maxlength: 500, autocomplete: 'off' })
  const notes = textarea({ value: event?.notes ?? '' })
  const at = field('Começa às', hour)
  const show = () => { at.hidden = Number(length.value) === WHOLE }
  length.addEventListener('change', show)
  show()
  const before = [day.value, hour.value, length.value].join()
  const save = async () => {
    const ready = eventFrom({ title: name.value, day: day.value, hour: hour.value, length: Number(length.value), place: place.value, notes: notes.value }, event)
    if (event) {
      // O que veio pode ter sido cortado, e por isso só volta quando a pessoa mudou.
      if (notes.value === event.notes) delete ready.notes
      if (place.value === event.place) delete ready.place
      if ([day.value, hour.value, length.value].join() === before) ready.start = ready.end = ''
    }
    const done = await (event ? google.change(event.id, ready) : google.create(ready))
    panel.close()
    toast(`${event ? 'Evento mudado' : 'Evento criado'}: ${done.title}`)
    again()
  }
  const panel = sheet(event ? 'Mudar evento' : 'Novo evento',
    event?.repeats && h('p', { class: 'dica' }, 'Este evento se repete. A mudança vale só para este dia.'),
    h('form', { onsubmit: save }, field('Título', name), field('Dia', day), at, field('Duração', length), field('Local', place), field('Detalhes', notes),
      h('div', { class: 'acoes' }, event?.link && button('Abrir no Google', () => visit(event.link)), h('button', { class: 'btn btn-primary' }, event ? 'Salvar' : 'Criar'))))
  if (!event) name.focus()
}

// Conta

function choices(chosen) {
  const boxes = PARTS.map(([key, name, about]) => [key, h('input', { type: 'checkbox', class: 'form-check-input', checked: chosen.includes(key) }), name, about])
  return {
    root: h('div', {}, boxes.map(([, box, name, about]) => h('label', { class: 'escolha mb-2' }, box, h('span', { class: 'linha-texto' }, name, h('span', { class: 'linha-detalhe' }, about))))),
    chosen: () => boxes.filter(([, box]) => box.checked).map(([key]) => key),
  }
}

async function enter(wanted) {
  if (!wanted.length) throw new Error('Escolha pelo menos uma parte para conectar.')
  const allowed = await google.connect(wanted)
  const missing = PARTS.filter(([key]) => wanted.includes(key) && !allowed.includes(key)).map(([, name]) => name)
  toast(missing.length ? `Ficou de fora: ${missing.join(', ')}. Conecte de novo e marque todas as caixas.` : 'Google conectado neste celular.')
  again()
}

function connection() {
  // O Google aceita um aplicativo (nome e assinatura) em um projeto só, e este é o mesmo para todo mundo.
  if (isPublic) {
    return card(h('h2', {}, 'Conecte no computador'),
      h('p', {}, 'O Google só libera o acesso direto em um aplicativo assinado por você, e este é igual para todo mundo. No Taskfy do computador, a agenda e os e-mails funcionam com o seu cadastro.'),
      h('p', { class: 'dica' }, 'Para usar também no celular, gere o aplicativo com a sua assinatura.'),
      h('div', { class: 'acoes' }, button('Ver como gerar', () => visit('https://github.com/Tiago-Gomes-tsg/Taskfy/blob/main/celular/README.md'), { icon: 'right' })))
  }
  const parts = choices(['calendar', 'mail'])
  return h('div', {},
    card(h('h2', {}, 'Conectar neste celular'),
      h('p', {}, 'A agenda e os e-mails importantes entram no resumo do dia, mesmo com o computador desligado. O Google mostra a tela de acesso e guarda a autorização no Android.'),
      parts.root, button('Conectar com o Google', () => enter(parts.chosen()), { kind: 'primary', class: 'btn btn-primary w-100 mt-2' })),
    card(h('h2', {}, 'Cadastro, uma vez só'),
      h('p', {}, 'Faça primeiro o cadastro no computador, em Agenda e e-mails. Depois, no mesmo projeto do Google, crie mais um cliente do tipo Android com estes dois dados:'),
      identity(),
      h('div', { class: 'acoes' }, button('Abrir os clientes do Google', () => visit('https://console.cloud.google.com/auth/clients'), { icon: 'right' }))))
}

/** O nome do pacote e a assinatura deste aplicativo, para copiar. */
function identity() {
  const place = h('div', { class: 'lista' })
  const show = (name, value) => row({ title: name, detail: value, end: iconButton(`Copiar ${name}`, 'copy', async () => {
    await navigator.clipboard.writeText(value)
    toast(`${name} copiado.`)
  }) })
  ponte.google.identity().then(({ name, sha1 }) => place.replaceChildren(show('Nome do pacote', name), show('SHA-1', sha1)), (error) => place.replaceChildren(trouble(error.message)))
  return place
}

function account() {
  const parts = choices(google.parts())
  const leave = async () => {
    panel.close()
    if (!(await confirm('Desconectar o Google?', 'O Taskfy esquece a conta neste celular. O computador continua conectado. Para tirar o acesso de todos, remova o Taskfy em Segurança, na página da sua conta do Google.', 'Desconectar'))) return
    await google.disconnect()
    again()
  }
  const change = async () => { await enter(parts.chosen()); panel.close() }
  const panel = sheet('Conta do Google',
    h('p', {}, google.email() ? `Conectado a ${google.email()}, direto neste celular.` : 'Conectado direto neste celular.'),
    parts.root,
    h('p', { class: 'dica' }, `A ${persona.name()} pergunta antes de criar ou mudar um evento, a não ser em uma conversa com “Perguntar só antes de apagar”.`),
    h('div', { class: 'acoes' }, button('Desconectar', leave, { kind: 'danger' }), button('Conectar de novo', change)))
}
