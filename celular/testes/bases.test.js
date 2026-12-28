import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as bases from '../src/bases.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { Problem, Scope, cached, shown, simple } from '../src/expressoes.js'
import * as notas from '../src/notas.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc(), startBridge(), dados.open('bases')])
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

const NOW = '2026-12-28T10:30:00'
const NOTES = {
  'Livros/Alfa.md': '---\nstatus: lido\nnota: 9\ndata: 2026-12-01\ntags: [livro/bom]\nautores:\n  - Bia\n  - Caio\n# um comentário\nfeito: yes\nzero: 010\n---\nVer [[Beta]] e ![[capa.png]]',
  'Livros/Beta.md': '---\nstatus: lendo\nnota: 10.5\ntags: livro\ndono: "[[Pessoas/Ana|Aninha]]"\nfeito: true\n---\n# Título',
  'Gama.md': 'sem propriedades #livro [[Livros/Alfa]]',
  'Vazia.md': '---\nstatus:\nnota: 1e3\n---\n',
  'Quebrada.md': '---\nstatus: "lido\nnota: [1, 2\n---\noi',
}
const asked = (text, now = NOW) => {
  const [note, moment] = [{ path: 'Projetos/App.md', text, uid: 'teste' }, new Date(now)]
  return [new bases.Shelf([note]).entries.get(note.path), moment]
}
const told = (work) => { try { return work() } catch (error) { if (!(error instanceof Problem)) throw error; return `! ${error.message}` } }

test('as expressões dizem o mesmo no celular e no computador', async () => {
  const note = '---\nstatus: feito\nprazo: 2027-01-31\nhora: 2026-12-28T08:15\nnota: 4.5\nlista: [a, b, 3, 1.5]\ndono: "[[Pessoas/Ana|Aninha]]"\nmeu campo: 7\nvazio:\nobj:\n  dentro: 2\n---\n#casa/sala [[Xis]] ![[f.png]]'
  const texts = ['1+2*3', '(1+2)*3 - -2', '0.1+0.2', '2/3', '1/0', '7 % 4', '-7 % 4', 'status == "feito" && nota > 4', 'status || nota', '!vazio',
    'if(prazo, (date(prazo) - today()).days, "")', 'prazo + "1M"', 'prazo - "2 weeks"', 'prazo + "1 year 2 days"', 'hora + "3h"', 'prazo < "2027-02-01"', 'prazo == "2027-01-31"',
    'now() - hora', '(now() - hora).hours', 'duration("1d 2h") * 2', 'duration("x")', 'lista.map(value + "x").join("|")', 'lista.filter(value != "a").length', 'lista.sort()', 'lista[1]', 'lista[9]', 'lista.sum()', 'lista.contains("A")', 'lista.reverse().slice(1, 3)',
    'note["meu campo"] * 2', 'nota.round()', '(2.5).toFixed(0)', '(1.005).toFixed(2)', '(-2.5).round()', '(10/3).round(2)', 'max(1, nota, 3)', 'file.hasTag("casa")', 'file.hasTag("cas")', 'file.hasLink("xis")', 'file.inFolder("projetos")', '!file.inFolder("Outra")',
    'file.name', 'file.folder', 'file.tags', 'file.embeds', 'file.hasProperty("Nota")', 'file.nada', 'prazo.format("dddd, D [de] MMMM [de] YYYY HH:mm")', 'prazo.relative()', 'hora.relative()', 'prazo.year + prazo.month', 'dono == "ana"', 'dono', 'dono == link("Ana")',
    'formula.f', 'formula.g', 'formula.nada', 'obj.dentro', 'obj', 'x.contains("a")', 'nada + 1', '"a\\"b\\n" + 1', "'é'.upper()", '"ab cd".title()', '"a,b,c".split(",", 2)', '"ab".repeat(3)', '"ab".repeat(1000000)', 'status.replace("f", "$&")',
    'a b', 'foo(1)', '/a/.matches("x")', '1 +', '3 + prazo', '((1)', 'nota.nada()', 'if(1)', '""', '"é".length', 'list(nota)', 'number("12.50")', 'nota.isType("number")', 'vazio.isEmpty()', 'status.isEmpty()', 'date("2026-02-30")', '9999999999999999',
    `${'('.repeat(200)}1${')'.repeat(200)}`, 'note["nota"] >= -4', '!file.name.contains("y")', 'file.hasTag("a", "b")', 'status != null', 'date("9999-12-31") + "1d"']
  const formulas = { f: 'nota * 2', g: 'formula.g + 1' }
  const [entry, now] = asked(note)
  const mine = texts.map((text) => [told(() => shown(new Scope(entry, formulas, now).calculate(cached(text)))), simple(text)])
  const theirs = await pc.run('notes', ['expressions', texts, note, formulas, NOW])
  texts.forEach((text, index) => assert.deepEqual(mine[index], theirs[index], text))
})

const BASE = `filters:
  or:
    - file.hasTag("livro")
    - not:
        - 'file.inFolder("Livros")'
formulas:
  dobro: 'nota * 2'
  ruim: 'foo(1)'
properties:
  note.nota:
    displayName: "Avaliação"
extra: {guardado: 1.5}
views:
  - type: table
    name: Todos
    order: [file.name, note.nota, formula.dobro, data, autores, file.backlinks, feito, zero, dono]
    sort:
      - property: nota
        direction: DESC
  - type: cards
    name: "Por estado"
    groupBy: {property: status, direction: DESC}
    filters: 'nota > 9.5 || !status'
    order: [file.name, formula.ruim]
  - type: list
    groupBy: {property: note.status, direction: ASC}
    groupOrder: [lido, null]
    limit: 3
    filters:
      and:
        - status != "lendo"
        - file.name.contains("a")
  - type: kanban
    name: Mapa
    filters:
      or: ['file.hasTag("livro")', 'nota >= 10', '!note["meu campo"].isEmpty()']
`

test('uma base mostra a mesma tabela, muda igual e é lida de volta', async () => {
  const changes = [['Livros/Alfa.md', 'autores', 'Ana, Z: x'], ['Livros/Alfa.md', 'status', 'não: sei'], ['Livros/Alfa.md', 'novo campo', '3'], ['Livros/Alfa.md', 'nota', ''], ['Livros/Alfa.md', 'data', '2027-02-30'],
    ['Gama.md', 'status', 'Bom dia'], ['Vazia.md', 'STATUS', 'yes'], ['Vazia.md', 'nota', '007'], ['Livros/Beta.md', 'tags', 'a, b'], ['Quebrada.md', 'status', 'x'], ['Gama.md', 'a: b', '1']]
  const list = Object.entries(NOTES).map(([path, text]) => ({ path, text, uid: path }))
  const [shelf, base] = [new bases.Shelf(list), new bases.Base(BASE)]
  const tables = base.views.map((_, index) => bases.asText(base.table(index, shelf, new Date(NOW)), 50))
  const forms = base.views.map((_, index) => base.filterForm(index))
  const changed = changes.map(([path, name, value]) => told(() => bases.setProperty(NOTES[path], name, value)))
  const theirs = await pc.run('notes', ['base', BASE, NOTES, NOW, changes])
  assert.deepEqual([tables, forms, shelf.names(), changed], theirs.slice(0, 4))
  assert.match(tables[0], /Avaliação/)
  assert.match(tables[1], /Aviso: ruim/)
  // O que um escreve, o outro lê igual, com o que não conhece.
  assert.deepEqual(bases.readYaml(theirs[4]), base.data)
  assert.deepEqual((await pc.run('notes', ['base', base.text(), NOTES, NOW, []]))[0], tables)
})

test('o texto escrito guarda o que parece outra coisa', async () => {
  const base = new bases.Base('')
  base.addView('yes', 'list', 0)
  base.data.formulas = { a: '2027-01-03', b: 'no', c: '010', d: '"x: y"', e: '1_000', f: '12:30' }
  base.setFilters(1, 'or', [['meu campo', '==', '2027-01-03'], ['', 'tag', 'a/b'], ['formula.a', 'filled', '']])
  base.sortBy(1, 'nota')
  base.sortBy(1, 'nota')
  base.groupBy(1, 'status')
  assert.deepEqual(new bases.Base(base.text()).data, base.data)
  assert.deepEqual(bases.readYaml((await pc.run('notes', ['base', base.text(), {}, NOW, []]))[4]), base.data)
  assert.deepEqual(base.sorting(1), [['nota', 'DESC']])
  for (const [text, message] of [['views: 3', /lista/], ['a: [', /erro/], ['x: &a [1]\ny: *a', /erro/], ['- 1', /não é uma base/]]) assert.throws(() => new bases.Base(text), message)
})

test('as bases passam de um aparelho para o outro e não viram notas', async () => {
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  await conexao.join({ addresses, port, code })
  const uid = await bases.add('Leituras/Livros')
  await notas.create('Livros.md', 'uma nota')
  await conexao.sync()
  await conexao.sync()
  assert.deepEqual(await pc.run('notes', ['all']), { 'Livros.md': 'uma nota' })
  assert.equal(await pc.run('notes', ['read', 'Leituras/Livros.base']), bases.one(uid).text)
  const text = BASE.replace('Todos', 'Lidos')
  await pc.run('notes', ['write', 'Leituras/Livros.base', text])
  await conexao.sync()
  await conexao.sync()
  assert.equal(bases.one(uid).text, text)
  assert.equal(notas.one(uid), null)
  assert.deepEqual(notas.all().map((note) => note.path), ['Livros.md'])
  assert.equal(bases.find('livros').uid, uid)
})

test('uma base é criada, mudada e apagada no celular', async () => {
  await notas.create('Contos/Um.md', '---\nnota: 7\nautor: "[[Ana|Aninha]]"\n---\n')
  const uid = await bases.add('Contos.base', bases.starting('folder', 'Contos'))
  const base = new bases.Base(bases.one(uid).text)
  assert.deepEqual(base.columns(0).sort(), ['autor', 'file.name', 'nota'])
  const [row] = base.table(0).groups[0][1]
  const author = base.columns(0).indexOf('autor')
  assert.deepEqual([row.texts[author], bases.editable(row.values[author])], ['Aninha', '[[Ana|Aninha]]'])
  await bases.change(row.note, 'nota', '8')
  assert.match(notas.byPath('Contos/Um.md').text, /nota: 8/)
  await assert.rejects(bases.store(bases.one(uid), 'views: 3'), /lista/)
  await assert.rejects(bases.write('Contos.base', 'views: []', 'criar'), /já existe/)
  const fresh = await bases.rename(bases.one(uid), 'Listas/Contos')
  assert.equal(bases.one(uid), null)
  await bases.discard(bases.one(fresh))
  assert.equal(bases.find('Contos'), null)
})
