// A Google Agenda e os e-mails importantes, direto do celular. O computador pode estar desligado.
// O Android guarda a autorização. A chave de uma hora e os e-mails ficam só na memória.
// As regras são as de taskfy/integrations/google, e testes/google.test.js confere as duas.
import * as dados from './dados.js'
import { ponte } from './ponte.js'
import { addDays, dayKey, daysBetween, formatMoment, localIso } from './tempo.js'

const CALENDAR = 'https://www.googleapis.com/calendar/v3/calendars/primary/events'
const GMAIL = 'https://gmail.googleapis.com/gmail/v1/users/me'
const FIELDS = 'id,summary,description,location,start,end,htmlLink,eventType,recurringEventId,attendees(self,responseStatus)'
const PARTS = {
  calendar: { scope: 'https://www.googleapis.com/auth/calendar.events.owned', name: 'a Google Agenda', api: 'Google Calendar API' },
  mail: { scope: 'https://www.googleapis.com/auth/gmail.metadata', name: 'o Gmail', api: 'Gmail API' },
}
export const DAYS = 7
const KEY_LASTS = 50 * 60_000 // O Android não diz quando a chave vence. Ela dura uma hora.
const FRESH = 10 * 60_000
const HOUR = 3600_000

let key = null // { token, until }
let mails = null // { at, list }
let looking = null

export const parts = () => dados.get('google')?.parts ?? []
export const can = (part) => parts().includes(part)
export const connected = () => parts().length > 0
export const email = () => dados.get('google')?.email ?? ''

// Conta

/** Abre a tela do Google. Devolve o que a pessoa aceitou. */
export async function connect(wanted) {
  const { token, scopes } = await ponte.google.access({ scopes: wanted.map((part) => PARTS[part].scope), ask: true })
  const allowed = wanted.filter((part) => scopes.includes(PARTS[part].scope))
  if (!allowed.length) throw new Error('Nenhum acesso foi marcado na página do Google. Conecte de novo e marque as caixas.')
  await clear()
  key = { token, until: Date.now() + KEY_LASTS }
  await dados.set('google', { parts: allowed, email: '' })
  // Qual é a conta, só para a pessoa ver. O primeiro uso conta o problema, se houver.
  const mine = await (allowed.includes('mail') ? call('mail', 'GET', `${GMAIL}/profile`) : call('calendar', 'GET', CALENDAR, { maxResults: 1, fields: 'summary' })).catch(() => ({}))
  if (connected()) await dados.set('google', { parts: allowed, email: String(mine.emailAddress ?? mine.summary ?? '') })
  return allowed
}

async function clear() {
  key = null
  mails = null
  await dados.set('google', null)
  await dados.set('google_events', null)
}

/** Esquece a conta só neste celular. Retirar o acesso no Google desconectaria também o computador. */
export async function disconnect() {
  const token = key?.token
  await clear()
  if (token) await ponte.google.forget({ token }).catch(() => {})
}

async function access(part) {
  if (!can(part)) throw new Error(`Conecte ${PARTS[part].name} em Agenda e e-mails.`)
  if (key && Date.now() < key.until) return key.token
  try {
    const { token } = await ponte.google.access({ scopes: parts().map((name) => PARTS[name].scope), ask: false })
    key = { token, until: Date.now() + KEY_LASTS }
    return token
  } catch (error) {
    if (error.code === 'ENTRAR') await clear()
    throw error
  }
}

async function call(part, method, url, query, body) {
  const address = new URL(url)
  for (const [name, value] of Object.entries(query ?? {})) for (const item of [value].flat()) address.searchParams.append(name, item)
  for (let attempt = 0; ; attempt += 1) {
    const token = await access(part)
    let reply
    try {
      reply = await fetch(address, {
        method, signal: AbortSignal.timeout(20_000), body: body && JSON.stringify(body),
        headers: { authorization: `Bearer ${token}`, ...(body && { 'content-type': 'application/json' }) },
      })
    } catch (error) {
      throw new Error('Sem internet para falar com o Google.', { cause: error })
    }
    if (reply.status === 401 && !attempt) {
      key = null
      await ponte.google.forget({ token }).catch(() => {})
      continue
    }
    const data = await reply.json().catch(() => ({}))
    if (reply.ok) return data
    throw problem(part, reply.status, data)
  }
}

function problem(part, status, { error = {} }) {
  const reasons = [...(error.errors ?? []), ...(error.details ?? [])].map((item) => item.reason)
  const has = (...names) => names.some((name) => reasons.includes(name))
  if (status === 401) return new Error('O acesso ao Google venceu ou foi retirado. Conecte de novo.')
  if (has('accessNotConfigured', 'SERVICE_DISABLED')) return new Error(`Ative a ${PARTS[part].api} no seu projeto do Google, espere uns minutos e tente de novo.`)
  if (status === 429 || has('rateLimitExceeded', 'userRateLimitExceeded', 'RATE_LIMIT_EXCEEDED')) return new Error('O Google pediu para esperar um minuto.')
  if (status === 404 || status === 410) return Object.assign(new Error('O Google não encontrou este item. Ele pode ter sido apagado.'), { gone: true })
  if (status === 403) return new Error(`O Google não deixou usar ${PARTS[part].name}. Conecte de novo e marque esta caixa.`)
  return new Error(`O Google respondeu com um erro (${status}). Tente de novo.`)
}

// Agenda

// Letras que não mostram nada, ou só um espaço vazio. Um texto escondido nelas ainda seria lido pelo agente. Repete google/text.py.
const BLANK = /[\u{34f}\u{115f}\u{1160}\u{17b4}\u{17b5}\u{180b}-\u{180f}\u{2065}\u{2800}\u{3164}\u{fe00}-\u{fe0f}\u{ffa0}\u{fff0}-\u{fff8}\u{1d173}-\u{1d17a}\u{e0000}-\u{e0fff}]/gu
/** Texto de fora em uma linha, sem letras invisíveis nem as que trocam a ordem da escrita. */
export const plain = (text, limit = 200) =>
  short([...String(text ?? '').replace(/\s/g, ' ').replace(/[\p{Cc}\p{Cf}\p{Co}\p{Cs}]/gu, '').replace(BLANK, '').replace(/ +/g, ' ').trim()], limit)
const short = (letters, limit) => (letters.length <= limit ? letters.join('') : `${letters.slice(0, limit).join('').trimEnd()}…`)

const midnight = (text) => {
  if (!/^\d{4}-\d\d-\d\d$/.test(text)) return null
  const [year, month, day] = text.split('-').map(Number)
  const date = new Date(year, month - 1, day)
  return dayKey(date) === text ? date : null
}

/** Nulo para o que não é compromisso: convite recusado ou o lugar de trabalho do dia. */
export function readEvent(data) {
  if (data.eventType === 'workingLocation' || data.status === 'cancelled') return null
  if (data.attendees?.some((guest) => guest.self && guest.responseStatus === 'declined')) return null
  const allDay = Boolean(data.start?.date)
  const [start, end] = [data.start, data.end].map((when) => (allDay ? midnight(when?.date ?? '') : new Date(when?.dateTime ?? NaN)))
  if (!start || !end || Number.isNaN(+start) || Number.isNaN(+end)) return null
  return {
    id: String(data.id ?? ''), title: plain(data.summary, 150) || '(sem título)', start, end, allDay,
    place: plain(data.location), notes: plain(data.description, 500), link: String(data.htmlLink ?? ''), repeats: Boolean(data.recurringEventId),
  }
}

export function isOn(event, day) {
  const first = addDays(day, 0)
  return event.start < addDays(day, 1) && (event.end > first || event.start >= first)
}

export async function events(first = new Date(), days = 1) {
  const query = {
    timeMin: localIso(addDays(first, 0)), timeMax: localIso(addDays(first, days)), singleEvents: 'true', orderBy: 'startTime', maxResults: 250,
    fields: `nextPageToken,items(${FIELDS},status)`,
  }
  const found = []
  for (let page = 0; page < 4; page += 1) {
    const data = await call('calendar', 'GET', CALENDAR, query)
    found.push(...(data.items ?? []).map(readEvent).filter(Boolean))
    if (!data.nextPageToken) break
    query.pageToken = data.nextPageToken
  }
  return found.sort((a, b) => a.start - b.start || b.allDay - a.allDay)
}

const addressOf = (id) => {
  if (!id?.trim()) throw new Error('Diga qual é o evento.')
  return `${CALENDAR}/${encodeURIComponent(id.trim())}`
}

export async function getEvent(id) {
  const event = readEvent(await call('calendar', 'GET', addressOf(id), { fields: `${FIELDS},status` }))
  if (!event) throw new Error('Este evento não pode ser mudado pelo Taskfy.')
  return event
}

function readMoment(text) {
  if (text.length === 10) {
    const day = midnight(text)
    if (day) return [day, true]
  } else if (/^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)?$/.test(text) && midnight(text.slice(0, 10))) {
    const moment = new Date(text)
    if (!Number.isNaN(+moment)) return [moment, false]
  }
  throw new Error('Use AAAA-MM-DD para o dia todo, ou AAAA-MM-DDTHH:MM com a hora.')
}

/** As duas pontas de um evento. O último dia dado para um evento de dia todo fica dentro dele. */
export function period(start, end = '', lasts = null) {
  const [begins, allDay] = readMoment(start.trim())
  let ends
  if (end.trim()) {
    const [given, whole] = readMoment(end.trim())
    if (whole !== allDay) throw new Error('O início e o fim precisam ser os dois com hora, ou os dois sem hora.')
    ends = allDay ? addDays(given, 1) : given
  } else if (allDay) ends = addDays(begins, Math.max(1, Math.round((lasts ?? 0) / (24 * HOUR))))
  else ends = new Date(+begins + (lasts && lasts < 24 * HOUR ? lasts : HOUR))
  if (ends <= begins) throw new Error('O fim precisa ser depois do início.')
  return { begins, ends, allDay }
}

const limits = ({ begins, ends, allDay }) => Object.fromEntries([['start', begins], ['end', ends]]
  // A outra forma de dizer a hora vai vazia, senão um evento que virou de dia todo guardaria o horário.
  .map(([name, moment]) => [name, allDay ? { date: dayKey(moment), dateTime: null } : { dateTime: localIso(moment), date: null }]))

const oneLine = (text) => text.trim().split(/\s+/).join(' ')

async function saved(method, address, body) {
  // Ninguém recebe aviso por causa do Taskfy.
  const data = await call('calendar', method, address, { sendUpdates: 'none', fields: FIELDS }, body)
  const kept = dados.get('google_events')
  if (kept) await dados.set('google_events', { ...kept, at: 0 })
  const event = readEvent(data)
  if (!event) throw new Error('O Google guardou o evento, mas respondeu de um jeito que o Taskfy não entende.')
  return event
}

export async function create({ title, start, end = '', place = '', notes = '' }) {
  if (!title.trim()) throw new Error('O evento precisa de um título.')
  return saved('POST', CALENDAR, {
    summary: oneLine(title).slice(0, 200), location: place.trim().slice(0, 500), description: notes.trim().slice(0, 4000), reminders: { useDefault: true }, ...limits(period(start, end)),
  })
}

/** Só o que for dado muda. Com um início novo e sem fim, o evento dura o mesmo que antes. */
export async function change(id, { title = '', start = '', end = '', place, notes }) {
  const before = await getEvent(id)
  const body = {}
  if (title.trim()) body.summary = oneLine(title).slice(0, 200)
  if (place !== undefined) body.location = place.trim().slice(0, 500)
  if (notes !== undefined) body.description = notes.trim().slice(0, 4000)
  if (start.trim()) Object.assign(body, limits(period(start, end, before.end - before.start)))
  else if (end.trim()) Object.assign(body, limits(period(before.allDay ? dayKey(before.start) : localIso(before.start), end)))
  if (!Object.keys(body).length) throw new Error('Diga o que mudar no evento.')
  return saved('PATCH', addressOf(id), body)
}

// E-mails

const nameOf = (from) => {
  const [, name, address] = /^\s*"?(.*?)"?\s*<([^>]*)>\s*$/.exec(from) ?? [null, '', from]
  return name.replace(/\\(.)/g, '$1') || address
}

async function readMail({ id }) {
  try {
    const data = await call('mail', 'GET', `${GMAIL}/messages/${id}`, { format: 'metadata', metadataHeaders: ['From', 'Subject'], fields: 'id,threadId,internalDate,payload/headers' })
    const header = (name) => data.payload?.headers?.find((item) => item.name.toLowerCase() === name)?.value ?? ''
    return {
      id, sender: plain(nameOf(header('from')), 60) || 'Remetente desconhecido', subject: plain(header('subject'), 150) || '(sem assunto)',
      when: new Date(Number(data.internalDate ?? 0)), link: `https://mail.google.com/mail/#all/${data.threadId ?? id}`,
    }
  } catch (error) {
    if (error.gone) return null // Foi apagado no meio do caminho.
    throw error
  }
}

/** Os que o próprio Gmail marcou como importantes, sem ler, dos últimos três dias. O mais novo primeiro. */
export async function importantMail(now = new Date()) {
  const { messages = [] } = await call('mail', 'GET', `${GMAIL}/messages`, { labelIds: ['INBOX', 'UNREAD', 'IMPORTANT'], maxResults: 20, fields: 'messages/id' })
  const found = []
  for (let at = 0; at < messages.length; at += 5) found.push(...await Promise.all(messages.slice(at, at + 5).map(readMail)))
  return found.filter((mail) => mail && mail.when >= now - 3 * 24 * HOUR).sort((a, b) => b.when - a.when)
}

// O que o resumo e a tela mostram

/** Os próximos dias guardados no celular, que valem também sem internet. Nulo quando não cobrem hoje. */
export function kept(now = new Date()) {
  const seen = can('calendar') ? dados.get('google_events') : null
  const passed = seen ? daysBetween(new Date(seen.first), now) : -1
  if (passed < 0 || passed >= DAYS) return null
  return { at: seen.at, seen: seen.seen, list: seen.list.map((event) => ({ ...event, start: new Date(event.start), end: new Date(event.end) })) }
}
export const keptMail = () => (can('mail') ? mails : null)
const old = (at) => !(Date.now() - at >= 0 && Date.now() - at < FRESH)

/** Busca o que está velho. Os problemas voltam escritos, um para cada parte, e nunca param quem chamou. */
export function look({ now = new Date(), force = false } = {}) {
  looking ??= (async () => {
    const problems = {}
    const each = { calendar: async () => {
      if (!force && kept(now) && !old(kept(now).at)) return
      const list = await events(now, DAYS)
      if (can('calendar')) await dados.set('google_events', { first: localIso(addDays(now, 0)), at: Date.now(), seen: Date.now(), list: list.map((event) => ({ ...event, start: localIso(event.start), end: localIso(event.end) })) })
    }, mail: async () => {
      if (!force && mails && !old(mails.at)) return
      const list = await importantMail(now)
      if (can('mail')) mails = { at: Date.now(), list }
    } }
    for (const part of parts()) await each[part]().catch((error) => { problems[part] = error.message })
    return problems
  })().finally(() => { looking = null })
  return looking
}

/** Para o resumo: o que há de cada parte conectada. A agenda guardada vale sem internet, com a hora em que foi vista. */
export function day(problems = {}, now = new Date()) {
  const seen = kept(now)
  return {
    events: seen?.list ?? null, mails: keptMail()?.list ?? null, agendaProblem: problems.calendar ?? '', mailProblem: problems.mail ?? '',
    seen: seen && problems.calendar ? formatMoment(new Date(seen.seen), now) : '',
  }
}
