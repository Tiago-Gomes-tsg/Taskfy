import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { after, before, test } from 'node:test'
import * as academia from '../src/academia.js'
import * as conexao from '../src/conexao.js'
import * as conquistas from '../src/conquistas.js'
import * as corpo from '../src/corpo.js'
import * as dados from '../src/dados.js'
import * as feito from '../src/treino_feito.js'
import { dayKey } from '../src/tempo.js'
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
  assert.deepEqual([mine.name, academia.daysOf(mine)], [workout, [1, 4]])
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
    nome: 'Circuito', dias: ['Terça'], descricao: 'Foco em equilíbrio', cardio: 5, cardio_max: 20, duracao: 40, duracao_max: 55, calorias: 200, calorias_max: 310,
    exercicios: [{ nome: 'Flexão de punho', musculo: 'Antebraço', series: 3, repeticoes: 9, repeticoes_max: 14, descanso: 105, observacao: 'Com calma' }],
  })
  await run('montar_treino', { nome: 'circuito', exercicios: [{ nome: 'flexão de punho', series: 4 }] })
  const workout = academia.workouts().find((item) => item.about)
  const [item] = academia.items(workout.uid)
  assert.deepEqual([item.sets, item.reps, item.reps_max, academia.daysOf(workout)], [4, 9, 14, [1]])
  assert.equal(academia.planText(workout), 'Cardio de 5 a 20 min, duração de 40 a 55 min, gasto estimado de 200 a 310 kcal')
  assert.match(await run('ver_academia', {}), /Flexão de punho \(Antebraço\): 4 × 9 a 14 rep\., descanso de 1min 45s\. Observação: Com calma/)
  await assert.rejects(academia.planItem(item.uid, 3, 12, 8), /segundo número/)
  await conexao.sync()
  const there = (await pc.run('gym_plans')).find(([, about]) => about)
  assert.deepEqual(there, ['circuito', 'Foco em equilíbrio', 5, 20, 40, 55, 200, 310, [['Flexão de punho', 'Antebraço', 105, 'Com calma', 9, 14]]])
})

test('o desenho e a faixa de descanso chegam iguais ao computador', async () => {
  const { run } = await import('../src/agente/ferramentas.js')
  const names = [...academia.drawings.values()].flatMap((item) => [item.name, ...item.words]).concat('Agachamento ou no hack', 'SUPINO RETO HALTER', 'Supino guilhotina', 'Aparelho azul', '')
  assert.deepEqual(names.map((name) => academia.drawingByName(name)?.key ?? null), await pc.run('gym_names', names))
  assert.match(await run('editar_exercicio', { exercicio: 'Aparelho azul', musculo: 'Peito', desenho: 'pec-deck', descanso: 80, descanso_max: 110 }), /1min 20s a 1min 50s salvo\. Desenho: Crucifixo na máquina/)
  const uid = academia.exercises().find((item) => item.name === 'Aparelho azul').uid
  await conexao.sync()
  const there = (await pc.run('gym_drawings')).find(([name]) => name === 'Aparelho azul')
  assert.deepEqual(there, ['Aparelho azul', 'pec-deck', 80, 110, 'pec-deck'])
  await academia.saveExercise({ name: 'Aparelho azul', muscle: 'Peito', rest_seconds: 60 }, uid) // O que não é dito fica.
  assert.deepEqual([dados.find(uid).drawing, academia.restText(dados.find(uid))], ['pec-deck', '1min a 1min 50s'])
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
  for (const [name, muscle] of [['Encolhimento com barra', 'Costas'], ['Panturrilha unilateral', 'Pernas'], ['Encolhimento abdominal', 'Abdômen']]) await academia.saveExercise({ name, muscle })
  const found = academia.misplaced()
  assert.deepEqual(found.map(([item, muscle]) => [item.name, muscle]), [['Encolhimento com barra', 'Trapézio'], ['Panturrilha unilateral', 'Panturrilha']])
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

/** O que cada aparelho calcula sobre os pesos, para comparar um com o outro. */
function weights() {
  const bests = academia.bests()
  const plans = new Map(academia.workouts().flatMap((workout) => academia.items(workout.uid)).map((item) => [item.exercise_id, item]))
  const round = (value) => Math.round(value * 1000) / 1000
  const order = (one, other) => (one[0] < other[0] ? -1 : one[0] > other[0] ? 1 : one[1] < other[1] ? -1 : 1)
  return [
    academia.exercises().map(({ uid, name, kind, counts }) => [
      name, counts ?? '', academia.countsByName(name), Object.values(academia.guess(uid, 10)), plans.has(uid) ? academia.suggestion(plans.get(uid)) : null,
      (bests.get(uid) ?? []).map((item) => [item.value, item.counted]),
      academia.history(uid).map((item) => [item.best, round(item.volume), round(item.estimate), academia.setsText(kind, item.sets)]),
      dados.list('gym_load').filter((item) => item.exercise_id === uid).map((item) => [item.weight, item.counts ?? '']).sort(order),
    ]).sort(order),
    conquistas.earned('gym').map((item) => [item.title, item.detail]).sort(order),
  ]
}

test('cada jeito de contar o peso dá as mesmas contas no celular e no computador', async () => {
  const { run } = await import('../src/agente/ferramentas.js')
  for (const uid of [...dados.list('gym_set'), ...dados.list('gym_load')].map((item) => item.uid)) await dados.erase(uid)
  const names = ['Rosca com halter', 'Agachamento com barra', 'Barra fixa', 'Graviton', 'Remada articulada']
  const workout = await academia.saveWorkout('Pesos', [])
  const uids = []
  for (const name of names) {
    uids.push(await academia.saveExercise({ name, muscle: 'Costas' }))
    await academia.addItem(workout, uids.at(-1), 2, 8)
  }
  assert.deepEqual(names.map(academia.countsByName), ['side', 'total', '', 'assist', ''])
  let seed = 7
  const pick = (size) => { seed = (seed * 48271) % 2147483647; return seed % size }
  const ways = ['total', 'side', 'body', 'assist', '']
  for (let round = 0; round < 6; round += 1) {
    for (const [index, uid] of uids.entries()) {
      for (let count = 0; count < 3; count += 1) {
        const made = await academia.logOnly(uid, 5 + pick(6), 10 + pick(9) * 2.5)
        if (pick(3) === 0) {
          const set = dados.find(made)
          const change = academia.countedOf(set) === 'assist' ? 5 : -5
          await academia.changeSet(set, set.reps, set.weight, [{ weight: set.weight + change, reps: 4 }, { weight: set.weight + change * 1.5, reps: 2 }])
        }
        await dados.save(made, 'gym_set', { done_at: daysAgo(1 + pick(12) + (index * 10 + count + round * 100) / 86400) })
      }
      if (pick(2)) await academia.setLoad(uid, 10 + pick(9) * 2.5)
      const before = academia.history(uid).flatMap((item) => item.sets.map((set) => [set.weight, set.reps, set.drops]))
      if (round % 2) await academia.setCounts(uid, ways[pick(5)], [true, false, undefined][pick(3)])
      assert.deepEqual(academia.history(uid).flatMap((item) => item.sets.map((set) => [set.weight, set.reps, set.drops])), before)
    }
    await conexao.sync()
    if (round % 2 === 0) {
      await pc.run('gym_counts', names.map((name) => [name, ways[pick(5)], [true, false, null][pick(3)]]))
      await conexao.sync()
    }
    assert.deepEqual(weights(), await pc.run('gym_weights'), `rodada ${round}`)
  }
  const drops = Array.from({ length: 60 }, () => [pick(400) * 0.5, 1 + pick(12), pick(16), ways[pick(5)]])
  const there = await pc.run('gym_drops', drops)
  assert.deepEqual(drops.map(([weight, reps, goal, way]) => Object.values(academia.nextDrop({ weight, reps }, goal, way))), there.map(([next]) => next))

  // A IA ajusta vários de uma vez e registra a redução.
  await run('contar_peso', { exercicios: names.slice(0, 2).map((nome) => ({ nome, peso: 'cada_lado' })), anteriores: true })
  assert.deepEqual(uids.slice(0, 2).map((uid) => dados.find(uid).counts), ['side', 'side'])
  assert.match(await run('registrar_serie', { exercicio: 'Rosca com halter', repeticoes: 6, carga: 13, reducoes: [{ carga: 9, repeticoes: 5 }] }), /13 kg cada lado × 6 \+ 9 kg × 5/)
  assert.match(await run('corrigir_serie', { exercicio: 'Rosca com halter', repeticoes: 7 }), /13 kg cada lado × 7 \+ 9 kg × 5/)
  assert.match(await run('corrigir_serie', { exercicio: 'Rosca com halter', reducoes: [] }), /13 kg cada lado × 7$/)
  await assert.rejects(run('registrar_serie', { exercicio: 'Rosca com halter', repeticoes: 6, carga: 13, reducoes: [{ carga: 15, repeticoes: 5 }] }), /mais leve/)
  await assert.rejects(run('contar_peso', { exercicios: [{ nome: 'Rosca com halter', peso: 'metade' }] }), /inválido em peso/)
  await run('editar_exercicio', { exercicio: 'Barra fixa', peso: 'corpo' })
  await run('montar_treino', { nome: 'Pesos', exercicios: [{ nome: 'Graviton', peso: 'ajuda' }] })
  await run('editar_exercicio', { exercicio: 'Remada articulada', peso: 'nao_informado' })
  const seen = await run('ver_academia', {})
  assert.match(seen, /Graviton .*peso contado como ajuda da máquina/)
  assert.match(seen, /Sem dizer como o peso é contado: .*Remada articulada/)
  await conexao.sync()
  assert.deepEqual(weights(), await pc.run('gym_weights'))
})

test('o fim do treino, o resumo e a reabertura são iguais nos dois lados', async () => {
  const { run } = await import('../src/agente/ferramentas.js')
  const day = (offset) => dayKey(new Date(Date.now() + offset * 86400000))
  const mine = (offset) => {
    const found = feito.training(day(offset))
    return found && [found.title, found.said, found.finished, found.sets, found.minutes, Math.round(found.volume * 1000) / 1000, feito.lines(found)]
  }
  const same = async () => {
    await conexao.sync()
    for (let offset = -14; offset <= 0; offset += 1) assert.deepEqual(mine(offset), await pc.run('gym_end', ['see', offset]), `dia ${offset}`)
  }
  await run('montar_treino', { nome: 'Fim', dias: [], exercicios: [{ nome: 'Puxador azul', musculo: 'Costas', series: 2, repeticoes: 9 }, { nome: 'Remo azul', musculo: 'Costas', series: 1, repeticoes: 9 }] })
  const [workout, exercise] = [academia.workouts().find((item) => item.name === 'Fim'), academia.exercises().find((item) => item.name === 'Puxador azul')]
  await academia.log(exercise.uid, 9, 33, workout.uid)
  await same()
  const said = await run('finalizar_treino', { treino: 'fim' })
  assert.match(said, /^Treino Fim finalizado[^]*Ficou faltando: Puxador azul \(1 de 2 séries\); Remo azul \(0 de 1 séries\)/)
  assert.match(await run('ver_academia', {}), /O treino de hoje está finalizado/)
  await same()
  assert.equal(mine(0)[1], true)
  await pc.run('gym_end', ['reopen', 0])
  await conexao.sync()
  assert.deepEqual([mine(0)[1], mine(0)[2]], [false, false])
  await pc.run('gym_end', ['finish', 0])
  await same()
  assert.match(await run('ver_academia', { dia: day(0) }), /finalizado/)
  assert.match(await run('finalizar_treino', { reabrir: true }), /aberto de novo/)
  await same()
})

test('as opções e o tempo do cardio chegam iguais ao computador, com o que falta contado do mesmo jeito', async () => {
  const { run } = await import('../src/agente/ferramentas.js')
  const mine = () => academia.workouts().map((workout) => [workout.name, [...academia.options(workout.uid)].map(([uid, list]) => [dados.find(uid).name, list.map((one) => one.name)]).sort()])
  const names = ['Lugar um', 'Lugar dois', 'Lugar três', 'Lugar quatro', 'Lugar cinco']
  await run('montar_treino', { nome: 'Opções', dias: [], cardio: 18, exercicios: names.slice(0, 2).map((nome) => ({ nome, musculo: 'Costas', series: 2, repeticoes: 9 })) })
  for (const name of names.slice(2)) await run('editar_exercicio', { exercicio: name, musculo: 'Costas' })
  await run('editar_exercicio', { exercicio: 'Pista azul', musculo: 'Cardio', tipo: 'tempo' })
  const workout = academia.workouts().find((item) => item.name === 'Opções')
  let seed = 7
  const pick = (most) => (seed = (seed * 48271) % 2147483647) % most
  for (let round = 0; round < 12; round += 1) {
    const [main, list] = [names[pick(2)], names.slice(2).sort(() => pick(3) - 1).slice(0, pick(4))]
    try {
      if (round % 2) await pc.run('gym_options', ['Opções', main, list])
      else await run('montar_treino', { nome: 'Opções', exercicios: [{ nome: main, opcoes: list }] })
    } catch (error) { assert.match(String(error), /já é opção/) }
    await conexao.sync()
    assert.deepEqual(mine(), await pc.run('gym_options'), `rodada ${round}`)
  }
  for (const name of names.slice(0, 2)) await run('montar_treino', { nome: 'Opções', exercicios: [{ nome: name, opcoes: [] }] })
  await run('montar_treino', { nome: 'Opções', exercicios: [{ nome: names[0], opcoes: names.slice(2, 4) }] })
  const uid = (name) => academia.exercises().find((item) => item.name === name).uid
  for (let count = 0; count < 9; count += 1) await academia.log(uid(names[2]), 9, 750, workout.uid)
  await academia.log(uid('Pista azul'), 610, 0, workout.uid)
  await conexao.sync()
  const found = feito.training()
  assert.match(feito.missingText(found), /^Lugar dois \(0 de 2 séries\); cardio \(10 de 18 min\)$/)
  assert.deepEqual([found.minutes, feito.lines(found)], (await pc.run('gym_end', ['see', 0])).slice(4).filter((_part, index) => index !== 1))
})
