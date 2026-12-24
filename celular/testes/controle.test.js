import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import * as conexao from '../src/conexao.js'
import * as dados from '../src/dados.js'
import { startBridge, startPc } from './pc.js'

let pc
let bridge
let device
before(async () => {
  ;[pc, bridge] = await Promise.all([startPc('--com-agente'), startBridge(), dados.open('controle')])
  device = (await conexao.join(conexao.readInvitation((await pc.run('code')).text))).id
  await conexao.sync()
})
after(async () => {
  await conexao.sync()
  await pc.stop()
  bridge.stop()
})

const act = (action, value) => conexao.ask(device, 'POST', '/controle', { action, value })

test('o celular controla a música, o som e os programas do computador', async () => {
  const state = await conexao.ask(device, 'GET', '/controle')
  assert.equal(state.music.title, 'Chuva calma')
  assert.equal((await act('volume', 30)).sound.volume, 30)
  assert.equal((await act('music_play', 1)).music.title, 'Trilha para estudar')
  assert.deepEqual((await conexao.ask(device, 'GET', '/controle/fila')).tracks, ['Chuva calma', 'Trilha para estudar'])
  const { programs } = await conexao.ask(device, 'GET', '/controle/programas')
  await act('open', programs[1].id)
  await assert.rejects(act('open', 'cmd.exe'), /lista/)
  assert.equal((await act('shutdown')).waiting.action, 'shutdown')
  assert.equal((await act('cancel')).waiting, null)
  assert.deepEqual(await pc.run('controlled'), ['app!Calculadora'])
})

test('o celular vê as janelas abertas, traz para a frente, minimiza e fecha', async () => {
  const touch = (action, id) => conexao.ask(device, 'POST', '/controle/janelas', { action, id })
  const { windows } = await conexao.ask(device, 'GET', '/controle/janelas')
  assert.deepEqual(windows.map((item) => item.program), ['WINWORD', 'chrome', 'notepad', 'Taskfy'])
  assert.equal((await touch('focus', '3-1')).windows[2].active, true)
  assert.equal((await touch('minimize', '3-1')).windows[2].minimized, true)
  assert.equal((await touch('close', '3-1')).windows.length, 3)
  // O Word perguntou se quer salvar e continua aberto.
  const word = await touch('close', '1-1')
  assert.deepEqual([word.done, word.windows.length], [false, 3])
  await assert.rejects(touch('close', '3-1'), /não está mais aberta/)

  await assert.rejects(conexao.ask(device, 'POST', '/controle/tela', { screen: 0 }), /tela não está liberada/)
  await pc.run('screen', true)
  const { image, screens } = await conexao.ask(device, 'POST', '/controle/tela', { screen: 0 })
  assert.equal(screens, 2)
  assert.equal(Buffer.from(image, 'base64').subarray(0, 3).toString('hex'), 'ffd8ff')
})

test('jogos, papel de parede e Spotify do computador', async () => {
  const ask = (method, path, data) => conexao.ask(device, method, `/controle/${path}`, data)
  const { games } = await ask('GET', 'jogos')
  assert.deepEqual([games.length, games[0].name], [5, 'Corrida no Deserto'])
  await ask('POST', 'jogos', { action: 'play', id: 1 })
  const { pictures } = await ask('POST', 'figuras', { kind: 'game', ids: ['1', '5'] })
  assert.ok(pictures['1'].length > 100 && pictures['5'] === '')
  assert.equal((await ask('GET', 'papeis?monitor=1')).used, 'w/1')
  assert.equal((await ask('POST', 'papeis', { action: 'use', id: 'w/2', monitor: 1 })).used, 'w/2')
  assert.equal((await ask('GET', 'spotify')).connected, false)
  await pc.run('spotify', true)
  assert.equal((await ask('GET', 'spotify')).playing.item.title, 'Música 1')
  assert.equal((await ask('POST', 'spotify', { action: 'pause' })).playing.playing, false)
  const { items } = await ask('POST', 'spotify/lista', { list: 'tracks', value: 'spotify:playlist:1' })
  assert.equal((await ask('POST', 'spotify', { action: 'play', context: 'spotify:playlist:1', start: items[4].uri })).playing.item.title, 'Música 5')
})

test('sem a liberação no computador, nada responde', async () => {
  await pc.run('control', false)
  await assert.rejects(conexao.ask(device, 'GET', '/controle'), /não está liberado/)
  await assert.rejects(act('lock'), /não está liberado/)
  await pc.run('control', true)
})
