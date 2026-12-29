// Os widgets da tela inicial: a foto que a página entrega ao Android. O que aparece em cada hora está em Painel.java.
import assert from 'node:assert/strict'
import 'fake-indexeddb/auto'
import { after, before, beforeEach, test } from 'node:test'
import * as cronograma from '../src/cronograma.js'
import * as dados from '../src/dados.js'
import * as regras from '../src/regras.js'
import { localIso } from '../src/tempo.js'
import * as widgets from '../src/widgets.js'
import { startBridge } from './pc.js'

let bridge
let turn = 0
before(async () => { bridge = await startBridge() })
beforeEach(() => dados.open(`widgets-${turn += 1}`))
after(() => bridge.stop())

const today = cronograma.today()
const noon = new Date(`${today}T12:00`)
const task = (title, due, more = {}) => regras.newTask({ title, due_type: 'datetime', due_datetime: localIso(due), ...more })

test('leva as tarefas abertas e os estudos já montados, também o de hoje que ficou para trás', async () => {
  await task('Pagar luz', noon)
  await task('Feita', noon, { status: 'done' })
  await cronograma.saveSubject({ name: 'Matemática' })
  const [{ uid }] = cronograma.subjects()
  await cronograma.saveBlock({ kind: 'study', subject_id: uid, weekday: cronograma.weekdayOf(today), start: 1380, minutes: 50 })
  const { items, since } = await widgets.plan(new Date(`${today}T23:55`))
  const studies = items.filter((item) => item.kind === 'study' && item.minutes === 50)
  assert.equal(since, new Date(`${today}T00:00`).getTime())
  assert.deepEqual(items.filter((item) => item.kind === 'task').map((item) => item.title), ['Pagar luz'])
  assert.ok(studies.some((item) => item.at === new Date(`${cronograma.shift(today, 7)}T23:00`).getTime()))
  assert.ok(studies.every((item) => item.title === 'Estudar Matemática'))
})

test('leva os foguinhos de três dias e as cores do tema escolhido', async () => {
  await cronograma.saveSubject({ name: 'Matemática' })
  const [{ uid }] = cronograma.subjects()
  await dados.saveAll([[null, 'streak_rule', { mark: 'r', streak: 'study', since: cronograma.shift(today, -3), weekdays: '0,1,2,3,4,5,6', minutes: 0, grace: 0, active: 1, follows: 0 }]])
  for (const back of [2, 1]) await cronograma.record(uid, 30, cronograma.shift(today, -back))
  const dark = await widgets.plan()
  assert.deepEqual(dark.fires.map((one) => one.day), [0, 1, 2].map((step) => cronograma.shift(today, step)))
  assert.deepEqual(dark.fires[0].list.find((one) => one.title === 'Estudo'), { title: 'Estudo', count: 2, today: 'due' })
  await dados.set('theme', 'ocean')
  assert.equal((await widgets.plan()).colors.primary, '#3FD9CF')
})

test('o Android só recebe quando o que aparece muda', async () => {
  await task('Pagar luz', noon)
  await widgets.tell()
  assert.equal(bridge.widgets().items.length, 1)
  bridge.widgets().seen = true
  await widgets.tell()
  assert.equal(bridge.widgets().seen, true)
  await task('Ligar', noon)
  await widgets.tell()
  assert.equal(bridge.widgets().seen, undefined)
  assert.equal(bridge.widgets().items.length, 2)
})

test('com escala e com um dia ou outro, cada data mostra a semana dela', async () => {
  const [, monday] = Array.from({ length: 14 }, (_, step) => cronograma.shift(today, step)).filter((day) => cronograma.weekdayOf(day) === 0)
  const early = new Date(`${cronograma.shift(monday, -7)}T00:01`) // Os 14 dias do plano alcançam as duas semanas em qualquer dia do ano.
  const days = async () => new Set((await widgets.plan(early)).items.filter((item) => item.kind === 'study').map((item) => localIso(new Date(item.at)).slice(0, 10)))
  const wednesday = cronograma.shift(monday, 2)
  const thursday = cronograma.shift(monday, 3)
  await cronograma.saveSubject({ name: 'Matemática' })
  for (const day of [cronograma.shift(monday, -7), monday, wednesday, thursday]) assert.ok((await days()).has(day), day)

  await cronograma.saveItem({ kind: 'other', title: 'Plantão', weekdays: '0', starts: '00:05', ends: '00:00', every: 2, since: monday })
  await cronograma.saveItem({ kind: 'other', title: 'Mutirão', weekdays: '2,3', usual: 2, starts: '00:05', ends: '00:00' })
  let found = await days()
  assert.deepEqual([cronograma.shift(monday, -7), monday, wednesday, thursday].map((day) => found.has(day)), [true, false, false, true])
  // No domingo e na segunda, o foguinho já segue a semana que começa.
  const { fires } = await widgets.plan(new Date(`${cronograma.shift(monday, -2)}T12:00`))
  assert.equal(fires[2].day, monday)
  assert.equal(fires[2].list.find((one) => one.title === 'Estudo').today, 'free')

  await cronograma.choose(cronograma.items().find((one) => one.title === 'Mutirão').uid, thursday)
  found = await days()
  assert.deepEqual([wednesday, thursday].map((day) => found.has(day)), [true, false])
})
