import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { beforeEach, test } from 'node:test'
import * as dados from '../src/dados.js'
import * as regras from '../src/regras.js'
import JSZip from 'jszip'
import { blocks } from '../src/blocos.js'
import { unpack } from '../src/quadrinho.js'
import { nextOccurrence, localIso, parse } from '../src/tempo.js'

let number = 0
beforeEach(() => dados.open(`teste-${(number += 1)}`))

test('a repetição mensal conta a partir da data original', () => {
  const due = new Date(2026, 0, 31, 18)
  assert.deepEqual(nextOccurrence(due, 'mensal', new Date(2026, 1, 1)), new Date(2026, 1, 28, 18))
  assert.deepEqual(nextOccurrence(due, 'mensal', new Date(2026, 2, 1)), new Date(2026, 2, 31, 18))
  assert.deepEqual(nextOccurrence(new Date(2024, 1, 29), 'anual', new Date(2024, 2, 1)), new Date(2025, 1, 28))
  assert.deepEqual(nextOccurrence(new Date(2026, 11, 25), 'dias_uteis', new Date(2026, 11, 25, 9)), new Date(2026, 11, 28))
  assert.equal(nextOccurrence(due, 'nunca', due), null)
})

test('concluir uma tarefa repetida cria a próxima, e desfazer volta ao começo', async () => {
  const uid = await regras.newTask({
    title: 'Pagar luz', due_type: 'datetime', due_datetime: localIso(new Date(2026, 0, 31, 18)),
    recurrence_rule: 'mensal', subtasks: [['Abrir o app', 1]],
  })
  const undo = await regras.complete(uid, new Date(2026, 0, 31, 20))
  assert.equal(dados.find(uid).recurrence_rule, null)
  const [next, ...others] = regras.tasks()
  assert.equal(others.length, 0)
  assert.deepEqual(parse(next.due_datetime), new Date(2026, 1, 28, 18))
  assert.deepEqual([next.recurrence_rule, next.subtasks], ['mensal', [['Abrir o app', 0]]])
  await undo()
  assert.deepEqual(regras.tasks().map((task) => [task.uid, task.recurrence_rule]), [[uid, 'mensal']])
})

test('os intervalos de revisão são os do PC', async () => {
  const intervals = (rating) => [0, 1, 4, 300].map((days) => regras.nextInterval(days, rating))
  assert.deepEqual(intervals('again'), [0, 0, 0, 0])
  assert.deepEqual(intervals('hard'), [1, 1, 4, 300])
  assert.deepEqual(intervals('good'), [1, 2, 8, 365])
  assert.deepEqual(intervals('easy'), [3, 3, 12, 365])
  const deck_id = await dados.save(null, 'deck', { name: 'Inglês' })
  const uid = await dados.save(null, 'card', { deck_id, front: 'a', back: 'b', interval_days: 0, due_at: null })
  assert.equal(regras.dueCards().length, 1)
  await regras.review(dados.find(uid), 'good')
  assert.equal(regras.dueCards().length, 0)
  assert.equal(regras.reviewsToday(), 1)
})

test('o que for errado volta no fim da rodada', () => {
  const round = new regras.Round([{ uid: 'a' }, { uid: 'b' }])
  const first = round.card
  round.answer(false)
  round.answer(true)
  assert.equal(round.card, first)
  round.answer(true)
  assert.deepEqual([round.card, round.done, round.missed.size], [null, 2, 1])
})

test('a resposta digitada ignora acentos e pontuação', () => {
  assert.ok(regras.sameAnswer(' Porem! ', 'porém'))
  assert.ok(!regras.sameAnswer('', ''))
  assert.ok(!regras.sameAnswer('x+1', 'x-1'))
})

test('entre duas versões vale a mais recente', async () => {
  const uid = await regras.newTask({ title: 'Minha' })
  const mine = (await dados.changesSince(0)).records[0]
  const other = { ...mine, data: { ...mine.data, title: 'Outra' } }
  await dados.apply([{ ...other, version: `0000000000001-0000-${'a'.repeat(32)}` }])
  assert.equal(dados.find(uid).title, 'Minha')
  const soon = `${Date.now() + 60_000}-0000-${'a'.repeat(32)}`
  await dados.apply([{ ...other, version: soon }])
  assert.equal(dados.find(uid).title, 'Outra')
  await dados.save(uid, 'task', { title: 'De novo' })
  assert.ok((await dados.changesSince(0)).records[0].version > soon)
  // Um relógio errado não pode vencer tudo o que a pessoa escrever depois.
  await dados.apply([{ ...other, version: `9999999999999-0000-${'a'.repeat(32)}` }])
  assert.equal(dados.find(uid).title, 'De novo')
  await dados.apply([{ ...other, kind: 'deck', version: `${Date.now() + 120_000}-0000-${'a'.repeat(32)}` }])
  assert.equal(dados.find(uid).title, 'De novo')
  await dados.erase(uid)
  assert.deepEqual((await dados.changesSince(0)).records.find((item) => item.uid === uid).data, {})
  await assert.rejects(dados.apply([{ ...other, uid: 'x' }]))
})

test('o que vem de fora não prende nem enche o celular', async () => {
  assert.equal(nextOccurrence(new Date(2026, 0, 1), 'constructor', new Date()), null)
  assert.equal(nextOccurrence(new Date(8.64e15), 'anual', new Date()), null)
  assert.deepEqual(blocks('    # comentário\n    # outro').map((block) => block.kind), ['text', 'text'])
  const zip = new JSZip()
  zip.file('grande.xml', 'a'.repeat(3_000_000))
  const opened = await JSZip.loadAsync(await zip.generateAsync({ type: 'uint8array', compression: 'DEFLATE' }))
  assert.equal((await unpack(opened.file('grande.xml'), 3_000_000)).size, 3_000_000)
  await assert.rejects(unpack(opened.file('grande.xml'), 1_000_000), /Grande demais/)
})
