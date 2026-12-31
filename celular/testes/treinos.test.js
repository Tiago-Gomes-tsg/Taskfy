import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { before, beforeEach, test } from 'node:test'
import * as academia from '../src/academia.js'
import { run } from '../src/agente/ferramentas.js'
import * as dados from '../src/dados.js'
import * as regras from '../src/regras.js'
import { addDays, dayKey, endOfDay, localIso } from '../src/tempo.js'
import * as feito from '../src/treino_feito.js'
import * as treinos from '../src/treinos.js'

const STEPS = ['1. Exercício alfa 2x8-12 reps', 'Exercício beta: 60 s']
const due = (days = 0) => ({ due_type: 'datetime', due_datetime: localIso(endOfDay(addDays(new Date(), days))) })
const make = (steps, fields = {}) => regras.newTask({ title: 'Treino fictício', subtasks: steps.map((name) => [name, 0]), ...fields })
const ticks = (uid) => dados.find(uid).subtasks.map(([, done]) => done)
const total = () => academia.today().length
/** Como a tela da tarefa: grava as etapas e conta para a academia. */
async function tick(uid, index, done = 1) {
  const { subtasks } = dados.find(uid)
  await dados.save(uid, 'task', { subtasks: subtasks.map(([name, was], place) => [name, place === index ? done : was]) })
  return treinos.ticked(uid, subtasks)
}

let [alfa, beta, workout] = []
before(() => dados.open('treinos'))
beforeEach(async () => {
  for (const kind of ['task', 'gym_end', 'gym_set', 'gym_load', 'gym_item', 'gym_workout', 'gym_exercise']) await dados.erase(...dados.list(kind).map((item) => item.uid))
  alfa = await academia.saveExercise({ name: 'Exercício alfa', muscle: 'Peito' })
  beta = await academia.saveExercise({ name: 'Exercício beta', muscle: 'Abdômen', kind: 'time' })
  workout = await academia.saveWorkout('Fictício', [])
  await academia.addItem(workout, alfa, 2, 8, 12)
  await academia.addItem(workout, beta, 1, 60)
})

test('as séries marcam as etapas, e a última conclui a tarefa', async () => {
  const task = await make(STEPS, due())
  const first = await academia.log(alfa, 10, 20, workout)
  assert.deepEqual(ticks(task), [0, 0])
  await academia.log(alfa, 10, 20, workout)
  assert.deepEqual(ticks(task), [1, 0])
  await academia.removeSet(first)
  assert.deepEqual(ticks(task), [0, 0])
  await academia.log(alfa, 10, 20, workout)
  await academia.log(beta, 60, 0, workout)
  assert.deepEqual([dados.find(task).status, total()], ['done', 3])
  assert.equal(treinos.taskOf(workout).task.uid, task)
})

test('finalizar conclui a tarefa sem inventar o que faltou, e reabrir não apaga nada', async () => {
  const task = await make(STEPS, due())
  await assert.rejects(feito.finish(workout), /pelo menos uma série/)
  const first = await academia.log(alfa, 10, 22, workout)
  const found = await feito.finish(workout)
  assert.deepEqual([found.finished, found.volume, feito.missingText(found)], [true, 220, 'Exercício alfa (1 de 2 séries); Exercício beta (0 de 1 séries)'])
  assert.deepEqual([dados.find(task).status, ticks(task), total()], ['done', [0, 0], 1])
  await academia.changeSet(dados.find(first), 8, 24)
  assert.deepEqual([feito.training().volume, feito.training().said], [192, true])
  assert.deepEqual([await feito.reopen(), feito.training().finished, total()], [true, false, 1])
  await dados.save(first, 'gym_set', { done_at: localIso(addDays(new Date(), -1)) })
  const before = feito.training(dayKey(addDays(new Date(), -1)))
  assert.deepEqual([before.finished, before.said, feito.training()], [true, false, null])
})

test('marcar registra as séries planejadas uma vez só', async () => {
  await academia.setLoad(alfa, 30)
  const task = await make(STEPS, due())
  for (const done of [1, 0, 1]) await tick(task, 0, done)
  assert.deepEqual(academia.today().map(({ weight, reps }) => [weight, reps]), [[30, 8], [30, 8]])
  assert.equal(dados.find(task).status, 'todo')
  await academia.log(beta, 60, 0, workout)
  assert.equal(dados.find(task).status, 'done')
})

test('sem saber a carga, ou em tarefa de outro dia, nada é inventado', async () => {
  const task = await make(STEPS, due())
  assert.match(treinos.noteOf(await tick(task, 0)), /Exercício alfa/)
  await academia.setLoad(alfa, 30)
  const late = await make(STEPS, due(-2))
  assert.match(treinos.noteOf(await tick(late, 0)), /outro dia/)
  assert.equal(total(), 0)
})

test('concluir registra tudo, e desfazer tira', async () => {
  await academia.setLoad(alfa, 30)
  const task = await make(STEPS, { ...due(), recurrence_rule: 'semanal' })
  const undo = await regras.complete(task)
  assert.equal(total(), 3)
  assert.match(undo.note, /3 séries/)
  await undo()
  assert.equal(total(), 0)
  await academia.log(alfa, 5, 10)
  await regras.complete(task)
  assert.equal(total(), 1)
})

test('a tarefa atrasada segue o treino dela, e uma série a mais não adianta a próxima', async () => {
  const late = await make(STEPS, { ...due(-2), recurrence_rule: 'diaria' })
  for (let count = 0; count < 2; count += 1) await academia.log(alfa, 8, 30)
  assert.deepEqual(ticks(late), [0, 0])
  await academia.log(alfa, 8, 30, workout)
  await academia.log(beta, 60, 0, workout)
  assert.equal(dados.find(late).status, 'done')
  await academia.log(alfa, 8, 30, workout)
  const next = regras.tasks()[0]
  if (dayKey(regras.dueOf(next)) !== dayKey(new Date())) assert.deepEqual(ticks(next.uid), [0, 0])
})

test('as outras tarefas ficam como estão', async () => {
  const link = async (title, ...steps) => treinos.linkOf(dados.find(await make(steps, { title })))
  assert.equal(await link('Coisas', 'Exercício alfa', 'Comprar pão'), null)
  assert.equal(await link('Texto fictício'), null)
  assert.equal(await link('Coisas', 'Exercício alfa inclinado', 'Exercício beta com peso'), null)
  assert.equal((await link('Hoje', ...STEPS)).workout.uid, workout)
  assert.deepEqual((await link('Treino: fictício')).exercises, [alfa, beta])
})

test('a IA liga a tarefa que já existe, sem criar outra', async () => {
  const task = await make(['Alfa no banco', 'Alongar'], { title: 'Malhar', ...due() })
  await tick(task, 0)
  await run('ligar_treino', { treino: 'Fictício', tarefa: task.slice(0, 8), trocas: [{ etapa: 'alfa no banco', exercicio: 'Exercício alfa' }] })
  assert.deepEqual(dados.find(task).subtasks, [['Exercício alfa', 1], ['Alongar', 0], ['Exercício beta', 0]])
  assert.match(await run('ver_academia', {}), /ligada ao treino Fictício: Malhar, 1 de 3 etapas.*Alongar/)
  const again = await Promise.resolve(run('ligar_treino', { treino: 'Fictício', prazo: dayKey(new Date()) })).catch((error) => error.message)
  assert.match(String(again?.message ?? again), /Já existe/)
  assert.equal(regras.tasks().length, 1)
})

test('a IA cria a tarefa do treino, com o que já foi feito hoje', async () => {
  await academia.log(beta, 60)
  await run('ligar_treino', { treino: 'Fictício', prazo: dayKey(new Date()), repete: 'semanal' })
  const [task] = regras.tasks()
  assert.deepEqual([task.title, task.recurrence_rule, task.subtasks], ['Treino Fictício', 'semanal', [['Exercício alfa', 0], ['Exercício beta', 1]]])
})
