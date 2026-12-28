// Os avisos de prazo: o que a página entrega ao Android. As contas de quando avisar estão em Lembretes.java.
import assert from 'node:assert/strict'
import 'fake-indexeddb/auto'
import { after, before, beforeEach, test } from 'node:test'
import * as avisos from '../src/avisos.js'
import * as cronograma from '../src/cronograma.js'
import * as dados from '../src/dados.js'
import * as foco from '../src/foco.js'
import * as regras from '../src/regras.js'
import { localIso } from '../src/tempo.js'
import { startBridge } from './pc.js'

let bridge
let turn = 0
before(async () => { bridge = await startBridge() })
beforeEach(() => dados.open(`avisos-${turn += 1}`))
after(() => bridge.stop())

const HOUR = 3_600_000
const soon = (hours) => new Date(Math.floor(Date.now() / 60_000) * 60_000 + hours * HOUR)
const task = (title, due, more = {}) => regras.newTask({ title, due_type: 'datetime', due_datetime: due && localIso(due), ...more })

test('só vão as tarefas abertas com prazo, com a versão de cada uma', async () => {
  const uid = await task('Pagar luz', soon(3))
  await task('Sem prazo', null)
  await task('Feita', soon(3), { status: 'done' })
  await task('Arquivada', soon(3), { status: 'archived' })
  await task('Na lixeira', soon(3), { deleted_at: dados.utcNow() })
  const end = await task('Só com fim', null, { end_datetime: localIso(soon(5)) })
  const { items } = await avisos.plan()
  assert.deepEqual(items.map(({ id, kind, at, title }) => [id, kind, at, title]), [
    [uid, 'task', soon(3).getTime(), 'Pagar luz'], [end, 'task', soon(5).getTime(), 'Só com fim']])
  assert.match(items[0].version, /^\d{13}-\d{4}-[0-9a-f]{32}$/)
})

test('um estudo avisa a hora de começar, com ou sem tarefa, e a tarefa dele não avisa outra vez', async () => {
  await cronograma.saveSubject({ name: 'Matemática' })
  const [{ uid: math }] = cronograma.subjects()
  const day = cronograma.shift(cronograma.today(), 1)
  await cronograma.saveBlock({ kind: 'study', subject_id: math, weekday: cronograma.weekdayOf(day), start: 600, minutes: 50 })
  await cronograma.follow()
  const at = new Date(`${day}T10:00`).getTime()
  const found = (await avisos.plan()).items.filter((item) => item.at === at)
  assert.deepEqual(found.map(({ kind, title, minutes }) => [kind, title, minutes]), [['study', 'Estudar Matemática', 50]])
  // O identificador é o da tarefa, para o que o computador contar sobre ela valer aqui.
  const [made] = dados.list('study_session').filter((one) => one.day === day && one.start === 600)
  assert.equal(found[0].id, made.task_id)
  assert.ok(!(await avisos.plan()).items.some((item) => item.kind === 'task'))
  const next = (await avisos.plan()).items.find((item) => item.at === new Date(`${cronograma.shift(day, 7)}T10:00`).getTime())
  assert.match(next.id, /^[0-9a-f]{32}$/)
  const session = cronograma.agenda(day).find((one) => one.start === 600)
  await cronograma.skip(session.mark)
  assert.ok(!(await avisos.plan()).items.some((item) => item.at === at))
})

test('um estudo que acabou de começar fica na lista, e um que ficou para trás sai', async () => {
  await cronograma.saveSubject({ name: 'Matemática' })
  const [{ uid }] = cronograma.subjects()
  const day = cronograma.shift(cronograma.today(), 1)
  await cronograma.saveBlock({ kind: 'study', subject_id: uid, weekday: cronograma.weekdayOf(day), start: 600, minutes: 50 })
  const at = new Date(`${day}T10:00`).getTime()
  const there = async (clock) => (await avisos.plan(new Date(`${day}T${clock}`))).items.some((item) => item.at === at)
  assert.deepEqual([await there('10:05'), await there('10:45')], [true, false])
})

test('o foguinho que falta avisa às 20h, e o tempo de foco avisa quando acaba', async () => {
  const start = cronograma.shift(cronograma.today(), -3)
  await dados.saveAll([[null, 'streak_rule', { mark: 'r', streak: 'study', since: start, weekdays: '0,1,2,3,4,5,6', minutes: 0, grace: 0, active: 1, follows: 0 }]])
  await cronograma.saveSubject({ name: 'Matemática' })
  const [{ uid }] = cronograma.subjects()
  for (const back of [3, 2, 1]) await cronograma.record(uid, 30, cronograma.shift(cronograma.today(), -back))
  const streak = cronograma.streaks().find((one) => one.key === 'study')
  const { fires } = await avisos.plan(new Date(`${cronograma.today()}T12:00`))
  assert.equal(streak.today, 'due')
  assert.equal(fires[0].at, new Date(`${cronograma.today()}T20:00`).getTime())
  assert.equal(fires[0].title, `Estudo: ${streak.count} dias seguidos`)
  await foco.start(null, 25)
  const [focus] = (await avisos.plan()).items.filter((item) => item.kind === 'focus')
  assert.ok(Math.abs(focus.at - Date.now() - 25 * 60_000) < 2000)
  await foco.pause()
  assert.ok(!(await avisos.plan()).items.some((item) => item.kind === 'focus'))
})

test('o Android recebe só quando algo muda, e desligado fica sem nenhuma tarefa', async () => {
  await task('Pagar luz', soon(3))
  await avisos.tell()
  assert.equal(bridge.reminders().on, true)
  assert.equal(bridge.reminders().lead, 15)
  assert.equal(bridge.reminders().items.length, 1)
  assert.equal(dados.get('remindersAsked'), true)
  bridge.reminders().seen = true
  await avisos.tell()
  assert.equal(bridge.reminders().seen, true)
  await avisos.choose({ lead: 60 })
  assert.equal(bridge.reminders().lead, 60)
  await avisos.choose({ on: false })
  assert.deepEqual(bridge.reminders(), { on: false, items: [], fires: [] })
  await assert.rejects(avisos.choose({ lead: 2 }), /5 a 1440/)
})

test('a tela conta o que o Android está bloqueando', () => {
  const good = { shows: true, channel: true, exact: true, restricted: false, quiet: false, free: true }
  assert.deepEqual(avisos.problems(good), [])
  const pages = (changes) => avisos.problems({ ...good, ...changes }).map((one) => [one.page, one.blocks])
  assert.deepEqual(pages({ shows: false, channel: false }), [['notices', true]])
  assert.deepEqual(pages({ channel: false }), [['notices', true]])
  assert.deepEqual(pages({ restricted: true, free: false }), [['taskfy', true]])
  assert.deepEqual(pages({ exact: false, quiet: true, free: false }), [['exact', false], ['quiet', false], ['battery', false]])
})

test('um treino que faltou só avisa na última chance de compensar, e um treino feito no fim de semana cala o aviso', async () => {
  const today = cronograma.today()
  const monday = cronograma.shift(today, -7 - cronograma.weekdayOf(today))
  await dados.saveAll([[null, 'streak_rule', { mark: 'g', streak: 'gym', since: monday, weekdays: '0,1,2', minutes: 0, grace: 0, active: 1, follows: 0 }]])
  for (const step of [0, 1]) await cronograma.recordGym(cronograma.shift(monday, step))
  const friday = async () => (await avisos.plan(new Date(`${cronograma.shift(monday, 4)}T12:00`))).fires
  const sunday = cronograma.shift(monday, 6)
  assert.deepEqual((await friday()).map(({ at, title }) => [at, title]), [[new Date(`${sunday}T20:00`).getTime(), 'Academia: 2 dias seguidos']])
  await cronograma.recordGym(cronograma.shift(monday, 5))
  assert.deepEqual(await friday(), [])
})

test('sair tarde muda a hora do aviso do estudo', async (context) => {
  context.mock.timers.enable({ apis: ['Date'], now: new Date(`${cronograma.today()}T16:00`) })
  const today = cronograma.today()
  await cronograma.saveItems([{ kind: 'work', weekdays: String(cronograma.weekdayOf(today)), starts: '09:00', ends: '15:00', coming: 30 }])
  await cronograma.saveSubject({ name: 'Matemática' })
  const [{ uid }] = cronograma.subjects()
  await cronograma.saveBlock({ kind: 'study', subject_id: uid, weekday: cronograma.weekdayOf(today), start: 1050, minutes: 40 })
  const begins = async () => (await avisos.plan()).items.filter((item) => item.kind === 'study' && localIso(new Date(item.at)).startsWith(today)).map((item) => localIso(new Date(item.at)).slice(11, 16))
  assert.ok((await begins()).includes('17:30'))
  await cronograma.leaveLate(cronograma.beganToday()[0].item.uid, '18:00')
  assert.ok((await begins()).every((hour) => hour >= '18:30'))
})
