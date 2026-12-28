import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as conexao from '../src/conexao.js'
import * as cronograma from '../src/cronograma.js'
import * as dados from '../src/dados.js'
import * as estudos from '../src/estudos.js'
import * as planejador from '../src/planejador.js'
import * as regras from '../src/regras.js'
import { localIso, parse } from '../src/tempo.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc(), startBridge()])
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

const pick = (random, list) => list[Math.floor(random() * list.length)]
const between = (random, least, most, step = 1) => least + Math.floor(random() * ((most - least) / step + 1)) * step
/** Sorteios que se repetem, para um erro poder ser visto de novo. */
function seeded(seed) {
  let state = seed
  return () => {
    state = (state * 1103515245 + 12345) % 2147483648
    return state / 2147483648
  }
}
const someDays = (random) => planejador.daysOf('0,1,2,3,4,5,6').filter(() => random() < 0.6).join(',')

function week(random) {
  const items = Object.keys(planejador.KINDS).filter(() => random() < 0.4).map((kind, index) => {
    const starts = between(random, 0, 1435, 5)
    return {
      mark: `i${index}`, kind, weekdays: someDays(random), starts, ends: (starts + between(random, 10, 540, 5)) % 1440, day: '', replaces: '',
      ready: between(random, 0, 60, 5), going: between(random, 0, 90, 5), coming: between(random, 0, 90, 5), light: between(random, 0, 1), travel_light: between(random, 0, 1),
      spare: pick(random, [0, 0, 30, 60]), loose: Number(random() < 0.3),
      closes: Number(random() < 0.1), usual: pick(random, [-1, -1, 5, 6]), every: pick(random, [1, 1, 1, 2, 3]), since: pick(random, ['2026-01-01', '2025-12-10', '']), cancels: pick(random, ['', '', '', 'i0', 'i1']),
    }
  })
  const subjects = ['a', 'b', 'c', 'd'].filter(() => random() < 0.8).map((mark, position) => ({
    mark, position, focus: pick(random, [4, 2, 1, 0]), weekdays: someDays(random), minutes: pick(random, [0, 0, 20, 45, 90]), weekly_minutes: pick(random, [0, 0, 0, 100, 300]),
  }))
  const routine = {
    block_minutes: between(random, 15, 120, 5), break_minutes: between(random, 0, 30, 5), busy_max: between(random, 0, 300, 10), free_max: between(random, 0, 600, 10),
    leisure_minutes: between(random, 0, 180, 15), per_day: between(random, 1, 4), light_minutes: between(random, 5, 30, 5), rest_days: pick(random, ['', '6', '5,6']),
    best_time: pick(random, ['any', 'morning', 'afternoon', 'night']),
  }
  const kept = subjects.length && random() < 0.5 ? [{ weekday: between(random, 0, 6), start: between(random, 300, 1200, 5), minutes: 60, subject: subjects[0].mark, kind: pick(random, ['study', 'cards', 'free']) }] : []
  return [routine, items, subjects, kept]
}

test('a semana e as sequências saem iguais no celular e no PC', async () => {
  const random = seeded(7)
  const asked = []
  for (let turn = 0; turn < 250; turn += 1) {
    const values = week(random)
    asked.push(['plan', values])
    const old = planejador.plan(...values).map((block, index) => ({ ...block, mark: `a${index + 1}`, gone: between(random, 0, 1) }))
    asked.push(['settle', [old, planejador.plan(...week(random).with(2, values[2])), old.length]])
    const days = Array.from({ length: 40 }, (_, step) => cronograma.shift('2026-01-01', step))
    const calendar = days.map((date) => ({ date, weekday: cronograma.weekdayOf(date), week: cronograma.shift(date, -cronograma.weekdayOf(date)) }))
    const some = (chance) => days.filter(() => random() < chance)
    const rules = [0, 12, 25].map((start) => ({ since: days[start], weekdays: someDays(random), grace: between(random, 0, 3), makeup: between(random, 0, 1) }))
    const { plan: made } = { plan: planejador.settle([], planejador.plan(...values), 0) }
    const monday = cronograma.shift(days[7], -cronograma.weekdayOf(days[7]))
    const blocks = made.map((one, index) => ({ ...one, gone: 0, fixed: Number(index % 4 === 0) }))
    asked.push(['week_of', [values[0], values[1], values[2], blocks, made.length, Array.from({ length: 7 }, (_, step) => cronograma.shift(monday, step))]])
    asked.push(['streak', [rules, some(0.6), some(0.1), some(0.1), calendar]])
    const [item] = values[1]
    const changed = item ? [...values[1], { ...item, day: days[1], replaces: item.mark, mark: 'x', starts: 600, ends: pick(random, [600, 700]) }] : values[1]
    asked.push(['date_windows', [changed, cronograma.weekdayOf(days[1]), days.slice(0, 3)]])
    asked.push(['date_windows', [changed, cronograma.weekdayOf(days[1]), days.slice(0, 3), false]])
  }
  const names = { date_windows: 'dateWindows', week_of: 'weekOf' }
  const theirs = await pc.run('schedule', ['plan', asked])
  asked.forEach(([name, values], index) => assert.deepEqual(planejador[names[name] ?? name](...values), theirs[index], `${name} ${index}`))
})

// Os mesmos passos nos dois lados

const day = (offset) => cronograma.shift(cronograma.today(), offset)

async function step(name, ...values) {
  const uidOf = (text) => cronograma.subjects().find((item) => item.name === text)?.uid ?? ''
  const session = (offset, index) => {
    const found = cronograma.agenda(day(offset))
    return found.length ? found[index % found.length].mark : 'nada|2000-01-01'
  }
  const itemOf = (kind) => cronograma.items().find((item) => item.kind === kind).uid
  const block = cronograma.blocks()
  const [first, ...rest] = values
  switch (name) {
    case 'items': return cronograma.saveItems(first)
    case 'subjects': return cronograma.saveSubjects(first)
    case 'no': return cronograma.answerNo(first)
    case 'change': return cronograma.changeDate(itemOf(first), day(rest[0]), ...rest.slice(1))
    case 'undo': return cronograma.undoDate(cronograma.dayItems(day(first)).find((part) => part.changed).item.uid)
    case 'item': return cronograma.saveItem(rest[0], itemOf(first))
    case 'choose': return cronograma.choose(cronograma.either(day(0))[0].item.uid, cronograma.either(day(0))[0].days[first], rest[0])
    case 'late': return cronograma.leaveLate(cronograma.beganToday().at(first).item.uid, rest[0])
    case 'drop': return cronograma.removeItem(itemOf(first))
    case 'block': return cronograma.saveBlock({ ...first, subject_id: uidOf(rest[0]) })
    case 'free_block': return cronograma.freeBlock(block[first % block.length].uid)
    case 'release_block': return cronograma.releaseBlock(block[first % block.length].uid)
    case 'change_block': return cronograma.saveBlock(rest[0], block[first % block.length].uid)
    case 'move': return cronograma.move(session(first, rest[0]), day(rest[1]), ...rest.slice(2))
    case 'delay': return cronograma.delay(session(first, rest[0]), rest[1])
    case 'finish': return cronograma.finish(session(first, rest[0]), ...rest.slice(1))
    case 'skip': return cronograma.skip(session(first, rest[0]))
    case 'reopen': return cronograma.reopen(session(first, rest[0]))
    case 'record': return cronograma.record(uidOf(first), rest[0], day(rest[1]))
    case 'gym': return cronograma.recordGym(day(first))
    case 'add_date': return cronograma.addDate(first, day(rest[0]), ...rest.slice(1))
    case 'pause': return cronograma.addPause(day(first), day(rest[0]))
    case 'remove_subject': return cronograma.removeSubject(uidOf(first))
    case 'subject': return cronograma.saveSubject(first, uidOf(rest[0]))
    case 'rebuild': return cronograma.rebuild(first)
    case 'routine': return cronograma.saveRoutine(first)
    case 'streak': return cronograma.setStreak(first, rest[0])
    case 'refresh': return cronograma.refresh()
    case 'old_rules': {
      const rules = dados.list('streak_rule')
      if (rules.some((rule) => rule.since < day(0))) return null
      await dados.erase(...rules.map((rule) => rule.uid))
      return dados.saveAll(await Promise.all(rules.map(async ({ uid: _uid, ...rule }) => {
        const older = { ...rule, since: day(-first), mark: `${rule.streak}|${day(-first)}` }
        return [await dados.uidOf('streak_rule', '', older.mark), 'streak_rule', older]
      })))
    }
  }
  throw new Error(`Passo desconhecido: ${name}`)
}

const SAYS = new Set(['items', 'item', 'late', 'choose', 'subjects', 'change', 'undo', 'drop', 'block', 'free_block', 'release_block', 'change_block', 'move', 'delay', 'add_date', 'remove_subject', 'subject', 'rebuild', 'routine'])

async function both(name, ...values) {
  const theirs = await pc.run('schedule', [name, ...values])
  let mine
  try {
    mine = await step(name, ...values)
  } catch (error) {
    mine = { error: error.message }
  }
  if (theirs?.error !== undefined || mine?.error !== undefined) {
    // Um passo que não encontra o que mudar falha nos dois, e aí o texto é do teste.
    assert.ok(theirs?.error !== undefined && mine?.error !== undefined, `${name} ${JSON.stringify(values)}: PC ${JSON.stringify(theirs)}, celular ${JSON.stringify(mine)}`)
    if (theirs.error) assert.equal(mine.error, theirs.error, name)
  } else if (SAYS.has(name)) assert.deepEqual(mine, theirs, name)
}

const mark = (text) => ('ag'.includes(text[0]) ? text : text[0] + text.slice(33))
const sorted = (rows) => rows.map((row) => [JSON.stringify(row), row]).sort(([a], [b]) => (a < b ? -1 : 1)).map(([, row]) => row)
const iso = (value) => (value ? localIso(value instanceof Date ? value : parse(value)) : '')

function picture() {
  const names = new Map(cronograma.subjects().map((item) => [item.uid, item.name]))
  const days = Array.from({ length: 12 }, (_, index) => day(index - 3))
  return {
    blocks: cronograma.blocks().map((b) => [mark(b.mark), b.weekday, b.start, b.minutes, b.kind, b.fixed, names.get(b.subject_id) ?? '']),
    agenda: days.map((date) => cronograma.agenda(date).map((s) => [mark(s.mark), cronograma.titleOf(s), s.start, s.minutes, Boolean(s.done_at), s.done_minutes, Boolean(s.skipped_at)])),
    either: cronograma.either(day(0)).map((one) => [one.item.title, one.days, one.chosen]),
    weeks: [0, 7, 14].map((offset) => [cronograma.special(day(offset)), cronograma.weekBlocks(day(offset)).map((b) => [mark(b.mark), b.weekday, b.start, b.minutes, b.kind]).sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1))]),
    began: cronograma.beganToday().map((item) => item.title),
    routine: days.map((date) => cronograma.dayItems(date).map((item) => [item.title, item.start, item.end, item.first, item.last, item.changed])),
    tasks: dados.list('task').filter((task) => !task.deleted_at)
      .map((t) => [t.title, t.status, iso(t.start_datetime), iso(t.end_datetime), iso(t.due_datetime), t.estimated_minutes]),
    slots: days.slice(4).map((date) => cronograma.freeSlots(date).map((slot) => [iso(slot.start), iso(slot.end), slot.label, slot.light])),
    streaks: cronograma.streaks({ hidden: true }).map((s) => [s.key, s.title, s.color, s.count, s.best, s.today, s.grace, s.owed, s.recent, s.rule.weekdays, s.rule.since]),
    summary: cronograma.summary(),
    questions: cronograma.questions().map((item) => item.key),
  }
}

async function same(where) {
  const [mine, theirs] = [picture(), await pc.run('schedule', ['picture'])]
  for (const side of [mine, theirs]) {
    side.tasks = sorted(side.tasks)
    side.blocks = sorted(side.blocks)
    side.agenda = side.agenda.map(sorted)
  }
  for (const part of Object.keys(theirs)) assert.deepEqual(mine[part], theirs[part], `${part}, ${where}`)
}

/** Os dois lados olham o relógio, então o teste não começa no fim de um minuto. */
async function calmMinute() {
  const left = 60 - new Date().getSeconds()
  if (left < 25) await new Promise((resolve) => setTimeout(resolve, left * 1000))
}

const START = [
  ['items', [{ kind: 'sleep' }, { kind: 'work' }, { kind: 'lunch', light: 1 }, { kind: 'gym' }, { kind: 'other', title: 'Aula de violão', weekdays: '5', starts: '10:00', ends: '11h30' },
    { kind: 'sport', weekdays: '2,5', usual: 5, starts: '15:00', ends: '19:00' }, { kind: 'second_job', title: 'Plantão', weekdays: '2,6', starts: '07:00', ends: '21:00', every: 2, since: day(0) }]],
  ['no', 'college'],
  ['subjects', [{ name: 'História', focus: 4 }, { name: 'Física' }, { name: 'Francês', focus: 1, weekdays: '0,2,4' }]],
]

function chance(random) {
  const near = () => between(random, 0, 6)
  const index = () => between(random, 0, 9)
  const name = () => pick(random, ['História', 'Física', 'Francês'])
  const start = () => between(random, 300, 1300, 5)
  return pick(random, [
    () => ['change', pick(random, ['lunch', 'work', 'gym', 'sleep']), near(), start()],
    () => ['change', pick(random, ['lunch', 'work', 'gym']), near()],
    () => ['undo', near()],
    () => ['late', 0, start()],
    () => ['choose', between(random, 0, 1), random() < 0.8],
    () => ['choose', between(random, 0, 1), true],
    () => ['item', 'sport', { closes: between(random, 0, 1), usual: pick(random, [2, 5]) }],
    () => ['item', 'second_job', { every: pick(random, [1, 2, 3]), since: day(near() - 7) }],
    () => ['item', 'work', { weekdays: '0,1,2,3' }],
    () => ['item', 'work', { spare: pick(random, [0, 30, 90]) }],
    () => ['item', pick(random, ['lunch', 'sleep']), { loose: between(random, 0, 1) }],
    () => ['items', [{ kind: 'sleep', loose: 1, weekdays: '1,2' }]],
    () => ['items', [{ kind: 'dinner', loose: 1, starts: '20:00', ends: '22:00' }]],
    () => ['block', { weekday: near(), start: start(), minutes: 40, kind: pick(random, ['study', 'cards']) }, name()],
    () => ['free_block', index()],
    () => ['release_block', index()],
    () => ['change_block', index(), { start: start() }],
    () => ['move', near(), index(), near()],
    () => ['move', near(), index(), near(), start()],
    () => ['delay', near(), index(), pick(random, [15, 30, 60, -30])],
    () => ['finish', near(), index()],
    () => ['finish', between(random, -3, 0), index(), 33],
    () => ['skip', near(), index()],
    () => ['reopen', near(), index()],
    () => ['record', name(), 25, between(random, -3, 0)],
    () => ['gym', between(random, -3, 0)],
    () => ['add_date', 'Dentista', near(), start(), 1310],
    () => ['pause', near() + 1, near() + 2],
    () => ['subject', { focus: pick(random, [4, 2, 1, 0]) }, name()],
    () => ['subject', { weekly_minutes: 200, minutes: 30 }, name()],
    () => ['remove_subject', name()],
    () => ['subjects', [{ name: name() }]],
    () => ['rebuild', random() < 0.3],
    () => ['routine', { block_minutes: pick(random, [30, 50, 90]), best_time: pick(random, ['any', 'night']) }],
    () => ['routine', { rest_days: pick(random, ['', '6']), days_ahead: pick(random, [0, 1, 5]) }],
    () => ['streak', pick(random, ['study', 'gym', 'subject:historia']), pick(random, [{ grace: 0 }, { grace: 3 }, { weekdays: [0, 1, 2] }, { follows: true }, { minutes: 30 }, { makeup: 0 }, { makeup: 1 }, { active: false }])],
    () => ['old_rules', 5],
    () => ['refresh'],
  ])()
}

for (const seed of [1, 2, 3, 4, 5, 6]) {
  test(`trinta mudanças seguidas dão no mesmo nos dois lados, sorteio ${seed}`, async () => {
    await Promise.all([dados.open(`cronograma-${seed}`), pc.run('schedule', ['clean'])])
    const category = await pc.run('schedule', ['categories'])
    await dados.saveAll(await Promise.all(category.map(async (name) => [await dados.uidOf('category', '', name.toLowerCase()), 'category', { name }])))
    const random = seeded(seed)
    const done = []
    for (const [name, ...values] of [...START, ...Array.from({ length: 30 }, () => chance(random))]) {
      await calmMinute()
      done.push(JSON.stringify([name, ...values]))
      await both(name, ...values)
      await same(`depois de\n${done.join('\n')}\n`)
    }
  })
}

test('o cronograma vai e volta entre os aparelhos, sem tarefas repetidas', async () => {
  await Promise.all([dados.open('cronograma-junto'), pc.run('schedule', ['clean'])])
  await dados.set('name', 'Celular de teste')
  await calmMinute()
  for (const [name, ...values] of START) await both(name, ...values)
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  await conexao.join({ addresses, port, code })
  const settle = async () => {
    for (let turn = 0; turn < 3; turn += 1) {
      await conexao.sync()
      await Promise.all([cronograma.follow(), pc.run('schedule', ['refresh'])])
    }
  }
  await settle()
  await same('depois de conectar')
  const titles = dados.list('task').map((task) => `${task.title} ${task.start_datetime}`)
  assert.equal(new Set(titles).size, titles.length)
  assert.equal(await cronograma.refresh(), false)

  // O que se faz em um lado aparece no outro.
  const [first] = cronograma.agenda(day(1)).filter((item) => item.kind === 'study')
  await cronograma.move(first.mark, day(1), 21 * 60)
  await pc.run('schedule', ['record', 'Física', 45, 0])
  await pc.run('schedule', ['change', 'lunch', 2, 780, 840])
  await cronograma.saveBlock({ weekday: 6, start: '15:00', minutes: 40, subject_id: cronograma.subjects()[0].uid })
  await settle()
  await same('depois de mudar nos dois')
  assert.equal(cronograma.streaks().find((item) => item.title === 'Física').today, 'done')
})

test('concluir e adiar pela tarefa também é do cronograma', async () => {
  await dados.open('cronograma-tarefas')
  for (const [name, ...values] of START) await step(name, ...values)
  const session = cronograma.agenda(day(1)).find((item) => item.kind === 'study')
  const task = await cronograma.taskFor(session.mark)
  assert.equal(dados.find(task).title, cronograma.titleOf(session))
  await dados.save(task, 'task', { start_datetime: null, end_datetime: null, due_datetime: `${day(2)}T23:59:00-03:00` })
  await cronograma.refresh()
  assert.equal(cronograma.find(session.mark).day, day(2))
  await regras.complete(task)
  await cronograma.refresh()
  assert.ok(cronograma.find(session.mark).done_at)
  assert.equal(cronograma.streaks()[0].today, 'done')
  await regras.reopen(task)
  await cronograma.refresh()
  assert.equal(cronograma.find(session.mark).done_at, null)
})

test('os deveres de casa usam os horários livres do cronograma', () => {
  assert.equal(estudos.schedule.freeSlots, cronograma.freeSlots)
})
