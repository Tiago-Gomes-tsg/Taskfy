import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { before, test } from 'node:test'
import * as conquistas from '../src/conquistas.js'
import * as dados from '../src/dados.js'

let done = 0
before(async () => {
  await dados.open('conquistas')
  conquistas.addMeasure({ key: 'study.test', area: 'study', title: 'Cartões revisados', unit: 'cartões', value: () => done })
})

test('a meta é ganha sozinha, e desfeita só volta com mais', async () => {
  await conquistas.create({ area: 'study', title: 'Dez cartões', measure: 'study.test', target: 10 })
  assert.deepEqual(await conquistas.fresh('study'), [])
  done = 4
  assert.deepEqual(conquistas.waiting('study').map((item) => [item.progress, item.progressText]), [[0.4, '4 de 10 cartões']])
  done = 12
  assert.deepEqual((await conquistas.fresh('study')).map((item) => item.title), ['Dez cartões'])
  assert.deepEqual(await conquistas.fresh('study'), [])

  await conquistas.undo(conquistas.earned('study')[0])
  assert.deepEqual(await conquistas.fresh('study'), [])
  done = 13
  assert.equal((await conquistas.fresh('study')).length, 1)
  await conquistas.undo(conquistas.earned('study')[0])
  done = 2
  await conquistas.settle()
  done = 10
  assert.equal((await conquistas.fresh('study')).length, 1)
})

test('à mão, e o que não vale é recusado', async () => {
  const uid = await conquistas.create({ area: 'life', title: 'Li um livro' })
  await conquistas.give(uid)
  assert.equal(conquistas.earned('life').length, 1)
  await assert.rejects(conquistas.create({ area: 'life', title: 'li um LIVRO' }), /Já existe/)
  await assert.rejects(conquistas.create({ area: 'life', title: 'Outra', measure: 'study.test' }), /Medidas/)
  await assert.rejects(conquistas.create({ area: 'study', title: 'Outra', measure: 'study.test', target: 5 }), /já passou/)
})
