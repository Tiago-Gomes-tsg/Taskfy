import assert from 'node:assert/strict'
import { test } from 'node:test'
import { MOST, around, settle } from '../src/lupa.js'

const box = { width: 360, height: 600 }
const page = { width: 330, height: 500 }

test('a pinça deixa parado o ponto debaixo dos dedos', () => {
  const before = { scale: 1.5, x: -40, y: -70 }
  const after = around(before, 1.8, 120, 300)
  for (const [side, point] of [['x', 120], ['y', 300]]) {
    assert.ok(Math.abs((point - before[side]) / before.scale - (point - after[side]) / after.scale) < 1e-9)
  }
})

test('a pinça não passa do limite nem fica menor que a página normal', () => {
  assert.equal(around({ scale: 4, x: 0, y: 0 }, 10, 5, 5).scale, MOST)
  assert.equal(around({ scale: 2, x: 0, y: 0 }, 0.1, 5, 5).scale, 1)
})

test('a página ampliada anda para os dois lados juntos e para na borda', () => {
  assert.deepEqual(settle({ scale: 3, x: -100, y: -250 }, page, box), { scale: 3, x: -100, y: -250 })
  assert.deepEqual(settle({ scale: 3, x: 50, y: -5000 }, page, box), { scale: 3, x: 0, y: -900 })
  assert.deepEqual(settle({ scale: 1, x: 80, y: 80 }, page, box), { scale: 1, x: 15, y: 50 })
})
