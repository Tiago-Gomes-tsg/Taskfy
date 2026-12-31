// O resumo do dia: tarefas, agenda, e-mails, contas a vencer, treino, tempo e estudo, sem IA e sem precisar do computador.
// As frases são as de taskfy/core/services/briefing_service.py, e testes/resumo.test.js compara as duas.
import * as academia from './academia.js'
import { fold } from './adicionar.js'
import * as conexao from './conexao.js'
import * as dados from './dados.js'
import * as bloqueio from './bloqueio.js'
import * as financas from './financas.js'
import * as conta from './google.js'
import * as persona from './persona.js'
import * as regras from './regras.js'
import { addDays, dayKey, daysBetween, whenOf } from './tempo.js'
import trilha from './trilha.json' with { type: 'json' }

const HOUR = 3600_000
const LONGEST_NAME = 70
const BILLS_AHEAD = 3 // Dias.
const WEEKDAYS = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado']
const SKY = [[0, 'Céu limpo'], [2, 'Sol com algumas nuvens'], [3, 'Tempo nublado'], [48, 'Tem neblina'], [57, 'Tem garoa'], [67, 'Tem chuva'], [77, 'Tem neve'], [82, 'Tem pancadas de chuva'], [86, 'Tem neve']]

const count = (number, one, many) => `${number} ${number === 1 ? one : many}`
const two = (number) => String(number).padStart(2, '0')
function quoted(text) {
  const letters = [...text.trim().split(/\s+/).join(' ')]
  return `“${letters.length <= LONGEST_NAME ? letters.join('') : `${letters.slice(0, LONGEST_NAME).join('').trimEnd()}…`}”`
}

// Tempo

export const home = () => dados.get('world')?.home ?? null
export const setHome = (place) => dados.set('world', { ...dados.get('world'), home: place })
const spotOf = (place) => `${place.lat.toFixed(1)}/${place.lon.toFixed(1)}`

export function weatherText(place, { now, high, low, rain, code }) {
  const chance = `${rain}% de chance de chuva`
  const ending = rain >= 50 ? `, com ${chance}. Leve guarda-chuva.` : rain >= 20 ? `, com ${chance}.` : '.'
  const sky = SKY.find(([limit]) => code <= limit)?.[1] ?? 'Tem tempestade'
  return `Em ${place.split(',')[0]} faz ${now} ${Math.abs(now) === 1 ? 'grau' : 'graus'}, com máxima de ${high} e mínima de ${low}. ${sky} hoje${ending}`
}

export function readForecast(answer) {
  try {
    const day = Object.fromEntries(Object.entries(answer.daily).map(([name, values]) => [name, values[0]]))
    const whole = (value) => {
      if (!Number.isFinite(value)) throw new Error('Falta um número.')
      return Math.floor(value + 0.5)
    }
    return {
      day: day.time, now: whole(answer.current.temperature_2m), high: whole(day.temperature_2m_max), low: whole(day.temperature_2m_min),
      rain: whole(day.precipitation_probability_max ?? 0), code: whole(day.weather_code),
    }
  } catch (error) {
    throw new Error('O site da previsão respondeu de um jeito que o Taskfy não entende.', { cause: error })
  }
}

/** A previsão guardada, se for de hoje e da cidade escolhida. Vale também sem internet. */
export function weather(today = new Date()) {
  const kept = dados.get('forecast')
  return kept && home() && kept.spot === spotOf(home()) && kept.day === dayKey(today) ? kept : null
}

/** Busca a previsão quando a guardada tem mais de uma hora. Sem cidade não há o que buscar. */
export async function lookWeather() {
  const place = home()
  if (!place || (weather() && Date.now() - weather().at >= 0 && Date.now() - weather().at < HOUR)) return
  let reply
  try {
    reply = await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${place.lat.toFixed(1)}&longitude=${place.lon.toFixed(1)}&current=temperature_2m`
      + '&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&timezone=auto&forecast_days=1', { signal: AbortSignal.timeout(15_000) })
  } catch (error) {
    throw new Error('Sem internet para ver a previsão.', { cause: error })
  }
  if (!reply.ok) throw new Error('O site da previsão não respondeu. Tente mais tarde.')
  await dados.set('forecast', { ...readForecast(await reply.json()), spot: spotOf(place), at: Date.now() })
}

// Frases

function tasksLine(now) {
  const open = regras.tasks().map((task) => [task, regras.dueOf(task)]).filter(([, due]) => due)
  const late = open.filter(([, due]) => due < now)
  const today = open.filter(([, due]) => due >= now && daysBetween(now, due) === 0)
  if (!late.length && !today.length) return 'Nenhuma tarefa vence hoje.'
  if (!today.length) return `Nada vence hoje, mas você tem ${count(late.length, 'tarefa atrasada', 'tarefas atrasadas')}. Comece por ${quoted(late[0][0].title)}.`
  const [first] = today.find(([task]) => whenOf(task) >= now) ?? today[0]
  const due = whenOf(first)
  const wholeDay = due.getHours() === 23 && due.getMinutes() === 59
  const which = today.length === 1 && !late.length ? 'É' : first === today[0][0] ? 'A primeira de hoje é' : 'A próxima é'
  return `Você tem ${count(today.length, 'tarefa', 'tarefas')} para hoje${late.length ? ` e ${count(late.length, 'atrasada', 'atrasadas')}` : ''}. `
    + `${which} ${quoted(first.title)}${wholeDay ? '' : `, às ${two(due.getHours())}:${two(due.getMinutes())}`}.`
}

const clock = (date) => `${two(date.getHours())}:${two(date.getMinutes())}`

export function agendaText(events, now) {
  const today = events.filter((event) => conta.isOn(event, now))
  if (!today.length) return 'Nenhum compromisso na agenda hoje.'
  const whole = today.filter((event) => event.allDay)
  const timed = today.filter((event) => !event.allDay)
  const left = timed.filter((event) => event.end > now)
  const parts = []
  if (left.length) {
    parts.push(`Você ${left.length < timed.length ? 'ainda tem' : 'tem'} ${count(left.length, 'compromisso', 'compromissos')} hoje.`)
    const running = left.find((event) => event.start <= now)
    const following = left.find((event) => event.start > now)
    if (running) parts.push(`${quoted(running.title)} está acontecendo${daysBetween(now, running.end) === 0 ? `, até as ${clock(running.end)}` : ''}.`)
    if (following) parts.push(`${running ? 'Depois vem' : left.length === 1 ? 'É' : 'O próximo é'} ${quoted(following.title)}, às ${clock(following.start)}.`)
  } else if (timed.length) parts.push(timed.length === 1 ? 'O compromisso de hoje já passou.' : 'Os compromissos de hoje já passaram.')
  if (whole.length) parts.push(`Hoje o dia todo: ${quoted(whole[0].title)}${whole.length > 1 ? ` e mais ${whole.length - 1}` : ''}.`)
  return parts.join(' ')
}

export function mailText(mails) {
  if (!mails.length) return 'Nenhum e-mail importante sem ler.'
  const first = `${quoted(mails[0].sender)}: ${quoted(mails[0].subject)}.`
  return mails.length === 1 ? `Você tem 1 e-mail importante sem ler, de ${first}` : `Você tem ${mails.length} e-mails importantes sem ler. O mais novo é de ${first}`
}

/** A linha de uma parte do Google. Só existe quando ela está conectada. */
function googleLine(key, part, text, problem, waiting) {
  if (text) return { key, text, spoken: true }
  return conta.can(part) || problem ? { key, text: problem || waiting, spoken: false } : { key, text: '' }
}

/** Só os nomes: os valores não são ditos em voz alta. */
function billsLine(now) {
  const today = dayKey(now)
  const waiting = financas.bills()
  const days = waiting.length ? daysBetween(now, new Date(`${waiting[0].due}T12:00`)) : Infinity
  if (bloqueio.on()) return days > BILLS_AHEAD ? '' : 'Você tem contas para ver em Finanças.'
  const late = waiting.filter((item) => item.due < today)
  const due = waiting.filter((item) => item.due === today)
  if (late.length) {
    return `Você tem ${count(late.length, 'conta atrasada', 'contas atrasadas')}${due.length ? ` e ${count(due.length, 'que vence', 'que vencem')} hoje` : ''}. Comece por ${quoted(late[0].title)}.`
  }
  if (due.length === 1) return `A conta ${quoted(due[0].title)} vence hoje.`
  if (due.length) return `${due.length} contas vencem hoje. A primeira é ${quoted(due[0].title)}.`
  return days > BILLS_AHEAD ? '' : `A próxima conta é ${quoted(waiting[0].title)}, ${days === 1 ? 'amanhã' : `em ${days} dias`}.`
}

/** O dia da semana quando é perto, ou a data. */
function whenWas(day, now) {
  const date = new Date(`${day}T12:00`)
  return Math.abs(daysBetween(now, date)) < 7 ? WEEKDAYS[date.getDay()] : `${two(date.getDate())}/${two(date.getMonth() + 1)}`
}

function gymLine(now) {
  const end = academia.endOf(dayKey(now))
  if (end && academia.workouts().some((item) => academia.daysOf(item).length)) {
    const name = academia.workouts().find((item) => item.uid === end.workout_id)?.name
    return `Você finalizou ${name ? quoted(name) : 'o treino'} hoje, com ${count(academia.today().length, 'série', 'séries')}.`
  }
  const workout = academia.workoutFor(now)
  const from = academia.swapOf(dayKey(now))?.makes_up
  const again = from ? `, para repor o de ${whenWas(from, now)}` : ''
  if (workout) {
    const done = academia.today().length
    if (done) return `Você já fez ${count(done, 'série', 'séries')} hoje. O treino é ${quoted(workout.name)}${again}.`
    const size = academia.items(workout.uid).length
    return `Hoje é dia de ${quoted(workout.name)}${size ? `, com ${count(size, 'exercício', 'exercícios')}` : ''}${again}.`
  }
  for (let ahead = 1; ahead < 8; ahead += 1) {
    const day = addDays(now, ahead)
    const next = academia.workoutFor(day)
    if (next) {
      const weekend = [0, 6].includes(day.getDay())
      return `Hoje não tem treino marcado. O próximo é ${quoted(next.name)}, ${ahead === 1 ? 'amanhã' : `${weekend ? 'no' : 'na'} ${WEEKDAYS[day.getDay()]}`}.`
    }
  }
  return ''
}

/** O livro deixado no meio mais recentemente. */
async function lastRead() {
  const middle = (item) => item.progress_percent > 0 && item.progress_percent < 100
  const reading = dados.list('reading').filter(middle)
  const files = new Map(reading.length ? (await conexao.library()).map((item) => [item.sha256, item.title]) : [])
  return [...dados.list('online').filter(middle), ...reading.filter((item) => files.has(item.sha256)).map((item) => ({ ...item, title: files.get(item.sha256) }))]
    .sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))[0]
}

async function studyLine() {
  const due = new Map()
  for (const card of regras.dueCards()) due.set(card.deck_id, (due.get(card.deck_id) ?? 0) + 1)
  const order = (a, b) => b.due - a.due || (fold(a.name) < fold(b.name) ? -1 : 1)
  const decks = [...due].map(([uid, number]) => ({ name: dados.find(uid).name, due: number })).sort(order)
  if (decks.length) {
    const all = decks.reduce((sum, deck) => sum + deck.due, 0)
    const text = `Para estudar, ${count(all, 'cartão espera', 'cartões esperam')} revisão`
    return decks.length === 1 ? `${text}, de ${quoted(decks[0].name)}.` : `${text}. Comece por ${quoted(decks[0].name)}, que tem ${decks[0].due}.`
  }
  const book = await lastRead()
  if (book) return `Para estudar, continue ${quoted(book.title)}. Você parou em ${book.progress_percent}%.`
  const learned = new Set(dados.list('step').filter((item) => item.done && item.key.startsWith('lesson:')).map((item) => item.key.slice(7)))
  const next = trilha.lessons.find((lesson) => !learned.has(lesson.key))
  if (learned.size && next) return `Para estudar, a próxima etapa de Segurança é ${quoted(next.title.replace(/^.*?\. /, ''))}.`
  return 'Nenhum cartão para revisar hoje.'
}

/** Cada linha é { key, text, spoken }. O que só avisa o que falta é escrito, e não falado. */
export async function lines({ seen = weather(), problem = '', now = new Date(), google = conta.day({}, now) } = {}) {
  const place = home()
  const sky = !place ? 'Escolha a sua cidade para saber o tempo.' : seen ? weatherText(place.name, seen) : problem || 'Vendo a previsão…'
  return [
    { key: 'tasks', text: tasksLine(now), spoken: true },
    googleLine('agenda', 'calendar', google.events && [agendaText(google.events, now), google.seen && `Vi a agenda pela última vez ${google.seen}.`].filter(Boolean).join(' '), google.agendaProblem, 'Vendo a agenda…'),
    googleLine('mail', 'mail', google.mails && mailText(google.mails), google.mailProblem, 'Vendo os e-mails…'),
    { key: 'bills', text: billsLine(now), spoken: true },
    { key: 'gym', text: gymLine(now), spoken: true },
    { key: 'weather', text: sky, spoken: Boolean(place && seen) },
    { key: 'study', text: await studyLine(), spoken: true },
  ].filter((line) => line.text)
}

export function speech(all, now = new Date()) {
  const hour = now.getHours()
  const hello = hour >= 5 && hour < 12 ? 'Bom dia.' : hour >= 12 && hour < 18 ? 'Boa tarde.' : 'Boa noite.'
  return [hello, `Aqui é a ${persona.name()}.`, ...all.filter((line) => line.spoken).map((line) => line.text)].join(' ')
}
