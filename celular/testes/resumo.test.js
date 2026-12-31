import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as academia from '../src/academia.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import * as financas from '../src/financas.js'
import * as regras from '../src/regras.js'
import * as reposicao from '../src/reposicao.js'
import * as resumo from '../src/resumo.js'
import { addDays, dayKey, localIso } from '../src/tempo.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc('--com-dados'), startBridge(), dados.open('resumo')])
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

const answer = (values = {}) => ({
  current: { temperature_2m: values.now ?? 24.4 },
  daily: {
    time: [values.day ?? dayKey(new Date())], weather_code: [values.code ?? 2], temperature_2m_max: [values.high ?? 30.5],
    temperature_2m_min: [values.low ?? -0.5], precipitation_probability_max: [values.rain ?? null],
  },
})
const same = async (now) => {
  const mine = (await resumo.lines({ now })).map(({ key, text }) => [key, text])
  assert.deepEqual(mine, await pc.run('briefing', localIso(now)))
  return Object.fromEntries(mine)
}

test('o celular diz as mesmas frases do computador', async () => {
  await conexao.join(conexao.readInvitation((await pc.run('code')).text))
  await conexao.sync()
  const now = new Date()
  const noon = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12)
  const first = await same(noon)
  assert.match(first.tasks, /^Você tem 1 tarefa para hoje e 1 atrasada\. A primeira de hoje é “Estudar cálculo.*às 23:00\.$/)
  assert.equal(first.study, 'Para estudar, 7 cartões esperam revisão. Comece por “Inglês”, que tem 5.')
  assert.equal(first.gym, undefined)

  // As contas, vistas de cada dia até vencer e depois.
  const day = (days) => dayKey(addDays(noon, days))
  for (const [title, days] of [['Luz  de casa', 0], ['Água', 0], ['Internet', 4]]) await financas.saveBill({ title, cents: 100, due: day(days) })
  await conexao.sync()
  const bills = []
  for (const days of [-4, -3, -1, 0, 1]) bills.push((await same(addDays(noon, days))).bills)
  assert.deepEqual(bills, [undefined, 'A próxima conta é “Luz de casa”, em 3 dias.', 'A próxima conta é “Luz de casa”, amanhã.',
    '2 contas vencem hoje. A primeira é “Luz de casa”.', 'Você tem 2 contas atrasadas. Comece por “Luz de casa”.'])
  for (const bill of financas.bills().slice(0, 2)) await financas.removeBill(bill.uid)
  await conexao.sync()

  // Um treino em cada dia da semana, visto de todos os dias.
  await pc.run('gym_fill')
  await conexao.sync()
  const seen = new Set()
  for (let day = 0; day < 7; day += 1) seen.add((await same(new Date(addDays(noon, day).setHours(9)))).gym)
  assert.ok(seen.size >= 4, [...seen].join('\n'))
  const [workout] = academia.workouts()
  const free = [1, 2, 3].map(day).find((date) => academia.workoutOn(date)?.uid !== workout.uid)
  await reposicao.swap(free, workout.uid, day(-1))
  await conexao.sync()
  assert.match((await same(new Date(`${free}T09:00`))).gym, /“Treino A”.*, para repor o de /)
  await reposicao.undo(free)
  await academia.saveWorkout('Treino A', [], academia.workouts()[0].uid)

  for (const task of regras.tasks()) await regras.complete(task.uid)
  await regras.newTask({ title: `Um  título ${'muito '.repeat(20)}`, due_type: 'datetime', due_datetime: localIso(addDays(noon, -3)) })
  for (const card of regras.dueCards()) await regras.review(card, 'easy')
  await conexao.sync()
  const later = await same(noon)
  assert.match(later.tasks, /^Nada vence hoje, mas você tem 1 tarefa atrasada\. Comece por “Um título muito .*…”\.$/)
  assert.equal(later.study, 'Nenhum cartão para revisar hoje.')

  await pc.run('steps', ['network', true])
  await conexao.sync()
  assert.match((await same(noon)).study, /a próxima etapa de Segurança é “/)
})

test('o tempo é contado do mesmo jeito', async () => {
  const cases = [0, 1, 2, 3, 45, 48, 51, 57, 61, 67, 71, 77, 80, 82, 85, 86, 95, 99].map((code, index) => answer({ code, rain: index * 6, now: index - 2.5 }))
  assert.deepEqual(cases.map((item) => resumo.weatherText('Recife, Pernambuco', resumo.readForecast(item))), await pc.run('weather_text', cases))
  assert.throws(() => resumo.readForecast({ daily: {} }), /não entende/)
})

test('a previsão de hoje fica guardada para quando não há internet', async (t) => {
  assert.match((await resumo.lines()).find((line) => line.key === 'weather').text, /Escolha a sua cidade/)
  await resumo.setHome({ name: 'Recife', lon: -34.88, lat: -8.05 })
  const real = globalThis.fetch
  t.after(() => { globalThis.fetch = real })
  let asked = 0
  globalThis.fetch = async () => { asked += 1; return Response.json(answer()) }
  await resumo.lookWeather()
  await resumo.lookWeather()
  assert.equal(asked, 1)
  globalThis.fetch = async () => { throw new TypeError('offline') }
  await dados.set('forecast', { ...dados.get('forecast'), at: 0 })
  await assert.rejects(resumo.lookWeather(), /Sem internet/)
  assert.match(resumo.speech(await resumo.lines()), /^(Bom dia|Boa tarde|Boa noite)\. Aqui é a Irmã Olho\./)
  assert.match(resumo.speech(await resumo.lines()), /Em Recife faz 24 graus, com máxima de 31 e mínima de 0\./)
  // A de ontem, ou a de outra cidade, não vale.
  assert.equal(resumo.weather(addDays(new Date(), 1)), null)
  await resumo.setHome({ name: 'Natal', lon: -35.2, lat: -5.8 })
  const [line] = (await resumo.lines({ problem: 'Sem internet para ver a previsão.' })).filter((item) => item.key === 'weather')
  assert.deepEqual([line.text, line.spoken], ['Sem internet para ver a previsão.', false])
})
