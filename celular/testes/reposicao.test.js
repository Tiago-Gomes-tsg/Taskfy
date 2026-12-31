// Outro treino em uma data só: o celular e o PC fazem os mesmos passos e têm de dar no mesmo. Os treinos são inventados.
import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as academia from '../src/academia.js'
import { run } from '../src/agente/ferramentas.js'
import * as conexao from '../src/conexao.js'
import * as cronograma from '../src/cronograma.js'
import * as dados from '../src/dados.js'
import * as planejador from '../src/planejador.js'
import * as regras from '../src/regras.js'
import * as reposicao from '../src/reposicao.js'
import { dayKey, localIso, parse } from '../src/tempo.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
before(async () => { [pc, bridge] = await Promise.all([startPc(), startBridge()]) })
after(async () => { await pc.stop(); bridge.stop() })

function seeded(seed) {
  let state = seed
  return () => {
    state = (state * 1103515245 + 12345) % 2147483648
    return state / 2147483648
  }
}
const pick = (random, list) => list[Math.floor(random() * list.length)]
const between = (random, least, most) => least + Math.floor(random() * (most - least + 1))
const day = (offset) => cronograma.shift(cronograma.today(), offset)
const weekday = (offset) => cronograma.weekdayOf(day(offset))
const noon = (offset) => localIso(new Date(`${day(offset)}T12:00`))
const uidOf = (name) => academia.workouts().find((item) => item.name === name)?.uid ?? null
const NAMES = ['Força', 'Mobilidade', 'Resistência']

async function fill(workouts, since, sets, tasks, routine = null) {
  await dados.open(`reposicao-${Math.random()}`)
  for (const [name, days] of workouts) {
    const exercise = await academia.saveExercise({ name: `Exercício de ${name}`, muscle: 'Outro', kind: 'reps' })
    const uid = await academia.saveWorkout(name, days)
    await academia.addItem(uid, exercise, 1, 10)
    await dados.save(uid, 'gym_workout', { created_at: noon(-30) })
  }
  for (const [name, offset, told] of sets) {
    const exercise = academia.exercises().find((item) => item.name.endsWith(name)).uid
    await dados.save(null, 'gym_set', { exercise_id: exercise, workout_id: told ? uidOf(name) : null, weight: 0, reps: 10, done_at: noon(offset) })
  }
  await cronograma.follow()
  const [{ uid, ...rule }] = dados.list('streak_rule')
  await dados.erase(uid)
  await dados.save(await dados.uidOf('streak_rule', '', `gym|${day(since)}`), 'streak_rule', { ...rule, since: day(since), mark: `gym|${day(since)}` })
  for (const [name, offset] of tasks) await regras.newTask({ title: `Treino ${name}`, subtasks: [[`Exercício de ${name}`, 0]], due_type: 'datetime', due_datetime: noon(offset) })
  if (!routine) return
  await cronograma.saveItems(routine)
  await cronograma.saveSubject({ name: 'Matéria', weekly_minutes: 600 })
  await cronograma.refresh()
}

async function step(name, ...values) {
  switch (name) {
    case 'swap': return reposicao.swap(day(values[0]), uidOf(values[1]))
    case 'make_up': return reposicao.makeUp(uidOf(values[0]), day(values[1]), day(values[2]))
    case 'move': return reposicao.move(day(values[0]), day(values[1]))
    case 'undo': return reposicao.undo(day(values[0]))
    case 'study': {
      const found = cronograma.agenda(day(values[0])).find((one) => !one.done_at && !one.skipped_at)
      return found && cronograma.move(found.mark, day(values[0]), values[1])
    }
    case 'dismiss': return reposicao.dismiss(day(values[0]))
    case 'makeup': return cronograma.setStreak('gym', { makeup: values[0] })
  }
  const uid = uidOf(values[0])
  return academia.log(academia.items(uid)[0].exercise_id, 10, 0, uid)
}

const picture = () => ({
  told: reposicao.told(),
  days: Array.from({ length: 8 }, (_, step) => day(step)).map((one) => [cronograma.dayItems(one).map((item) => [item.title, item.first, item.last]), cronograma.agenda(one).map((item) => [item.start, item.minutes]), reposicao.about(one)]),
  week: reposicao.week().map((item) => [item.day, item.when, item.title, item.notes, item.changed]),
  missing: reposicao.missing().map((item) => [item.day, item.title]),
  mark: reposicao.mark(),
  rows: academia.changedDays().map((row) => [row.day, dados.find(row.workout_id)?.name ?? null, row.rest, row.makes_up, row.dismissed]),
  tasks: dados.list('task').map((task) => [task.title, task.status, dayKey(parse(task.due_datetime))]).sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1)),
  streak: cronograma.streaks().filter((item) => item.key === 'gym').map((item) => [item.count, item.best, item.today, item.grace, item.owed, item.recent]),
})
const theirs = async () => {
  const found = await pc.run('workout_days', ['picture'])
  found.tasks.sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1))
  return found
}

async function both(...values) {
  const there = await pc.run('workout_days', values)
  const here = await step(...values).catch((error) => ({ error: error.message }))
  assert.equal(here?.error, there?.error, values.join(' '))
}

test('as contas da troca saem iguais nos dois lados', async () => {
  const random = seeded(11)
  const asked = []
  const some = (chance) => Array.from({ length: 28 }, (_, index) => cronograma.shift('2026-03-02', index)).filter(() => random() < chance)
  const weekdays = () => [0, 1, 2, 3, 4, 5, 6].filter(() => random() < 0.5).join(',')
  for (let turn = 0; turn < 1500; turn += 1) {
    const rules = ['2026-03-02', '2026-03-11'].map((since) => ({ since, weekdays: weekdays(), grace: 1, makeup: Number(random() < 0.8) }))
    const rows = some(0.25).map((date) => {
      const kind = random()
      return { day: date, workout: kind < 0.6 ? pick(random, NAMES) : null, rest: Number(kind > 0.6 && kind < 0.8), dismissed: Number(kind > 0.8 || random() < 0.1),
        makes_up: kind < 0.6 && random() < 0.7 ? cronograma.shift(date, between(random, -6, 6)) : null }
    })
    const usual = Object.fromEntries([0, 1, 2, 3, 4, 5, 6].map((one) => [one, random() < 0.5 ? pick(random, NAMES) : null]))
    const trained = Object.fromEntries(some(0.3).map((date) => [date, random() < 0.7 ? [pick(random, NAMES)] : []]))
    asked.push(['gym_moves', [rules, rows]])
    asked.push(['open_workouts', [cronograma.shift('2026-03-09', between(random, 0, 13)), usual, { Força: '2026-03-04' }, rows, trained, some(0.05), random() < 0.5 ? rules : []]])
    const days = Array.from({ length: between(random, 1, 28) }, (_, index) => cronograma.shift('2026-03-02', index))
    const calendar = days.map((date) => ({ date, weekday: cronograma.weekdayOf(date), week: cronograma.shift(date, -cronograma.weekdayOf(date)) }))
    asked.push(['streak', [rules, some(0.5), some(0.1), some(0.1), calendar, some(0.3), between(random, 0, 2)]])
  }
  const names = { gym_moves: 'gymMoves', open_workouts: 'openWorkouts' }
  const answers = await pc.run('schedule', ['plan', asked])
  asked.forEach(([name, values], index) => assert.deepEqual(planejador[names[name] ?? name](...values), answers[index], `${name} ${index}`))
})

for (const seed of [1, 2, 3, 4, 5, 6, 7, 8]) {
  test(`trocas seguidas dão no mesmo nos dois lados, sorteio ${seed}`, async () => {
    const random = seeded(seed * 7)
    const shuffled = [0, 1, 2, 3, 4, 5, 6].map((one) => [random(), one]).sort(([a], [b]) => a - b).map(([, one]) => one)
    const start = [NAMES.map((name, index) => [name, shuffled.slice(index, index + 1)]), -12,
      Array.from({ length: 5 }, () => [pick(random, NAMES), between(random, -9, -1), random() < 0.7]),
      NAMES.map((name) => [name, between(random, -4, 4)])]
    await Promise.all([fill(...start), pc.run('workout_days', ['fill', ...start])])
    const done = [JSON.stringify(start)]
    for (let turn = 0; turn < 25; turn += 1) {
      const near = () => between(random, -5, 7)
      const values = pick(random, [
        () => ['swap', near(), pick(random, NAMES)], () => ['swap', near(), pick(random, NAMES)], () => ['swap', near(), 'descanso'],
        () => ['make_up', pick(random, NAMES), near(), near()], () => ['move', near(), near()], () => ['undo', near()], () => ['dismiss', near()],
        () => ['make_up', reposicao.missing()[0]?.workout.name ?? NAMES[0], near(), near()],
        () => ['makeup', Number(random() < 0.7)], () => (turn > 15 ? ['train', pick(random, NAMES)] : ['undo', near()]),
      ])()
      done.push(values.join(' '))
      await both(...values)
      assert.deepEqual(picture(), await theirs(), done.join('\n'))
    }
  })
}

for (const seed of [1, 2, 3, 4]) {
  test(`o cronograma acompanha as trocas do mesmo jeito nos dois lados, sorteio ${seed}`, async () => {
    const random = seeded(seed * 13)
    const gym = [weekday(1), weekday(3), weekday(5)]
    const start = [NAMES.map((name, index) => [name, [gym[index]]]), -12, [], NAMES.map((name, index) => [name, index * 2 + 1]), [
      { kind: 'sleep', weekdays: '0,1,2,3,4,5,6', starts: 1380, ends: 420 }, { kind: 'gym', weekdays: gym.join(','), starts: 1080, ends: 1140, ready: 10, going: 10, coming: 20 },
      { kind: 'other', title: 'Ensaio', weekdays: `${weekday(2)}`, starts: 1050, ends: 1170 }, { kind: 'other', title: 'Oficina', weekdays: `${weekday(4)}`, starts: 480, ends: 1370 },
    ]]
    await Promise.all([fill(...start), pc.run('workout_days', ['fill', ...start])])
    const done = [JSON.stringify(start)]
    for (let turn = 0; turn < 25; turn += 1) {
      const near = () => between(random, 1, 7)
      const values = pick(random, [
        () => ['swap', near(), pick(random, NAMES)], () => ['swap', near(), 'descanso'], () => ['move', near(), near()], () => ['undo', near()],
        () => ['study', near(), between(random, 90, 230) * 6],
      ])()
      done.push(values.join(' '))
      await both(...values)
      const [mine, their] = [picture(), await theirs()]
      if (values[0] === 'study') mine.told = their.told = []
      assert.deepEqual(mine, their, done.join('\n'))
    }
  })
}

test('o treino que muda de dia leva o horário da academia e avisa do conflito', async () => {
  const free = 1080
  await fill([['Força', [weekday(1)]]], -12, [], [], [
    { kind: 'gym', weekdays: `${weekday(1)}`, starts: free, ends: 1140, ready: 0, going: 0, coming: 0 }, { kind: 'other', title: 'Ensaio', weekdays: `${weekday(3)}`, starts: 1050, ends: 1170 },
    { kind: 'other', title: 'Viagem', weekdays: `${weekday(4)}`, starts: 1, ends: 1439 },
  ])
  const gymAt = (offset) => cronograma.dayItems(day(offset)).filter((item) => item.kind === 'gym').map((item) => item.first)
  await reposicao.move(day(1), day(2))
  assert.deepEqual([gymAt(1), gymAt(2)], [[], [free]])
  assert.match(reposicao.about(day(2)), /^Treino Força/)
  await reposicao.move(day(2), day(3))
  assert.deepEqual([gymAt(2), gymAt(3)], [[], [990]])
  assert.match(reposicao.told().join(), /às 16:30, porque às 18:00 tem Ensaio/)
  await reposicao.move(day(3), day(4))
  assert.match(reposicao.told().join(), /no mesmo horário de Viagem/)
  const [mine] = cronograma.dayItems(day(4)).filter((item) => item.kind === 'gym')
  await cronograma.changeDate(mine.item.uid, day(4), 600) // O que a pessoa muda à mão fica.
  assert.deepEqual(gymAt(4), [600])
  await reposicao.undo(day(4))
  await reposicao.undo(day(1))
  assert.deepEqual([1, 2, 3, 4].map(gymAt), [[free], [], [], []])
})

test('a troca, a dispensa e a tarefa vão e voltam entre os aparelhos', async () => {
  await Promise.all([dados.open('reposicao-junto'), pc.run('workout_days', ['fill', [['Força', [weekday(-2)]], ['Mobilidade', [weekday(0)]]], -12, [], [['Força', -2]]])])
  await dados.set('name', 'Celular de teste')
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  await conexao.join({ addresses, port, code })
  const settle = async () => { for (let turn = 0; turn < 3; turn += 1) await conexao.sync() }
  await settle()
  assert.deepEqual(reposicao.missing().map((item) => item.day), [day(-2)])
  await reposicao.swap(day(0), uidOf('Força'))
  await settle()
  let there = await theirs()
  assert.deepEqual(there, picture())
  assert.match(there.mark, /^Reposição do Treino Força/)
  assert.deepEqual(there.tasks, [['Treino Força', 'todo', day(0)]])
  await pc.run('workout_days', ['undo', 0])
  await pc.run('workout_days', ['dismiss', -2])
  await settle()
  there = await theirs()
  assert.deepEqual(there, picture())
  assert.deepEqual([reposicao.mark(), reposicao.missing(), there.tasks[0][2]], ['', [], day(-2)])
})

test('a IA configura as duas datas, desfaz e recusa o que não existe', async () => {
  const start = [[['Força', [weekday(-2)]], ['Mobilidade', [weekday(0)]]], -12, [], []]
  await Promise.all([fill(...start), pc.run('workout_days', ['fill', ...start])])
  for (const values of [
    { dia: day(0), treino: 'força' }, { dia: day(1), treino: 'Mobilidade' }, { dia: day(0), desfazer: true }, { dia: day(0), desfazer: true }, { dia: day(-2), dispensar: true },
    { dia: day(2), treino: 'Mobilidade', repoe: day(0) }, { dia: day(3), treino: 'descanso' }, { dia: day(3), treino: 'Força', repoe: day(0) },
    { dia: day(0), treino: 'Natação' }, { dia: '2026-02-30', treino: 'Força' }, { dia: 'amanhã', treino: 'Força' }, { dia: day(0) }, { dia: day(200), treino: 'Força' }, { dia: day(3), dispensar: true },
  ]) {
    const there = await pc.run('workout_days', ['tool', values])
    const here = await Promise.resolve().then(() => run('trocar_treino_do_dia', values)).catch((error) => ({ error: error.message }))
    assert.equal(Boolean(here.error), Boolean(there.error), JSON.stringify([values, here, there]))
    if (!here.error) assert.equal(here, there)
  }
  assert.deepEqual(picture(), await theirs())
  assert.match(await run('ver_academia', {}), /Treinos pendentes: nenhum/)
})
