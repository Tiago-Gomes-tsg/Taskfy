import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { before, beforeEach, test } from 'node:test'
import * as academia from '../src/academia.js'
import { run } from '../src/agente/ferramentas.js'
import * as cardio from '../src/cardio.js'
import * as dados from '../src/dados.js'
import * as feito from '../src/treino_feito.js'
import * as regras from '../src/regras.js'
import * as relatorio from '../src/relatorio_academia.js'

const names = (workout, main) => (academia.options(workout).get(main) ?? []).map((one) => one.name)
/** Como se o cronômetro tivesse começado antes. */
const ago = (seconds) => dados.set('gymTimer', { ...cardio.current(), started_at: `${new Date(Date.now() - seconds * 1000).toISOString().slice(0, 19)}+00:00` })

let [alfa, beta, gama, delta, workout, item] = []
before(() => dados.open('cardio'))
beforeEach(async () => {
  await cardio.discard()
  for (const kind of ['task', 'gym_end', 'gym_set', 'gym_load', 'gym_option', 'gym_item', 'gym_workout', 'gym_exercise']) await dados.erase(...dados.list(kind).map((one) => one.uid))
  alfa = await academia.saveExercise({ name: 'Exercício alfa', muscle: 'Peito' })
  beta = await academia.saveExercise({ name: 'Exercício beta', muscle: 'Abdômen', kind: 'time' })
  gama = await academia.saveExercise({ name: 'Exercício gama', muscle: 'Peito' })
  delta = await academia.saveExercise({ name: 'Exercício delta', muscle: 'Cardio', kind: 'time' })
  workout = await academia.saveWorkout('Fictício', [])
  await academia.addItem(workout, alfa, 2, 8, 12)
  await academia.addItem(workout, beta, 1, 60)
  item = academia.items(workout)[0]
  await academia.setOptions(item.uid, [gama, delta])
})

test('as séries de uma opção contam no lugar do exercício planejado, sem aumentar o treino', async () => {
  const task = await regras.newTask({ title: 'Treino fictício', subtasks: [['Exercício alfa', 0], ['Exercício beta', 0]], due_type: 'datetime', due_datetime: new Date().toISOString() })
  await academia.log(alfa, 10, 20, workout)
  await academia.log(gama, 10, 14, workout)
  assert.deepEqual(dados.find(task).subtasks.map(([, done]) => done), [1, 0])
  assert.equal(feito.missingText(feito.training()), 'Exercício beta (0 de 1 séries)')
  await academia.log(beta, 60, 0, workout)
  assert.equal(dados.find(task).status, 'done')
  assert.equal(academia.asOption(item, dados.find(gama)).reps, 8)
  assert.equal(academia.asOption(item, dados.find(delta)).reps, 0)
})

test('um exercício tem um lugar só em cada treino', async () => {
  const other = academia.items(workout)[1]
  await assert.rejects(academia.setOptions(other.uid, [gama]), /já é opção de Exercício alfa/)
  await assert.rejects(academia.setOptions(other.uid, [alfa]), /já está neste treino/)
  await assert.rejects(academia.addItem(workout, gama, 3, 10), /já é uma opção/)
  await academia.setOptions(item.uid, [delta, gama])
  assert.deepEqual(names(workout, alfa), ['Exercício delta', 'Exercício gama'])
  await academia.removeExercise(gama)
  assert.deepEqual(names(workout, alfa), ['Exercício delta'])
  await academia.removeItem(item.uid)
  assert.equal(dados.list('gym_option').length, 0)
})

test('o cronômetro continua depois de fechar o aplicativo e vira uma série no fim', async () => {
  await academia.saveWorkout('Fictício', [], workout, { cardio: [20, 30] })
  await assert.rejects(cardio.start(alfa), /não é medido por tempo/)
  await cardio.start(delta, 1200, workout)
  await assert.rejects(cardio.start(beta), /já está contando/)
  await ago(700)
  await dados.open('cardio')
  assert.ok(cardio.elapsed(cardio.current()) >= 700)
  await cardio.pause()
  const stopped = cardio.current()
  assert.equal(cardio.elapsed(stopped), cardio.elapsed(stopped, new Date(Date.now() + 60000)))
  await cardio.pause()
  assert.ok(await cardio.finish() >= 700)
  assert.equal(cardio.current(), null)
  assert.deepEqual([feito.training().cardio, feito.training().minutes], [[11, 20], 11])
  assert.match(feito.missingText(feito.training()), /cardio \(11 de 20 min\)/)
  assert.deepEqual([5, 65, 600, 3903].map(cardio.clock), ['0:05', '1:05', '10:00', '1:05:03'])
})

test('a IA monta as opções e usa o cronômetro', async () => {
  await run('montar_treino', { nome: 'Fictício', exercicios: [{ nome: 'Exercício alfa', opcoes: ['Exercício novo', 'Esteira'] }] })
  assert.deepEqual(academia.options(workout).get(alfa).map((one) => [one.name, one.muscle, one.kind]), [['Exercício novo', 'Peito', 'weight'], ['Esteira', 'Cardio', 'time']])
  assert.match(await run('ver_academia', {}), /Opções no lugar dele: Exercício novo; Esteira/)
  await run('montar_treino', { nome: 'Fictício', exercicios: [{ nome: 'Exercício alfa', series: 2 }] })
  assert.equal(names(workout, alfa).length, 2)
  await assert.rejects(run('registrar_serie', { exercicio: 'Exercício alfa' }))
  await assert.rejects(run('registrar_serie', { exercicio: 'Esteira', cronometro: 'pausar' }), /não está contando/)
  assert.match(await run('registrar_serie', { exercicio: 'Esteira', repeticoes: 1200, cronometro: 'comecar' }), /Esteira, 0:0\d, meta de 20min/)
  await ago(65)
  assert.match(await run('registrar_serie', { exercicio: 'Esteira', cronometro: 'pausar' }), /em pausa/)
  assert.match(await run('ver_academia', {}), /Cronômetro contando agora: Esteira/)
  assert.doesNotMatch(await run('registrar_serie', { exercicio: 'Esteira', cronometro: 'continuar' }), /em pausa/)
  assert.match(await run('registrar_serie', { exercicio: 'Esteira', cronometro: 'terminar' }), /Esteira, 1:0/)
  await run('montar_treino', { nome: 'Fictício', exercicios: [{ nome: 'Exercício alfa', opcoes: [] }] })
  assert.equal(academia.options(workout).size, 0)
})

test('um peso total grande cabe no resumo', () => {
  assert.equal(relatorio.numbers({ days: 3, sets: 40, volume: 12345.625, minutes: 185 })[2][0], '12.346 kg')
})
