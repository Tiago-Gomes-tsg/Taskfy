import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import * as dados from '../src/dados.js'
import * as descanso from '../src/descanso.js'

test('o descanso continua depois de fechar o aplicativo, e acaba na hora', async () => {
  await dados.open('descanso')
  const now = Date.now()
  await descanso.start({ rest_seconds: 60, rest_max: 90 }, '2ª série de Exercício alfa', now)
  await dados.open('descanso')
  assert.deepEqual(descanso.current(), { least: now + 60_000, most: now + 90_000, next: '2ª série de Exercício alfa' })
  await descanso.add(30)
  assert.deepEqual([descanso.current().least, descanso.current().most], [now + 90_000, now + 120_000])
  assert.equal(descanso.current(now + 120_000), null)
  await descanso.stop()
  assert.equal(descanso.current(), null)
  // Passado o menor tempo, mais 30 segundos só mudam o fim.
  await descanso.start({ rest_seconds: 60, rest_max: 90 }, '', now - 70_000)
  await descanso.add(30)
  assert.deepEqual([descanso.current().least, descanso.current().most], [now - 10_000, now + 50_000])
  // Sem descanso no exercício, o anterior também para.
  await descanso.start({ rest_seconds: 0, rest_max: 0 }, '')
  assert.equal(descanso.current(), null)
})
