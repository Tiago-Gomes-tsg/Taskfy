// O olho que acompanha: o desenho, o estado, a personagem e o lugar onde ele para.
import assert from 'node:assert/strict'
import 'fake-indexeddb/auto'
import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { before, test } from 'node:test'
import * as dados from '../src/dados.js'
import { drawing, MENACE, POSES, RAGE, RAMP, variationFor } from '../src/olho/desenho.js'
import * as estado from '../src/olho/estado.js'
import * as persona from '../src/persona.js'

const python = (code) => JSON.parse(execFileSync(process.env.TASKFY_PYTHON, ['-c', code], {
  cwd: path.resolve(import.meta.dirname, '../..'), encoding: 'utf8', maxBuffer: 1e8, env: { ...process.env, PYTHONUTF8: '1', PYTHONPATH: '.' },
}))
before(() => dados.open('olho'))

test('o olho do celular é o mesmo do PC', () => {
  const cases = []
  for (const [columns, rows] of [[41, 11], [60, 24]]) {
    // O sinal que falha é sorteado, e por isso fica fora da comparação.
    for (const state of Object.keys(POSES).filter((key) => key !== 'error')) {
      for (const agent of ['claude', 'hermes', 'codex', 'grok']) cases.push([columns, rows, state, agent])
    }
  }
  const wanted = python(`
import json
from taskfy.ui.holo import eye
out = []
for columns, rows, state, agent in json.loads('''${JSON.stringify(cases)}'''):
    light, signs, warm = eye.EyeDrawing(columns, rows, (5, 9)).draw(eye.POSES[state], eye.variation_for(agent), 1.3, 0.7, (0.3, 0.1), 0.9, 0.5)
    out.append([light.clip(0, 1).ravel().round(4).tolist(), warm.ravel().round(4).tolist()])
print(json.dumps(out))`)
  cases.forEach(([columns, rows, state, agent], index) => {
    const { light, warm } = drawing(columns, rows, [5, 9]).draw(POSES[state], variationFor(agent), 1.3, 0.7, [0.3, 0.1], 0.9, 0.5)
    const [lights, colours] = wanted[index]
    // Os pontos soltos do branco do olho são sorteados de outro jeito.
    const different = lights.filter((value, at) => Math.abs(value - light[at]) > 0.02 && ![value, light[at]].every((one) => one < 0.14)).length
    assert.ok(different <= 2, `${state} ${agent} ${columns}: ${different} letras diferentes`)
    assert.ok(colours.every((value, at) => Math.abs(value - warm[at]) < 0.001))
  })
})

test('o olho em fúria é o mesmo do PC', () => {
  const [lights, marks] = python(`
import json
from taskfy.ui.holo import ascii, eye
light, signs, warm = eye.EyeDrawing(60, 24, (5, 9)).draw(eye.RAGE, eye.MENACE, 1.3, 0.7, (0.3, 0.1), 0.9, 0.5)
print(json.dumps([light.clip(0, 1).ravel().round(4).tolist(), [ascii._ALL[one] if one >= 0 else '' for one in signs.ravel()]]))`)
  const { light, signs } = drawing(60, 24, [5, 9]).draw(RAGE, MENACE, 1.3, 0.7, [0.3, 0.1], 0.9, 0.5)
  const different = lights.filter((value, at) => Math.abs(value - light[at]) > 0.02 && ![value, light[at]].every((one) => one < 0.14 || (one > 0.37 && one < 0.53))).length
  assert.ok(different <= 4, `${different} letras diferentes`)
  assert.ok(marks.every((mark, at) => !mark || mark === signs[at]))
})

test('o olho com erro continua inteiro', () => {
  const { light, signs } = drawing(41, 11, [5, 9]).draw(POSES.error, variationFor(''), 3, 0, [0, 0], 1, 0)
  assert.ok(light.every(Number.isFinite))
  assert.ok(signs.every((mark) => RAMP.includes(mark) || '/\\-='.includes(mark)))
})

test('aparece o estado que mais importa', () => {
  estado.show('thinking', { agent: 'hermes', source: 'agent', where: '#/conversa/aqui/1' })
  estado.show('listening')
  assert.deepEqual([estado.now.state, estado.now.source], ['listening', 'voice'])
  estado.show('idle')
  assert.deepEqual([estado.now.state, estado.now.agent, estado.now.where], ['thinking', 'hermes', '#/conversa/aqui/1'])
  assert.throws(() => estado.show('dormindo'))
  estado.show('idle', { source: 'agent' })
})

test('a personagem é a mesma do PC e o nome é fácil de trocar', async () => {
  const [name, text] = python('import json; from taskfy.core.persona import *; print(json.dumps([DEFAULT_NAME, persona("Lua")]))')
  assert.equal(persona.DEFAULT, name)
  assert.equal(persona.persona('Lua'), text)
  assert.equal(persona.name(), 'Irmã Olho')
  await persona.heard('Nome do PC')
  assert.equal(persona.name(), 'Nome do PC')
  await persona.rename('  Lua   Nova ')
  assert.equal(persona.name(), 'Lua Nova')
  await persona.rename(' ')
  assert.equal(persona.name(), 'Nome do PC')
})
