// O relatório da academia e a avaliação do corpo: o celular e o PC têm de dizer o mesmo. Os números são inventados.
import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as academia from '../src/academia.js'
import { run } from '../src/agente/ferramentas.js'
import * as conexao from '../src/conexao.js'
import * as corpo from '../src/corpo.js'
import * as dados from '../src/dados.js'
import * as relatorio from '../src/relatorio_academia.js'
import { addDays, dayKey, localIso } from '../src/tempo.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc(), startBridge(), dados.open('relatorio-academia')])
  await dados.set('name', 'Celular de teste')
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  await conexao.join({ addresses, port, code })
})
after(async () => { await pc.stop(); bridge.stop() })

let state = 11
const random = () => { state = (state * 1103515245 + 12345) % 2147483648; return state / 2147483648 }
const between = (least, most) => least + Math.floor(random() * (most - least + 1))
const day = (offset) => dayKey(addDays(new Date(), offset))

function mine(days) {
  const all = days.map((one) => relatorio.KINDS.map(([kind]) => relatorio.report(kind, one)))
  return {
    parts: corpo.PARTS.map(([title, sizes]) => [title, sizes.map((item) => [item.key, item.title, item.unit, item.least, item.most])]),
    reports: all.map((reports) => reports.map(relatorio.lines)), bars: all.map((reports) => reports.map((one) => one.bars)),
    sheets: days.map(corpo.dayLines), latest: corpo.latestLines(), days: corpo.days(),
  }
}
async function same(days) {
  await conexao.sync()
  const [here, there] = [mine(days), await pc.run('body_report', days)]
  for (const key of Object.keys(here)) assert.deepEqual(here[key], there[key], key)
}

test('os mesmos dados dão o mesmo relatório e a mesma avaliação', async () => {
  const kinds = [['Barra azul', 'Peito', 'weight', 'total'], ['Halter azul', 'Bíceps', 'weight', 'side'], ['Apoio azul', 'Peito', 'reps', ''], ['Ponte azul', 'Abdômen', 'time', ''], ['Ajuda azul', 'Costas', 'weight', 'assist']]
  const uids = []
  for (const [name, muscle, kind, counts] of kinds) {
    const uid = await academia.saveExercise({ name, muscle, kind })
    if (counts) await academia.setCounts(uid, counts)
    uids.push([uid, kind])
  }
  const offsets = [0, -1, -2, -6, -7, ...Array.from({ length: 40 }, () => -between(3, 760))]
  for (const offset of offsets) {
    for (let count = between(1, 4); count > 0; count -= 1) {
      const [exercise_id, kind] = uids[between(0, uids.length - 1)]
      const done_at = localIso(new Date(`${day(offset)}T${String(between(6, 21)).padStart(2, '0')}:${between(10, 59)}:${between(10, 59)}`))
      await dados.save(null, 'gym_set', { exercise_id, workout_id: null, reps: between(1, 14), weight: kind === 'weight' ? between(1, 60) / 2 : 0, done_at })
    }
  }
  for (const offset of [0, ...offsets.slice(20)]) {
    const values = Object.fromEntries(corpo.SIZES.filter(() => random() < 0.3).map(({ key, least, most }) => [key, Math.round((least + random() * (most - least)) * 100) / 100]))
    await corpo.save(values, day(offset), random() < 0.4 ? `Nota de teste ${offset}` : null)
  }
  await same([...offsets, 1, -800].map(day))
  // Os limites de semana, mês e ano, mesmo no ano bissexto.
  await same(['2024-02-29', '2024-03-01', '2025-01-01', '2025-12-29', '2025-12-31'])
})

test('uma avaliação é tudo ou nada, e um campo apagado sai do dia', async () => {
  const when = day(-900)
  await corpo.save({ height: 170, weight: 80, fat: 20, waist: 85, hips: 100, fold_belly: 20, fold_thigh: 15.5 }, when, ' Aparelho de teste ')
  assert.deepEqual(corpo.calculated(when), [['IMC', '27,7'], ['Massa de gordura', '16 kg'], ['Massa magra', '64 kg'], ['Cintura dividida pelo quadril', '0,85'], ['Cintura dividida pela altura', '0,5'], ['Soma de 2 dobras', '35,5 mm']])
  assert.equal(corpo.notes()[when], 'Aparelho de teste')
  await assert.rejects(corpo.save({ weight: 70, height: 1.7 }, when), /Altura/)
  await assert.rejects(corpo.save({ weight: 70 }, day(1)), /já passou/)
  await assert.rejects(corpo.save({}, when), /pelo menos um campo/)
  assert.equal(corpo.sheetOf(when).weight, 80)
  await corpo.save({ fat: null }, when, '')
  assert.deepEqual([corpo.sheetOf(when).fat, corpo.notes()[when]], [undefined, undefined])
  await pc.run('body_save', [day(-901), { weight: 81 }, 'Do computador'])
  await same([when, day(-901)])
  assert.match(corpo.dayLines(when).join(), /−1 kg desde/)
  await corpo.removeDay(day(-901))
  await same([when, day(-901)])
  assert.deepEqual(corpo.dayLines(day(-901)), [`Nenhuma avaliação em ${corpo.dayText(day(-901))}.`])
})

test('o agente lê e anota o corpo', async () => {
  const when = day(-1000)
  assert.match(await run('anotar_corpo', { dia: when, medidas: [{ medida: 'peso', valor: 71.5 }, { medida: 'dobra do triceps', valor: 11 }], observacoes: 'Laudo inventado' }), /Peso: 71,5 kg[^]*Dobra do tríceps: 11 mm[^]*Observações: Laudo inventado/)
  await assert.rejects(run('anotar_corpo', { medidas: [{ medida: 'Aura', valor: 1 }] }), /Geral: Altura, Peso\. Composição/)
  assert.match(await run('ver_relatorio', { area: 'corpo', dia: when }), /71,5 kg/)
  assert.match(await run('ver_relatorio', { area: 'corpo', medida: 'Peso' }), new RegExp(`${corpo.dayText(when)}: 71,5 kg`))
  assert.match(await run('ver_relatorio', { area: 'corpo' }), /Dias com avaliação/)
  assert.match(await run('ver_relatorio', { area: 'academia', periodo: 'ano' }), /^Academia e corpo, \d{4}\n/)
  await run('anotar_corpo', { dia: when, medidas: [{ medida: 'Peso' }] })
  assert.equal(corpo.sheetOf(when).weight, undefined)
})
