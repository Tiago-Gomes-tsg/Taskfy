// O modo ameaça: as regras são as do PC, os sons também, e ele fica longe do que importa.
import assert from 'node:assert/strict'
import 'fake-indexeddb/auto'
import { execFileSync } from 'node:child_process'
import { readdirSync } from 'node:fs'
import { register } from 'node:module'
import path from 'node:path'
import { before, test } from 'node:test'

register(`data:text/javascript,${encodeURIComponent(`
export async function load(url, context, next) {
  const result = await next(url, context)
  if (url.endsWith('/src/tela.js')) result.source = String(result.source).replace(/import\\.meta\\.glob\\([^)]*\\)/, '{}')
  return result
}`)}`)
const { Game, BOSS_LIFE, WAVES } = await import('../src/ameaca/jogo.js')
const { make, RATE } = await import('../src/ameaca/som.js')
const { default: RECIPES } = await import('../src/ameaca/sons.json', { with: { type: 'json' } })
const { BUSY, chance, PACES, reason } = await import('../src/ameaca/modo.js')
const dados = await import('../src/dados.js')
const estado = await import('../src/olho/estado.js')

const python = (code) => JSON.parse(execFileSync(process.env.TASKFY_PYTHON, ['-c', code], {
  cwd: path.resolve(import.meta.dirname, '../..'), encoding: 'utf8', maxBuffer: 1e8, env: { ...process.env, PYTHONUTF8: '1', PYTHONPATH: '.' },
}))
before(() => dados.open('ameaca'))

test('o jogo é o mesmo do PC, passo a passo', () => {
  // As mesmas ordens dos dois lados: anda, atira, e em um momento pula para a última onda.
  const wanted = python(`
import json, math
from taskfy.ui.threat.game import Game
out = []
for width, height, seed in ((72, 150, 7), (178, 100, 12345), (120, 100, 2000000000)):
    game = Game(width, height, seed)
    for step in range(6000):
        if step == 2500 and game.wave < 3:
            game.wave = 2; game._next_wave()
        goal = width / 2 + width * 0.4 * math.sin(step / 90) if step % 700 < 400 else None
        game.step((step // 300) % 3 - 1 if goal is None else 0, step % 500 < 420, goal)
        if step % 250 == 0 or game.over:
            out.append([round(game.x, 6), game.score, game.lives, game.wave, game.over, len(game.minions), len(game.bits), len(game.shots), len(game.spits), game.eye_life, round(game.eye_x, 6), len(game.said), game.seed])
        if game.over: break
print(json.dumps(out))`)
  const found = []
  const fixed = (value) => Number(value.toFixed(6))
  for (const [width, height, seed] of [[72, 150, 7], [178, 100, 12345], [120, 100, 2000000000]]) {
    const game = new Game(width, height, seed)
    for (let step = 0; step < 6000; step += 1) {
      if (step === 2500 && game.wave < 3) {
        game.wave = 2
        game.nextWave()
      }
      const goal = step % 700 < 400 ? width / 2 + width * 0.4 * Math.sin(step / 90) : null
      game.step(goal === null ? (Math.floor(step / 300) % 3) - 1 : 0, step % 500 < 420, goal)
      if (step % 250 === 0 || game.over) found.push([fixed(game.x), game.score, game.lives, game.wave, game.over, game.minions.length, game.bits.length, game.shots.length, game.spits.length, game.eyeLife, fixed(game.eyeX), game.said.length, game.seed])
      if (game.over) break
    }
  }
  assert.ok(found.length > 15)
  assert.equal(found.length, wanted.length)
  found.forEach((row, at) => row.forEach((value, column) => (typeof value === 'number'
    ? assert.ok(Math.abs(value - wanted[at][column]) < 1e-4, `linha ${at}, coluna ${column}: ${value} e ${wanted[at][column]}`)
    : assert.equal(value, wanted[at][column]))))
})

test('dá para ganhar em um celular em pé', () => {
  let won = 0
  for (let seed = 1; seed <= 6; seed += 1) {
    const game = new Game(72, 150, seed)
    for (let step = 0; step < 60 * 300 && !game.over; step += 1) {
      let goal = game.minions.length ? game.minions.reduce((one, other) => (Math.abs(other.x - game.x) < Math.abs(one.x - game.x) ? other : one)).x : game.eyeX
      for (const shot of game.spits) if (Math.abs(shot.x - game.x) < 5 && game.y - shot.y < 22) goal = game.x + (shot.x < game.x ? 9 : -9)
      if (game.beamAt >= 0 && Math.abs(game.beamX - game.x) < 8) goal = game.beamX + (game.beamX < 36 ? 10 : -10)
      game.step(0, true, goal)
    }
    won += game.over === 'won'
  }
  assert.ok(won >= 2, `${won} vitórias`)
  assert.ok(WAVES === 3 && BOSS_LIFE > 0)
})

test('os sons têm as receitas do PC, o tamanho certo e nunca estouram', () => {
  assert.deepEqual(RECIPES, python('import json; from taskfy.ui.threat.sounds import RECIPES; print(json.dumps(RECIPES))'))
  for (const [name, recipe] of Object.entries(RECIPES)) {
    const sound = make(name)
    assert.ok(Math.abs(sound.length / RATE - recipe.long) < 0.01, name)
    const peak = sound.reduce((most, value) => Math.max(most, Math.abs(value)), 0)
    assert.ok(peak > 0.1 && peak <= 0.91, `${name}: ${peak}`)
  }
  const loop = make('drone')
  assert.ok(Math.abs(loop[0] - loop.at(-1)) < 0.1)
})

test('fica longe do que importa, e as telas existem', async () => {
  const screens = readdirSync(path.join(import.meta.dirname, '../src/telas')).map((file) => file.slice(0, -3))
  for (const name of Object.keys(BUSY)) assert.ok(screens.includes(name), name)
  assert.match(reason('foco'), /Foco/)
  assert.equal(reason('hoje'), '')
  estado.show('speaking', { source: 'briefing' })
  assert.match(reason('hoje'), /falando/)
  estado.show('idle', { source: 'briefing' })
  await dados.set('focus', { started_at: dados.utcNow(), paused_at: null })
  assert.match(reason('hoje'), /foco/)
  await dados.set('focus', null)
})

test('vem no tempo prometido, e nunca antes do mínimo', () => {
  assert.equal(chance(11, 1, PACES.normal, 0), false)
  let total = 0
  const times = 4000
  for (let turn = 0; turn < times; turn += 1) {
    let used = 0
    do used += 0.5
    while (!chance(used, 0.5, PACES.normal))
    total += used
  }
  assert.ok(Math.abs(total / times - PACES.normal[1]) < 3)
})
