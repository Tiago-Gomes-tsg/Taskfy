import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { after, before, test } from 'node:test'
import * as academia from '../src/academia.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import * as voz from '../src/voz/voz.js'
import { startBridge, startPc } from './pc.js'

const daysAgo = (days) => new Date(Date.now() - days * 86400000).toISOString().slice(0, 19) + '+00:00'
const past = (exercise_id, days, reps, weight) => dados.save(null, 'gym_set', { exercise_id, workout_id: null, reps, weight, done_at: daysAgo(days) })

let pc
let bridge
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc(), startBridge(), dados.open('academia')])
  await dados.set('name', 'Celular de teste')
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

test('os treinos e as séries vão e voltam', async () => {
  const [bench, workout] = await pc.run('gym_fill')
  const uid = await academia.saveExercise({ name: 'supino RETO', muscle: 'Peito' })
  await academia.log(uid, 8, 42.5)
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  await conexao.join({ addresses, port, code })
  await conexao.sync()

  // O mesmo nome nos dois aparelhos é o mesmo exercício.
  assert.equal(academia.exercises().length, 1)
  const [mine] = academia.workouts()
  assert.deepEqual([mine.name, academia.daysOf(mine)], [workout, [0, 3]])
  assert.deepEqual(academia.items(mine.uid).map((item) => [item.exercise.name.toLowerCase(), item.sets, item.reps]), [[bench.toLowerCase(), 4, 8]])

  await academia.log(uid, 6, 45, mine.uid)
  const row = await academia.saveExercise({ name: 'Remada', muscle: 'Costas' })
  await academia.addItem(mine.uid, row, 3, 12)
  await academia.moveItem(mine.uid, academia.items(mine.uid)[1].uid, -1)
  await conexao.sync()
  // Dos dois jeitos de escrever o nome fica o mais recente.
  assert.deepEqual(await pc.run('gym'), [[[workout, ['Remada', 'supino RETO']]], [[40, 10], [42.5, 8], [45, 6]]])

  await academia.removeWorkout(mine.uid)
  await conexao.sync()
  const [workouts, sets] = await pc.run('gym')
  assert.deepEqual([workouts, sets.length], [[], 3])
})

test('exercício com histórico fica guardado e volta pelo nome', async () => {
  const uid = await academia.saveExercise({ name: 'Rosca', muscle: 'Bíceps' })
  await academia.log(uid, 10, 12)
  await assert.rejects(academia.saveExercise({ name: 'rósca', muscle: 'Bíceps' }), /Já existe/)
  await assert.rejects(academia.saveExercise({ name: 'Rosca', muscle: 'Bíceps', kind: 'time' }, uid), /não muda/)
  assert.equal(await academia.removeExercise(uid), true)
  assert.ok(!academia.exercises().some((item) => item.uid === uid))
  assert.equal(await academia.saveExercise({ name: 'Rosca', muscle: 'Bíceps' }), uid)
  assert.equal(academia.history(uid).length, 1)
})

test('um nome liberado por outro exercício não apaga o que foi renomeado', async () => {
  const first = await academia.saveExercise({ name: 'Leg', muscle: 'Pernas' })
  await academia.saveExercise({ name: 'Leg press', muscle: 'Pernas' }, first)
  const second = await academia.saveExercise({ name: 'Leg', muscle: 'Pernas' })
  assert.notEqual(first, second)
  assert.equal(dados.find(first).name, 'Leg press')
})

test('a evolução por dia usa as contas do PC', async () => {
  const uid = await academia.saveExercise({ name: 'Agachamento', muscle: 'Pernas' })
  await past(uid, 7, 10, 40)
  await past(uid, 7, 20, 30)
  await academia.log(uid, 1, 60)
  const [first, today] = academia.history(uid)
  assert.deepEqual([first.best, first.volume, first.estimate.toFixed(2), today.estimate], [40, 1000, '53.33', 60])
  assert.equal(academia.lastTime(uid).day, first.day)
})

test('séries impossíveis são recusadas e a vírgula vale', async () => {
  const uid = await academia.saveExercise({ name: 'Prancha', muscle: 'Abdômen', kind: 'time' })
  for (const [reps, weight] of [[0, 0], [NaN, 0], [21601, 0], [10, NaN], [10, -1]]) await assert.rejects(academia.log(uid, reps, weight))
  assert.equal(academia.toNumber('22,5'), 22.5)
  assert.ok(Number.isNaN(academia.toNumber('2a')))
  assert.equal(academia.setsText('weight', [{ weight: 40, reps: 10 }, { weight: 40, reps: 8 }, { weight: 42.5, reps: 6 }]), '40 kg × 10, 8 e 42,5 kg × 6')
  assert.equal(academia.setText('time', { reps: 90 }), '1min 30s')
})

test('o treino do dia segue a semana, que começa na segunda', async () => {
  const uid = await academia.saveWorkout('Domingo', [6])
  assert.equal(academia.workoutFor(new Date(2026, 11, 27))?.uid, uid)
  assert.equal(academia.workoutFor(new Date(2026, 11, 28)), null)
})

test('a lista pronta usa os grupos que o celular conhece', () => {
  const ready = JSON.parse(fs.readFileSync(new URL('../../taskfy/resources/academia.json', import.meta.url), 'utf8'))
  const kinds = academia.KINDS.map(([kind]) => kind)
  assert.ok(ready.every((item) => academia.MUSCLES.includes(item.muscle) && kinds.includes(item.kind)))
  assert.ok(academia.missing(ready).every((item) => item.name !== 'Supino reto'))
})

test('a voz dela é a mesma nos dois aparelhos', async () => {
  await voz.save({ speed: 130, pitch: 25, robot: 80 })
  await conexao.sync()
  assert.deepEqual(await pc.run('voice'), [130, 25, 80])
  await pc.run('voice', [90, 70, 40])
  await conexao.sync()
  assert.deepEqual(voz.settings(), { speed: 90, pitch: 70, robot: 40 })
  assert.equal(dados.list('voice').length, 1)
})
