// As fontes das extensões do Mihon, lidas no celular pelo computador.
import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as catalogo from '../src/catalogo.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import * as extensoes from '../src/extensoes.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
let home
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc(), startBridge(), dados.open('extensoes')])
  home = await pc.run('extensions')
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

test('sem computador, diz o que falta', async () => {
  await assert.rejects(catalogo.openFeed(home), /Conecte o computador/)
})

test('o repositório chega e o celular lê até o próximo capítulo', async () => {
  await conexao.join(conexao.readInvitation((await pc.run('code')).text))
  await conexao.sync()
  assert.ok(dados.list('repository').some((item) => item.url === home))

  const [source] = (await catalogo.openFeed(home)).entries
  assert.equal(source.title, 'Fonte de Teste (PT-BR)')
  const popular = await catalogo.openFeed(source.feed)
  assert.deepEqual((await catalogo.openFeed(popular.next)).entries.map((item) => item.title), ['Terceira'])
  assert.deepEqual((await catalogo.search(popular.search, 'Outra História')).entries.map((item) => item.title), ['Outra História'])
  assert.match(await extensoes.pictureUrl(popular.entries[0].cover), /^data:image\/png;base64,iVBOR/)

  const chapters = (await catalogo.openFeed(popular.entries[0].feed)).entries
  const first = chapters.at(-1)
  assert.deepEqual([first.title, first.series, first.count], ['Capítulo 1', 'Aventura Inventada', 0])
  assert.equal(await extensoes.count(first.pages), 3)
  assert.match(await extensoes.pictureUrl(catalogo.pageUrl(first.pages, 2)), /^data:image\/png/)
  assert.equal((await extensoes.following(first.pages)).title, 'Capítulo 2')
  assert.equal(await extensoes.following(chapters[0].pages), null)
})

test('o endereço de outro computador é recusado', async () => {
  await assert.rejects(catalogo.openFeed('http://extensoes.invalid/outromarca/serie/1'), /outro computador/)
})

test('os links do Mihon são reconhecidos', () => {
  for (const link of ['https://a.example/raw/repo/index.pb', ' https://a.example/repo/repo.json\n', 'a.example/index.min.json', 'repo/index.pb', 'https://a.example/index.pb?x=1', 'tachiyomi://add-repo?url=https%3A%2F%2Fa.example%2Findex.min.json']) assert.ok(extensoes.isLink(link), link)
  for (const other of ['https://a.example/opds', 'https://a.example/meuindex.json', 'https://a.example/index.html', '']) assert.ok(!extensoes.isLink(other), other)
  assert.throws(() => catalogo.parse('[{"pkg":"a","apk":"b"}]', 'https://a.example/outro.json'), extensoes.RepositoryLink)
})

test('o celular adiciona o link e instala pelo computador, depois de liberado nele', async () => {
  let [computer] = await extensoes.computers()
  assert.deepEqual([computer.home, computer.ready, computer.allowed], [home, true, false])
  await assert.rejects(extensoes.work(computer.id, 'list'), /ligue o controle/)

  const link = await pc.run('extensions', 'allow')
  computer = await extensoes.computerOf(home)
  const quick = { pause: 20 }
  assert.deepEqual(await extensoes.work(computer.id, 'add', link, quick), { url: home, title: 'Extensões do Mihon', name: 'Repositório de teste' })
  const { links, extensions } = await extensoes.work(computer.id, 'list', '', quick)
  assert.equal(links[0].url, link)
  const [first] = extensions
  assert.ok(first.installed)
  await extensoes.work(computer.id, 'uninstall', first.package, quick)
  assert.equal((await catalogo.openFeed(home)).entries.length, 0)
  await extensoes.work(computer.id, 'install', first.package, quick)
  assert.equal((await catalogo.openFeed(home)).entries.length, 1)
  await assert.rejects(extensoes.work(computer.id, 'add', 'https://a.example/index.pb', quick), /Não consegui ler/)
})
