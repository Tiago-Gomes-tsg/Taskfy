import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { before, test } from 'node:test'
import * as cadernos from '../src/cadernos.js'
import * as conquistas from '../src/conquistas.js'
import * as dados from '../src/dados.js'
import * as estudos from '../src/estudos.js'
import { dayKey } from '../src/tempo.js'

let notebook
const material = (key, more = {}) => dados.save(null, 'material', { key, kind: 'video', size: 1, sha256: key, notebook_id: notebook, for_ai: 1, position: null, stopped_at: 0, seen_at: null, ...more })
before(async () => {
  await dados.open('estudos')
  notebook = await dados.save(null, 'notebook', { name: 'Redes' })
  for (const name of ['Aula 10.mp4', 'Aula 2.mp4', 'Aula 1.mp4']) await material(`Redes/${name}`)
})

test('as aulas vêm em ordem, e a posição escolhida vale mais', async () => {
  assert.deepEqual(estudos.lessonsOf('Redes').map(estudos.titleOf), ['Aula 1', 'Aula 2', 'Aula 10'])
  assert.equal(estudos.titleOf(estudos.nextOf(estudos.byKey('Redes/Aula 1.mp4'))), 'Aula 2')
  await dados.save(estudos.byKey('Redes/Aula 10.mp4').uid, 'material', { position: 0 })
  assert.deepEqual(estudos.lessonsOf('Redes').map(estudos.titleOf), ['Aula 10', 'Aula 1', 'Aula 2'])
})

test('assistir guarda o ponto, e quase no fim conta como vista', async () => {
  const { uid } = estudos.byKey('Redes/Aula 1.mp4')
  await conquistas.create({ area: 'study', title: 'Primeira aula', measure: 'study.lessons', target: 1, subject: 'Redes' })
  await conquistas.fresh('study')
  await estudos.keepPlace(uid, 40.5, 100)
  assert.equal(dados.find(uid).stopped_at, 40)
  await estudos.keepPlace(uid, 98, 100)
  assert.ok(dados.find(uid).seen_at)
  assert.deepEqual((await conquistas.fresh('study')).map((item) => item.title), ['Primeira aula'])
  assert.deepEqual(cadernos.studyDays(notebook), [dayKey(new Date())])
})

test('os momentos de uma aula', () => {
  assert.equal(estudos.momentText(3700), '1:01:40')
  assert.equal(estudos.momentOf('1:01:40'), 3700)
  assert.equal(estudos.momentOf('p. 12'), null)
})

test('o que é só da pessoa não chega à IA', async () => {
  await cadernos.addSource(notebook, 'Aula 2', 'mp4', [['O segredo é jabuticaba.', '0:05']], 1)
  const [source] = cadernos.sources(notebook)
  await dados.save(source.uid, 'source', { material: 'Redes/Aula 2.mp4' })
  await estudos.setSourceForAi(dados.find(source.uid), false)
  assert.equal(estudos.byKey('Redes/Aula 2.mp4').for_ai, 0)
  assert.equal((await cadernos.passagesOf(notebook)).length, 1)
  assert.equal((await cadernos.passagesOf(notebook, true)).length, 0)
  await cadernos.ask(notebook, 'jabuticaba')
  assert.equal(cadernos.entries(notebook)[0].citations.length, 1)
  assert.equal(cadernos.entriesForAi(notebook).length, 0)
  await assert.rejects(cadernos.askAi(notebook, 'jabuticaba'), /só suas/)
  assert.deepEqual(estudos.openToAi([{ sha256: 'Redes/Aula 2.mp4', name: 'Aula 2.mp4' }, { sha256: 'x', name: 'x.mp4' }]).map((item) => item.name), ['x.mp4'])
})

test('o dever de casa é uma tarefa que pode atrasar e mudar', async () => {
  const start = new Date(Date.now() + 7_200_000)
  await estudos.give(notebook, 'exercises', start, { what: 'exercícios 1 a 5' })
  let [item] = estudos.homework(notebook)
  assert.equal(item.task.title, 'Exercícios: Redes, exercícios 1 a 5')
  assert.equal(new Date(item.task.due_datetime) - new Date(item.task.start_datetime), 40 * 60_000)
  await estudos.changeTime(item, new Date(Date.now() - 86_400_000))
  ;[item] = estudos.homework(notebook)
  assert.ok(estudos.isLate(item))
  await estudos.setDone(item, true)
  assert.ok(estudos.isDone(estudos.homework(notebook)[0]))
  assert.match(estudos.progress(), /1 feitos, 0 abertos/)
  await assert.rejects(estudos.give(notebook, 'lesson', start), /videoaula/)
  await estudos.removeHomework(item)
  assert.equal(estudos.homework().length, 0)
})

test('um intervalo curto fora de casa serve só para cartões', () => {
  const day = new Date(Date.now() + 86_400_000)
  const at = (hour, minute = 0) => new Date(day.getFullYear(), day.getMonth(), day.getDate(), hour, minute)
  estudos.schedule.freeSlots = (asked) => (dayKey(asked) === dayKey(day)
    ? [{ start: at(8), end: at(9), label: 'manhã', light: false }, { start: at(12), end: at(12, 30), label: 'almoço', light: true }] : [])
  assert.deepEqual(estudos.suggest('exercises').map((item) => item.label), ['manhã'])
  assert.deepEqual(estudos.suggest('cards').map((item) => item.label), ['almoço', 'manhã'])
  estudos.schedule.freeSlots = () => []
})
