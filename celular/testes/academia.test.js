import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { after, before, test } from 'node:test'
import * as academia from '../src/academia.js'
import * as conexao from '../src/conexao.js'
import * as conquistas from '../src/conquistas.js'
import * as corpo from '../src/corpo.js'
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

test('subir a carga dá conquista, e desfazer corrige o peso e a meta', async () => {
  const uid = await academia.saveExercise({ name: 'Terra', muscle: 'Costas', notes: ' Pés juntos ' })
  assert.equal(dados.find(uid).notes, 'Pés juntos')
  await past(uid, 5, 10, 80)
  await past(uid, 2, 10, 75)
  await conquistas.create({ area: 'gym', title: 'Cem no terra', measure: 'gym.load', subject: 'terra', target: 100 })
  await conquistas.fresh('gym')
  await academia.setLoad(uid, 120)
  assert.deepEqual((await conquistas.fresh('gym')).map((item) => item.title).sort(), ['Cem no terra', 'Terra: 120 kg'])
  const [record] = conquistas.earned('gym').filter((item) => item.fix && item.title.startsWith('Terra'))
  assert.deepEqual([record.detail, record.fix.value], ['40 kg acima do recorde anterior, de 80 kg', 75])
  await conquistas.undo(record)
  assert.deepEqual(academia.bests().get(uid).map((item) => item.value), [80, 75])
  assert.deepEqual(conquistas.waiting('gym').map((item) => item.progressText), ['80 de 100 kg'])

  await academia.log(uid, 5, 820)
  await academia.log(uid, 5, 82.5)
  await conquistas.undo(conquistas.earned('gym').find((item) => item.title === 'Terra: 820 kg'), 85)
  assert.ok(conquistas.earned('gym').some((item) => item.title === 'Terra: 85 kg'))
  await dados.erase(...academia.today().filter((item) => item.exercise_id === uid).map((item) => item.uid))
})

test('a sugestão sobe a carga só quando tudo foi feito', async () => {
  const uid = await academia.saveExercise({ name: 'Rosca martelo', muscle: 'Bíceps' })
  await past(uid, 3, 10, 12)
  assert.equal(academia.suggestion({ exercise_id: uid, sets: 2, reps: 10 }), null)
  await past(uid, 3, 10, 12)
  assert.equal(academia.suggestion({ exercise_id: uid, sets: 2, reps: 10 }), 14.5)
  await academia.setLoad(uid, 14)
  assert.deepEqual(academia.guess(uid), { weight: 14, reps: 10 })
  assert.equal(academia.suggestion({ exercise_id: uid, sets: 2, reps: 10 }), null)
})

test('medidas, foto, carga e metas chegam iguais ao computador', async () => {
  const [exercise] = academia.exercises()
  await academia.setPhoto(exercise.uid, 'data:image/jpeg;base64,/9j/AAAA')
  assert.equal(academia.photoOf(exercise.uid), 'data:image/jpeg;base64,/9j/AAAA')
  await assert.rejects(academia.setPhoto(exercise.uid, 'data:image/svg+xml;base64,PHN2Zz4='), /foto/)
  await corpo.save({ height: 180, weight: 81 }, '2026-01-10')
  await corpo.save({ weight: 80.5 }, '2026-01-10')
  await assert.rejects(corpo.save({ weight: 80, height: 1.8 }), /Altura/)
  assert.equal(corpo.massIndex(corpo.history()), 24.8)
  await conexao.sync()
  const [loads, photos, body, earned, waiting] = await pc.run('gym_more')
  assert.deepEqual([loads.length, photos, body], [1, [6], { height: [180], weight: [80.5] }])
  assert.deepEqual(earned, conquistas.earned('gym').map((item) => item.title).sort())
  assert.deepEqual(waiting, conquistas.waiting('gym').map((item) => [item.title, item.progressText]))
  await academia.setPhoto(exercise.uid, null)
  await conexao.sync()
  assert.deepEqual((await pc.run('gym_more'))[1], [])
})

test('faixa, descanso, observação e plano do treino chegam iguais ao computador', async () => {
  const { run } = await import('../src/agente/ferramentas.js')
  await run('montar_treino', {
    nome: 'Treino C', dias: ['Sexta'], descricao: 'Foco em pernas', cardio: 10, cardio_max: 15, duracao: 65, duracao_max: 85, calorias: 390, calorias_max: 690,
    exercicios: [{ nome: 'Rosca de punho', series: 3, repeticoes: 12, repeticoes_max: 15, descanso: 150, observacao: 'Ou na polia' }],
  })
  await run('montar_treino', { nome: 'treino c', exercicios: [{ nome: 'rosca de punho', series: 4 }] })
  const workout = academia.workouts().find((item) => item.about)
  const [item] = academia.items(workout.uid)
  assert.deepEqual([item.sets, item.reps, item.reps_max, academia.daysOf(workout)], [4, 12, 15, [4]])
  assert.equal(academia.planText(workout), 'Cardio de 10 a 15 min, duração de 65 a 85 min, gasto estimado de 390 a 690 kcal')
  assert.match(await run('ver_academia', {}), /Rosca de punho \(Antebraço\): 4 × 12 a 15 rep\., descanso de 2min 30s\. Observação: Ou na polia/)
  await assert.rejects(academia.planItem(item.uid, 3, 12, 8), /segundo número/)
  await conexao.sync()
  const there = (await pc.run('gym_plans')).find(([, about]) => about)
  assert.deepEqual(there, ['treino c', 'Foco em pernas', 10, 15, 65, 85, 390, 690, [['Rosca de punho', 'Antebraço', 150, 'Ou na polia', 12, 15]]])
})

test('o desenho e a faixa de descanso chegam iguais ao computador', async () => {
  const { run } = await import('../src/agente/ferramentas.js')
  const names = [...academia.drawings.values()].flatMap((item) => [item.name, ...item.words]).concat('Remada curvada ou na máquina', 'SUPINO RETO HALTER', 'Supino guilhotina', 'Aparelho azul', '')
  assert.deepEqual(names.map((name) => academia.drawingByName(name)?.key ?? null), await pc.run('gym_names', names))
  assert.match(await run('editar_exercicio', { exercicio: 'Aparelho azul', musculo: 'Peito', desenho: 'pec-deck', descanso: 90, descanso_max: 120 }), /1min 30s a 2min salvo\. Desenho: Crucifixo na máquina/)
  const uid = academia.exercises().find((item) => item.name === 'Aparelho azul').uid
  await conexao.sync()
  const there = (await pc.run('gym_drawings')).find(([name]) => name === 'Aparelho azul')
  assert.deepEqual(there, ['Aparelho azul', 'pec-deck', 90, 120, 'pec-deck'])
  await academia.saveExercise({ name: 'Aparelho azul', muscle: 'Peito', rest_seconds: 60 }, uid) // O que não é dito fica.
  assert.deepEqual([dados.find(uid).drawing, academia.restText(dados.find(uid))], ['pec-deck', '1min a 2min'])
  await assert.rejects(academia.saveExercise({ name: 'Aparelho azul', muscle: 'Peito', drawing: 'nada' }, uid), /não existe/)
  await assert.rejects(academia.saveExercise({ name: 'Aparelho azul', muscle: 'Peito', rest_seconds: 120, rest_max: 60 }, uid), /segundo número/)
  await run('editar_exercicio', { exercicio: 'Aparelho azul', desenho: 'nenhum' })
  assert.match(await run('ver_desenhos', {}), /Aparelho azul \(Peito\): escolheu ficar sem/)
  assert.match(await run('ver_desenhos', { busca: 'crucifixo máquina' }), /pec-deck: /)
})

test('a IA do celular alcança o que a tela da academia faz', async () => {
  const { run, levelOf } = await import('../src/agente/ferramentas.js')
  await run('montar_treino', { nome: 'Treino Z', exercicios: ['Voador', 'Leg press', 'Stiff'].map((nome) => ({ nome })) })
  await run('montar_treino', { nome: 'Treino Z', novo_nome: 'Treino Y', tirar: ['Leg press'], ordem: ['Stiff'] })
  const workout = academia.workouts().find((item) => item.name === 'Treino Y')
  assert.deepEqual(academia.items(workout.uid).map((item) => item.exercise.name), ['Stiff', 'Voador'])
  await run('registrar_serie', { exercicio: 'Stiff', repeticoes: 10, carga: 400 })
  assert.match(await run('corrigir_serie', { exercicio: 'Stiff', carga: 40 }), /40 kg × 10/)
  await run('apagar_da_academia', { tipo: 'serie', nome: 'Stiff' })
  await assert.rejects(run('corrigir_serie', { exercicio: 'Stiff', carga: 40 }), /0 séries/)
  await assert.rejects(run('apagar_da_academia', { tipo: 'treino', nome: 'Treino' }), /nome completo/)
  await run('apagar_da_academia', { tipo: 'treino', nome: 'Treino Y' })
  assert.ok(!academia.workouts().some((item) => item.name === 'Treino Y'))
  await run('criar_conquista', { area: 'academia', titulo: 'Dez barras' })
  assert.equal(await run('marcar_conquista', { titulo: 'Dez barras' }), 'Conquistada: Dez barras')
  await run('apagar_da_academia', { tipo: 'meta', nome: 'Dez barras' })
  assert.ok(!conquistas.earned('gym').some((item) => item.title === 'Dez barras'))
  assert.deepEqual(['apagar_da_academia', 'editar_exercicio', 'ver_desenhos'].map((name) => levelOf(name)), ['delete', 'change', 'read'])
})

test('os exercícios antigos recebem a sugestão do grupo novo', async () => {
  for (const [name, muscle] of [['Encolhimento', 'Costas'], ['Panturrilha em pé', 'Pernas'], ['Encolhimento abdominal', 'Abdômen']]) await academia.saveExercise({ name, muscle })
  const found = academia.misplaced()
  assert.deepEqual(found.map(([item, muscle]) => [item.name, muscle]), [['Encolhimento', 'Trapézio'], ['Panturrilha em pé', 'Panturrilha']])
  await academia.setMuscle(found[0][0].uid, found[0][1])
  assert.equal(academia.misplaced().length, 1)
})

test('os grupos e as faixas são os mesmos do computador', () => {
  const source = fs.readFileSync(new URL('../../taskfy/core/services/gym_service.py', import.meta.url), 'utf8')
  const there = source.slice(source.indexOf('MUSCLES = ('), source.indexOf('# Groups that came later'))
  assert.deepEqual(academia.MUSCLES, [...there.matchAll(/"([^"]+)"/g)].map(([, name]) => name))
  const most = source.match(/^MOST = (\{.*?\})/m)[1]
  assert.deepEqual(Object.fromEntries(academia.PLANS.map(([key, , , limit]) => [key, limit])), JSON.parse(most))
})

test('as medidas do corpo são as mesmas do computador', () => {
  const source = fs.readFileSync(new URL('../../taskfy/core/services/body_service.py', import.meta.url), 'utf8')
  const there = [...source.matchAll(/Size\("(\w+)", "([^"]+)", "([^"]+)", (\d+), (\d+)\)/g)].map(([, ...item]) => item.join())
  assert.deepEqual(corpo.SIZES.map((item) => Object.values(item).join()), there)
})
