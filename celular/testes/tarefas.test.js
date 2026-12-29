import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { beforeEach, test } from 'node:test'
import { parseTask } from '../src/adicionar.js'
import * as dados from '../src/dados.js'
import * as regras from '../src/regras.js'
import { formatDue, localIso } from '../src/tempo.js'

const read = (path) => fs.readFileSync(new URL(path, import.meta.url), 'utf8')
let number = 0
beforeEach(() => dados.open(`tarefas-${(number += 1)}`))

const at = (day, hour, minute = 0) => localIso(new Date(2026, 5, day, hour, minute))
const study = (title, day, hour) => ({ title, due_type: 'datetime', start_datetime: at(day, hour), end_datetime: at(day, hour + 1), due_datetime: at(day, 23, 59) })
const due = (title, day, hour, minute = 0, more = {}) => ({ title, due_type: 'datetime', due_datetime: at(day, hour, minute), ...more })

test('as tarefas ficam na ordem da hora que mostram, como em test_task_service.py', async () => {
  const heavy = await dados.save(null, 'priority', { name: 'Alta', weight: 9 })
  for (const one of [study('Estudo da noite', 10, 20), due('Entregar', 10, 15), study('Estudo da manhã', 10, 8), due('Dia inteiro', 10, 23, 59, { priority_id: heavy }),
    { title: 'Sem prazo' }, due('Amanhã', 11, 7), due('Almoço', 10, 12, 0, { priority_id: heavy })]) await regras.newTask(one)
  const order = ['Estudo da manhã', 'Almoço', 'Entregar', 'Estudo da noite', 'Dia inteiro', 'Amanhã', 'Sem prazo']
  assert.deepEqual(regras.tasks().map((task) => task.title), order)
  const now = new Date(2026, 5, 10, 13)
  assert.deepEqual(regras.tasks().slice(0, 2).map((task) => formatDue(task, now)), ['hoje, 08:00', 'hoje, 12:00'])
  // O estudo que passou da hora ainda vale hoje. Só o que tinha hora marcada atrasou.
  assert.deepEqual(regras.byDay(regras.tasks(), now).map(([name, items]) => [name, items.length]), [['Atrasadas', 1], ['Hoje', 4], ['Amanhã', 1], ['Sem prazo', 1]])
})

test('os filtros e as ordens das tarefas são os do PC', async () => {
  const house = await dados.save(null, 'category', { name: 'Casa' })
  const [low, high] = [await dados.save(null, 'priority', { name: 'Baixa', weight: 1 }), await dados.save(null, 'priority', { name: 'Alta', weight: 9 })]
  await regras.newTask({ title: 'Banana', category_id: house, priority_id: low, created_at: '2026-01-01T00:00:00+00:00' })
  await regras.newTask({ title: 'abacaxi', notes: 'com açúcar', priority_id: high, created_at: '2026-01-02T00:00:00+00:00' })
  await regras.newTask({ title: 'Caju', status: 'paused', created_at: '2026-01-03T00:00:00+00:00' })
  const old = await regras.newTask({ title: 'Damasco', status: 'archived', archived_at: '2026-01-04T00:00:00+00:00' })
  const titles = (options) => regras.tasks(options).map((task) => task.title)
  assert.deepEqual(titles({ sort: 'title' }), ['abacaxi', 'Banana', 'Caju'])
  assert.deepEqual(titles({ sort: 'priority' }), ['abacaxi', 'Banana', 'Caju'])
  assert.deepEqual(titles({ sort: 'priority_smart' }), ['abacaxi', 'Banana', 'Caju'])
  assert.deepEqual(titles({ sort: 'created_oldest' }), ['Banana', 'abacaxi', 'Caju'])
  assert.deepEqual(titles({ category: house }), ['Banana'])
  assert.deepEqual(titles({ priority: high }), ['abacaxi'])
  assert.deepEqual(titles({ search: 'acucar' }), ['abacaxi'])
  assert.deepEqual(titles({ status: 'paused' }), ['Caju'])
  assert.deepEqual(titles({ status: 'archived' }), ['Damasco'])
  assert.equal(titles({ status: 'all' }).length, 4)
  // Concluir uma arquivada a tira do arquivo, e desfazer devolve.
  const undo = await regras.complete(old)
  assert.equal(dados.find(old).archived_at, null)
  await undo()
  assert.deepEqual([dados.find(old).status, dados.find(old).archived_at], ['archived', '2026-01-04T00:00:00+00:00'])
  const [pc] = [read('../../taskfy/ui/pages/task_workspace_page.py').match(/SORTS = \[([^\]]+)\]/)[1]]
  assert.deepEqual([...pc.matchAll(/\("(\w+)", "([^"]+)"\)/g)].map(([, key, name]) => [key, name]), Object.entries(regras.SORTS))
})

test('no Calendário, a tarefa nova fica no dia escolhido', () => {
  const [now, usual] = [new Date(2026, 5, 10, 18), new Date(2026, 5, 20)]
  const when = (text) => parseTask(text, { now, usual }).due
  assert.deepEqual(when('Dentista 15h'), new Date(2026, 5, 20, 15))
  assert.deepEqual(when('Dentista'), new Date(2026, 5, 20, 23, 59))
  assert.deepEqual(when('Dentista amanhã 15h'), new Date(2026, 5, 11, 15))
  assert.equal(parseTask('Dentista', { now }).due, null)
})
