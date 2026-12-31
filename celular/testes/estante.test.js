// A Estante no celular: as pastas do PC, e os quadrinhos em CBZ e CBR.
import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, before, test } from 'node:test'
import JSZip from 'jszip'
import { build } from 'vite'
import { rar } from '../ferramentas/rar.js'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import * as estante from '../src/estante.js'
import { comicByParts, comicPages } from '../src/quadrinho.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc(), startBridge(), dados.open('estante')])
  await dados.set('name', 'Celular de teste')
  await conexao.join(conexao.readInvitation((await pc.run('code')).text))
  await conexao.sync()
})
after(async () => {
  await conexao.sync()
  await pc.stop()
  bridge.stop()
})

const jpg = (text) => Buffer.concat([Buffer.from([0xff, 0xd8]), Buffer.from(text)])
const textOf = async (blob) => Buffer.from(await blob.arrayBuffer()).subarray(2).toString()
const crcTable = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k += 1) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0 })
const crc = (bytes) => ~bytes.reduce((sum, byte) => crcTable[(sum ^ byte) & 0xff] ^ (sum >>> 8), -1) >>> 0

/** Um RAR 4 só com arquivos guardados sem comprimir, como em tests/comics.py. */
function makeRar(files) {
  const block = (kind, flags, fields) => {
    const head = Buffer.alloc(7 + fields.length)
    head.writeUInt8(kind, 2)
    head.writeUInt16LE(flags, 3)
    head.writeUInt16LE(head.length, 5)
    fields.copy(head, 7)
    head.writeUInt16LE(crc(head.subarray(2)) & 0xffff, 0)
    return head
  }
  const parts = [Buffer.from('526172211a0700', 'hex'), block(0x73, 0, Buffer.alloc(6))]
  for (const [name, data] of Object.entries(files)) {
    const fields = Buffer.alloc(25)
    fields.writeUInt32LE(data.length, 0)
    fields.writeUInt32LE(data.length, 4)
    fields.writeUInt8(2, 8)
    fields.writeUInt32LE(crc(data), 9)
    fields.writeUInt32LE(0x5a210000, 13)
    fields.writeUInt8(20, 17)
    fields.writeUInt8(0x30, 18)
    fields.writeUInt16LE(name.length, 19)
    fields.writeUInt32LE(0x20, 21)
    parts.push(block(0x74, 0x8000, Buffer.concat([fields, Buffer.from(name)])), data)
  }
  return Buffer.concat([...parts, block(0x7b, 0x4000, Buffer.alloc(0))])
}
const bufferOf = (bytes) => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length)

test('a pasta de cada livro é a mesma no PC', async () => {
  const cases = [['epub', 'Mangá'], ['pdf', 'Mangás do Zé'], ['pdf', 'HQ 1'], ['pdf', 'Redes'], ['cbz', 'Edição 1'], ['cbr', '1', 'Mangás'], ['online', 'x'], ['pdf', 'Graphic Novel', ''], ['pdf', 'Comicidade'], ['cbz', 'MANHWA']]
  assert.deepEqual(cases.map(([kind, ...names]) => estante.guess(kind, ...names)), await pc.run('shelf', ['guess', ...cases]))
})

test('um CBR do PC chega ao celular em pastas e abre', async () => {
  const rar = makeRar({ 'p10.jpg': jpg('dez'), 'p2.jpg': jpg('dois'), 'leia.txt': Buffer.from('nada') })
  assert.deepEqual(await pc.run('shelf', ['add', 'Edição 3.cbr', rar.toString('hex'), 'Minha série']), [['Edição 3', 'comic', 'Minha série', 0]])
  await conexao.sync()
  const [item] = estante.placed(await conexao.library())
  assert.deepEqual([item.title, item.category, item.collection, item.progress], ['Edição 3', 'comic', 'Minha série', 0])
  // O PC manda o arquivo como ele é, e o CBR é aberto aqui.
  const book = await comicPages(await (await fetch(await conexao.urlOf(item))).arrayBuffer(), async () => undefined)
  assert.deepEqual([await textOf(await book.page(0)), await textOf(await book.page(1))], ['dois', 'dez'])
})

test('mudar de pasta vale nos dois, sem perder a leitura', async () => {
  const [item] = estante.placed(await conexao.library())
  const uid = await dados.uidOf('reading', item.sha256)
  await dados.save(uid, 'reading', { progress_percent: 50, page_index: 0, page_count: 2 })
  await estante.place(item, { category: 'manga', collection: '  Outra   série ' })
  await conexao.sync()
  assert.deepEqual(await pc.run('shelf', ['list']), [['Edição 3', 'manga', 'Outra série', 50]])
  await pc.run('shelf', ['move', 'Edição 3', 'book', ''])
  await conexao.sync()
  const [now] = estante.placed(await conexao.library())
  assert.deepEqual([now.category, now.collection, now.progress], ['book', '', 50])
  await assert.rejects(estante.place(item, { category: 'constructor' }), /Escolha/)
})

test('CBR e CBZ abrem inteiros, mesmo com o nome trocado', async () => {
  const files = { 'b/10.png': jpg('dez'), 'b/9.png': jpg('nove'), '__MACOSX/1.png': jpg('nada') }
  const zip = new JSZip()
  for (const [name, data] of Object.entries(files)) zip.file(name, data)
  const zipped = await zip.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' })
  for (const data of [makeRar(files), zipped]) {
    const book = await comicPages(bufferOf(data), async () => undefined)
    assert.equal(book.count, 2)
    // Ler duas vezes e fora de ordem dá a mesma página.
    for (const [index, wanted] of [[1, 'dez'], [0, 'nove'], [1, 'dez']]) assert.equal(await textOf(await book.page(index)), wanted)
  }
  await assert.rejects(comicPages(bufferOf(makeRar({ 'leia.txt': Buffer.from('oi') })), async () => undefined), /páginas/)
  await assert.rejects(comicPages(bufferOf(makeRar(files).subarray(0, 120)), async () => undefined))
  const plain = globalThis.fetch
  globalThis.fetch = async (_url, { headers }) => {
    const [, from, to] = headers.Range.match(/(\d+)-(\d+)/).map(Number)
    return new Response(zipped.subarray(from, to + 1), { status: 206 })
  }
  try {
    const book = await comicByParts('x', zipped.length)
    assert.deepEqual([await textOf(await book.page(0)), await textOf(await book.page(1))], ['nove', 'dez'])
    globalThis.fetch = async () => new Response(zipped, { status: 200 })
    await assert.rejects(comicByParts('x', zipped.length), /trechos/)
  } finally { globalThis.fetch = plain }
})

test('o CBR abre com a proteção do aplicativo, que não deixa criar código a partir de texto', async () => {
  const folder = mkdtempSync(join(tmpdir(), 'taskfy-rar-'))
  try {
    await build({
      configFile: false, logLevel: 'silent', plugins: [rar()],
      build: { outDir: folder, minify: false, lib: { entry: 'src/quadrinho.js', formats: ['es'], fileName: 'quadrinho' } },
    })
    writeFileSync(join(folder, 'um.cbr'), makeRar({ '1.png': jpg('um'), '2.png': jpg('dois') }))
    writeFileSync(join(folder, 'package.json'), '{"type":"module"}')
    writeFileSync(join(folder, 'abrir.js'), `
      import { readFileSync } from 'node:fs'
      import { comicPages } from './quadrinho.js'
      const all = (path) => new Uint8Array(readFileSync(path)).buffer
      const book = await comicPages(all('um.cbr'), async () => all(process.argv[2]))
      console.log(book.count, Buffer.from(await (await book.page(1)).arrayBuffer()).subarray(2).toString())`)
    const wasm = join(import.meta.dirname, '../node_modules/node-unrar-js/esm/js/unrar.wasm')
    const said = execFileSync(process.execPath, ['--disallow-code-generation-from-strings', 'abrir.js', wasm], { cwd: folder, encoding: 'utf8' })
    assert.equal(said.trim(), '2 dois')
  } finally { rmSync(folder, { recursive: true, force: true }) }
})

test('um CBZ do PC é lido página por página, também com o nome .zip', async () => {
  const zip = new JSZip()
  for (const [name, text] of [['p10.jpg', 'dez'], ['p2.jpg', 'dois']]) zip.file(name, jpg(text))
  await pc.run('shelf', ['add', 'Edição 4.zip', (await zip.generateAsync({ type: 'nodebuffer' })).toString('hex'), ''])
  await conexao.sync()
  const item = estante.placed(await conexao.library()).find((one) => one.title === 'Edição 4')
  assert.deepEqual([item.name, item.kind, item.category], ['Edição 4.cbz', 'book', 'comic'])
  const url = await conexao.urlOf(item)
  const asked = []
  const plain = globalThis.fetch
  globalThis.fetch = (address, options) => { asked.push(options?.headers?.Range); return plain(address, options) }
  try {
    const book = await comicByParts(url, item.size)
    assert.equal(book.count, 2)
    assert.deepEqual([await textOf(await book.page(0)), await textOf(await book.page(1))], ['dois', 'dez'])
  } finally { globalThis.fetch = plain }
  assert.ok(asked.length === 4 && asked.every((range) => /^bytes=\d+-\d+$/.test(range)), String(asked))
})

test('as coleções e as edições ficam na ordem do PC', async () => {
  const books = [['Ação #10 (2003)', '11 - Zeta'], ['ação #2', '11 - Zeta'], ['Ação #14.5 (2003)', '11 - Zeta'], ['Ação #14 (2003)', '11 - Zeta'], ['Ação #01', '11 - Zeta'], ['Único', '2 - Beta'], ['Solto 3', ''], ['solto 20', ''], ['Água', 'Épica'], ['Um', 'eco'], ['Dois', 'Fim']]
  const here = [...estante.collections(books.map(([title, collection]) => ({ title, collection })))]
  const there = await pc.run('shelf', ['order', ...books])
  assert.deepEqual(here.filter(([name]) => name).map(([name, inside]) => [name, inside.map((book) => book.title)]), there.filter(([name]) => name))
  assert.deepEqual(there[0][0], '2 - Beta')
  const mixed = [['Z 10', 'manga', ''], ['B', 'comic', '10 - Um'], ['A', 'comic', '2 - Dois'], ['Z 9', 'manga', ''], ['C', 'book', '']].map(([title, category, collection]) => ({ title, category, collection }))
  assert.deepEqual(estante.inShelfOrder(mixed).map((book) => book.title), ['C', 'Z 9', 'Z 10', 'A', 'B'])
  assert.deepEqual(estante.inOrder(books.filter(([, name]) => name === '11 - Zeta').map(([title]) => ({ title }))).map((book) => book.title), ['Ação #01', 'ação #2', 'Ação #10 (2003)', 'Ação #14 (2003)', 'Ação #14.5 (2003)'])
  assert.deepEqual(['Série #10 (2003) (Grupo)', '(Só isto)', 'Série (nova) #1'].map(estante.shortTitle), ['Série #10', '', 'Série (nova) #1'])
})

test('um título lido direto do repositório também fica na pasta dele', async () => {
  const uid = await dados.uidOf('online', 'https://gibis.example/opds', 'ep-1')
  await dados.save(uid, 'online', { title: 'Episódio 1', author: '', favorite: 0, progress_percent: 40, pages: 'https://gibis.example/{pageNumber}.jpg', repository: 'https://gibis.example/opds', entry_id: 'ep-1', page_index: 3, page_count: 10 })
  const find = () => estante.shelf([]).find((book) => book.uid === uid)
  assert.deepEqual([find().category, find().collection, find().progress], ['comic', '', 40])
  await estante.place(find(), { category: 'manga', collection: 'Gibis' })
  assert.deepEqual([find().category, find().collection, dados.find(uid).page_index], ['manga', 'Gibis', 3])
})
