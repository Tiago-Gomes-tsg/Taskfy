// A conta da pessoa e as conexões que passam do computador para o celular. Todas as senhas daqui são inventadas.
import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as conexao from '../src/conexao.js'
import * as contas from '../src/contas.js'
import * as dados from '../src/dados.js'
import { openSecrets, secret, setSecret } from '../src/internet.js'
import * as perfil from '../src/perfil.js'
import { ponte } from '../src/ponte.js'
import * as regras from '../src/regras.js'
import * as spotify from '../src/spotify.js'
import { startBridge, startPc } from './pc.js'

const TOKEN = `github_pat_${'a1'.repeat(20)}`
const OTHER = `github_pat_${'b2'.repeat(20)}`
const CLIENT = 'fedcba9876543210'.repeat(2)
// Um JPEG de 1 por 1.
const PICTURE = '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/yQALCAABAAEBAREA/8wABgAQEAX/2gAIAQEAAD8A0s8g/9k='

let pc
let bridge
let id
const accounts = (...value) => pc.run('accounts', value)
const connect = (secrets, settings = {}) => accounts('connect', secrets, settings)
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc('--com-dados'), startBridge(), dados.open('contas')])
  await dados.set('name', 'Celular de teste')
  perfil.start()
})
after(async () => {
  await pc.stop()
  bridge.stop()
})

test('a foto escolhida antes de conectar não apaga o nome do computador', async () => {
  await accounts('rename', 'Ana')
  await perfil.setPhoto(`data:image/jpeg;base64,${PICTURE}`)
  assert.ok(perfil.photo().endsWith(PICTURE))
  const { port, code } = conexao.readInvitation((await pc.run('code')).text)
  await conexao.join({ addresses: ['127.0.0.1'], port, code })
  await conexao.sync()
  await conexao.sync()
  ;[{ id }] = conexao.peers()
  assert.equal(perfil.name(), 'Ana')
  assert.deepEqual(await accounts('profile'), ['Ana', PICTURE, true])
})

test('nome e foto vão e voltam, e o que não é foto não aparece', async () => {
  await perfil.rename('  Ana   Maria ')
  await conexao.sync()
  assert.equal((await accounts('profile'))[0], 'Ana Maria')
  await perfil.setPhoto(null)
  await conexao.sync()
  assert.deepEqual(await accounts('profile'), ['Ana Maria', '', false])
  await accounts('rename', 'Ana')
  await conexao.sync()
  assert.equal(perfil.name(), 'Ana')
  assert.equal(perfil.photo(), null)
  await assert.rejects(perfil.setPhoto('data:image/jpeg;base64,PHN2Zz4='))
  await assert.rejects(perfil.rename('  '), /Escreva/)
})

test('o nível é o mesmo nos dois', async () => {
  await regras.review(regras.cards()[0], 'good')
  await regras.complete(regras.tasks()[0].uid)
  await accounts('focus', [0, 1500], [1, 3000], [2, 100], [5, 9000])
  await conexao.sync()
  await conexao.sync()
  const { level, points, into, streak } = perfil.level()
  assert.deepEqual([level, points, into, streak], await accounts('level'))
  assert.ok(points > 50 && streak >= 3)
})

test('nada vem sem permissão no computador e sem aceitar aqui', async () => {
  await connect({ 'github.token': TOKEN, 'steam.api_key': '0123456789abcdef'.repeat(2) }, { 'github.login': 'ana', 'spotify.client_id': CLIENT })
  await assert.rejects(contas.look(id), (error) => error.status === 403)
  await accounts('give', true)
  assert.deepEqual(await contas.look(id), [])
  assert.deepEqual(contas.offers().map((offer) => [offer.wanted, offer.list.map((item) => item.name)]), [[null, ['GitHub', 'Steam', 'Spotify']]])
  assert.equal(secret('github'), undefined)
  assert.ok(!JSON.stringify(contas.offers()).includes(TOKEN))

  assert.deepEqual(await contas.take(id), ['GitHub', 'Spotify'])
  assert.deepEqual(secret('github'), { login: 'ana', token: TOKEN })
  assert.equal(spotify.client(), CLIENT)
  assert.deepEqual(contas.offerOf(id).list.map(contas.place), ['here', 'computer', 'enter'])
  assert.deepEqual(await accounts('given'), [['GitHub', 'Spotify']])
})

test('o que muda no computador vem, e o que a pessoa fez aqui fica', async () => {
  await connect({ 'github.token': OTHER })
  assert.deepEqual(await contas.look(id), ['GitHub'])
  assert.equal(secret('github').token, OTHER)
  await setSecret('github', null)
  assert.deepEqual(await contas.look(id), [])
  await setSecret('github', { login: 'eu', token: TOKEN })
  await connect({ 'github.token': `github_pat_${'c3'.repeat(20)}` })
  assert.deepEqual(await contas.look(id), [])
  assert.equal(secret('github').login, 'eu')
  await contas.refuse(id)
  await setSecret('github', null)
  assert.deepEqual(await contas.look(id), [])
})

test('ao remover o computador, a escolha não vale para a próxima vez', async () => {
  contas.start()
  await contas.take(id)
  await conexao.forget(id)
  assert.equal(contas.offerOf(id).wanted, null)
  assert.deepEqual(contas.offers(), [])
})

test('no aplicativo as senhas vão para o disco cifradas, também as de antes', async () => {
  const flip = async (text) => [...text].reverse().join('')
  Object.assign(ponte, { native: true, seal: flip, unseal: flip })
  try {
    await dados.open('cofre')
    await dados.set('secrets', { antiga: 'senha-de-antes' })
    await openSecrets()
    assert.equal(dados.get('secrets'), null)
    await Promise.all([setSecret('uma', '1'), setSecret('duas', '2'), setSecret('uma', null)])
    await dados.open('cofre')
    assert.ok(!dados.get('sealed').includes('senha-de-antes'))
    await openSecrets()
    assert.deepEqual([secret('antiga'), secret('uma'), secret('duas')], ['senha-de-antes', undefined, '2'])

    // Sem o cofre, o que já existia continua a abrir.
    await dados.open('sem-cofre')
    await dados.set('secrets', { antiga: 'x' })
    ponte.seal = async () => { throw new Error('sem cofre') }
    await openSecrets()
    assert.equal(secret('antiga'), 'x')
  } finally {
    ponte.native = false
  }
})
