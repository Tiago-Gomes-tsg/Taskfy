import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as cadernos from '../src/cadernos.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { arrange, placeNames, prepare, turned } from '../src/mapa.js'
import * as notas from '../src/notas.js'
import { goodPath } from '../src/versoes.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc(), startBridge(), dados.open('notas')])
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

const here = () => Object.fromEntries(notas.all().map((note) => [note.path, note.text]))
const there = () => pc.run('notes', ['all'])
async function same() {
  await conexao.sync()
  await conexao.sync()
  const found = here()
  assert.deepEqual(found, await there())
  return found
}

test('funciona sem o computador', async () => {
  const uid = await notas.create(notas.pathFrom('Ideias/Aplicativo'), 'Ver [[Plano]] e [o plano](../Plano.md) #projeto')
  await notas.create('Plano.md', '# Plano\n- [ ] começar')
  await assert.rejects(notas.create('plano.md'), /Já existe/)
  assert.deepEqual(notas.backlinks(notas.byPath('Plano.md')).map((hit) => hit.note.uid), [uid])
  await notas.rename(notas.byPath('Plano.md'), 'Projetos/Roteiro.md')
  assert.equal(notas.one(uid).text, 'Ver [[Roteiro]] e [o plano](../Projetos/Roteiro.md) #projeto')
  assert.deepEqual(notas.search('#projeto').map((hit) => hit.note.uid), [uid])
  assert.throws(() => notas.pathFrom('../...'), /nome/)
  for (const bad of ['../a.md', 'C:/a.md', '.obsidian/a.md', 'nul.md', 'a.txt', 'a./b.md']) assert.equal(goodPath(bad), false, bad)
})

test('as notas do celular viram arquivos no PC, e as do PC chegam aqui', async () => {
  await pc.run('notes', ['write', 'Do PC', 'ação'])
  const { addresses, port, code } = conexao.readInvitation((await pc.run('code')).text)
  await conexao.join({ addresses, port, code })
  assert.deepEqual(Object.keys(await same()).sort(), ['Do PC.md', 'Ideias/Aplicativo.md', 'Projetos/Roteiro.md'])
  await pc.run('notes', ['rename', 'Do PC', 'Pasta/Do computador'])
  await notas.remove(notas.byPath('Projetos/Roteiro.md'))
  assert.deepEqual(Object.keys(await same()).sort(), ['Ideias/Aplicativo.md', 'Pasta/Do computador.md'])
})

for (const last of ['aqui', 'no PC']) {
  test(`a mesma nota mudada nos dois lados fica com as duas versões, com a última escrita ${last}`, async () => {
    const path = `Dupla ${last}.md`
    const uid = await notas.create(path, 'base')
    await same()
    const steps = [() => notas.save(uid, 'do celular'), () => pc.run('notes', ['write', path, 'do pc'])]
    for (const step of last === 'aqui' ? steps.reverse() : steps) {
      await step()
      await new Promise((resolve) => setTimeout(resolve, 1100))
    }
    const found = Object.entries(await same()).filter(([name]) => name.startsWith('Dupla ' + last))
    assert.deepEqual(found.map(([, text]) => text).sort(), ['do celular', 'do pc'])
    assert.ok(found.some(([name]) => name.includes('outra versão')))
  })
}

test('escrever vale mais que apagar, e muitas edições seguidas não viram cópias', async () => {
  const uid = await notas.create('Longa.md', '0')
  await same()
  for (let number = 1; number < 30; number += 1) await notas.save(uid, String(number))
  await pc.run('notes', ['remove', 'Longa'])
  const found = await same()
  assert.deepEqual(Object.entries(found).filter(([name]) => name.startsWith('Longa')).map(([, text]) => text), ['29'])
})

test('o que chega enquanto a pessoa escreve não some', async () => {
  const uid = await notas.create('Aberta.md', 'base')
  await same()
  await pc.run('notes', ['write', 'Aberta', 'do pc'])
  await same()
  assert.equal(await notas.save(uid, 'digitado', 'base'), true)
  const found = Object.entries(await same()).filter(([name]) => name.startsWith('Aberta')).map(([, text]) => text)
  assert.deepEqual(found.sort(), ['digitado', 'do pc'])
})

const SAMPLES = [
  '---\ntags: [um, "dois três"]\nresumo: "Diz \\"oi\\""\nver: "[[Outra|x]]"\nlista:\n  - a\n  - b\n---\n# Título #\ntexto #ação/2026 e #123 e a#b\n\n```js\n#nao [[Nada]]\n```\n> - [ ] citada\n- [x] feita\n1. [ ] três',
  'Sem nada',
  '---\n---\n## Só isso\n`#codigo [[x]]` e [[Pasta/Nota#Parte|nome]] ![[foto.png|200]] [a](b%20c.md#d) [site](https://exemplo.com) [k](<com espaço.md>)',
  '~~~~\n~~~\n- [ ] dentro\n~~~~\n- [ ] fora\n* [ ] outra #Tag #tag',
]
test('lê uma nota como o PC', async () => {
  for (const text of SAMPLES) {
    const found = notas.parse(text)
    assert.deepEqual([found.properties, found.headings.map((item) => [item.level, item.text, item.line]), found.links, found.tags], await pc.run('notes', ['parse', text]))
    for (const index of [0, 1, 2]) assert.equal(notas.toggleTask(text, index), await pc.run('notes', ['toggle', text, index]))
  }
})

test('busca, citações e mudança de nome dão o mesmo que no PC', async () => {
  for (const [index, text] of SAMPLES.entries()) await notas.create(`Exemplos/Nota ${index}.md`, text)
  await notas.create('Exemplos/Outra.md', `${'palavra '.repeat(60)}agulha ${'palavra '.repeat(60)}\n[[Nota 1]] e [[exemplos/nota 1|x]]`)
  await notas.create('Outra.md', 'Leva a [[Outra]], [[Exemplos/Outra]] e [ela](Exemplos/Outra.md)')
  await same()
  for (const text of ['agulha', 'título', '#tag', 'nota 1', 'palavra agulha', 'nada disso existe']) {
    assert.deepEqual(notas.search(text).map((hit) => [hit.note.path, hit.line, hit.heading]).sort(), (await pc.run('notes', ['search', text, 50])).sort(), text)
  }
  for (const path of ['Exemplos/Outra.md', 'Exemplos/Nota 1.md']) {
    assert.deepEqual(notas.backlinks(notas.byPath(path)).map((hit) => [hit.note.path, hit.line]).sort(), (await pc.run('notes', ['backlinks', path])).sort())
  }
  await notas.rename(notas.byPath('Exemplos/Outra.md'), 'Fim (1)/Última.md')
  const mine = await same()
  await notas.rename(notas.byPath('Fim (1)/Última.md'), 'Exemplos/Outra.md')
  await same()
  await pc.run('notes', ['rename', 'Exemplos/Outra', 'Fim (1)/Última'])
  assert.deepEqual(await there(), mine)
  await same()
})

test('a memória da IA é uma só', async () => {
  await notas.remember('Gostos', 'Prefere respostas curtas', 'Sempre.')
  await pc.run('notes', ['remember', 'Projeto', 'O Taskfy é dele', 'Texto'])
  await same()
  assert.equal(notas.brief(), await pc.run('notes', ['brief']))
  assert.match(notas.brief(), /- Gostos: Prefere respostas curtas\n- Projeto: O Taskfy é dele$/)
  await notas.remember('gostos', 'Mudou', 'Mais.', true)
  assert.match(notas.byPath('Memória da IA/Gostos.md').text, /Sempre\.\n\nMais\./)
  await dados.set('memory', false)
  assert.equal(notas.brief(), '')
  await assert.rejects(notas.remember('a', 'b', 'c'), /desligada/)
  await dados.set('memory', true)
})

test('uma nota vira fonte de um caderno, e o caderno acompanha a nota', async () => {
  const text = '---\ntags: [rede]\n---\nComeço.\n\n# Firewall #\nFiltra pacotes da rede.\n\n## Vazio\n\n## Portas\n```\n# não é título\n```\n### Fim\n' + 'Uma frase comprida para cortar. '.repeat(70)
  for (const item of [text, '# Só o título', '', 'Sem título', '# A\n# B\ntexto']) assert.deepEqual(cadernos.splitNote(item), await pc.run('split_note', item))

  const uid = await notas.create('Aulas/Firewall.md', text)
  const notebook = await dados.save(null, 'notebook', { name: 'Prova de redes' })
  await cadernos.addNote(notebook, notas.one(uid))
  await assert.rejects(cadernos.addNote(notebook, notas.one(uid)), /já é uma fonte/)
  await notas.create('Vazia.md')
  await assert.rejects(cadernos.addNote(notebook, notas.byPath('Vazia.md')), /está vazia/)
  const texts = async () => (await cadernos.passagesOf(notebook, true)).map((item) => item.text)
  assert.ok((await texts()).includes('Firewall Filtra pacotes da rede.'))
  await notas.save(uid, 'A nota mudou.', text)
  assert.deepEqual(await texts(), ['A nota mudou.'])
  await notas.remove(notas.one(uid))
  assert.ok((await texts()).includes('Começo.'))
  assert.equal(cadernos.noteOf(cadernos.sources(notebook)[0]), null)

  const { run } = await import('../src/agente/ferramentas.js')
  await notas.create('Resumo de VPN.md', 'VPN é um túnel.')
  await run('adicionar_ao_caderno', { caderno: 'Prova de redes', nota: 'Resumo de VPN' })
  assert.ok((await texts()).includes('VPN é um túnel.'))
  await assert.rejects(run('adicionar_ao_caderno', { caderno: 'Prova de redes', nota: 'Resumo de VPN', texto: 'a' }), /só um deles/)
})

test('a fonte feita de uma nota no computador chega ao celular com o texto de agora', async () => {
  await notas.create('Do celular.md', 'Texto antigo da nota.')
  await same()
  assert.equal(await pc.run('notes', ['note_source', 'Caderno do PC', 'Do celular.md']), 'Do celular')
  const note = notas.byPath('Do celular.md')
  await notas.save(note.uid, 'Texto novo da nota.', note.text)
  await same()
  const notebook = dados.list('notebook').find((item) => item.name === 'Caderno do PC')
  assert.equal(cadernos.sources(notebook.uid)[0].kind, 'note')
  assert.deepEqual((await cadernos.passagesOf(notebook.uid, true)).map((item) => item.text), ['Texto novo da nota.'])
})

test('o mapa das notas faz as mesmas contas do computador', async () => {
  const pairs = [[0, 1], [0, 2], [1, 3], [4, 5], [0, 6]]
  const wanted = [[0, 100, 100, 9, 80], [1, 110, 108, 6, 90], [2, 118, 96, 5, 70], [3, 350, 480, 5, 100], [4, 104, 118, 5, 60], [5, 100, 104, 5, 60]]
  const points = wanted.map(([, x, y, size]) => [x, y, size])
  const [flat, globe, matrix, names] = await pc.run('notes', ['map', 9, pairs, wanted, points])
  const close = (mine, theirs) => assert.ok(mine.flat(2).every((value, index) => Math.abs(value - theirs.flat(2)[index]) < 1e-6), JSON.stringify([mine, theirs]))
  close(arrange(9, pairs, 40), flat)
  close(arrange(9, pairs, 40, true), globe)
  close(turned(0.7, -0.3), matrix)
  const mine = placeNames(wanted, points, new Map([[1, 3]]), 16, [360, 500], new Set([0]))
  close([...mine].map(([index, place]) => [index, ...place]).sort((a, b) => a[0] - b[0]), names)
  assert.ok(mine.size > 2 && mine.size < 6)
  assert.deepEqual(arrange(0, []), [])
  const found = prepare(['a', 'b', 'c'], [[1, 2]])
  assert.deepEqual([found.notes, found.pairs, found.leftOut], [['b', 'c', 'a'], [[0, 1]], 0])
})

test('as ligações do mapa são as dos links', async () => {
  await notas.create('Ponto A.md', 'Vai para [[Ponto B]] e de novo [[Ponto B]], e [[Ponto A]].')
  await notas.create('Ponto B.md', 'Volta para [[Ponto A]] e [[não existe]].')
  const [all, pairs] = notas.edges()
  const names = pairs.map((pair) => pair.map((index) => all[index].path).sort()).filter((pair) => pair.some((path) => path.startsWith('Ponto')))
  assert.deepEqual(names, [['Ponto A.md', 'Ponto B.md']])
})
