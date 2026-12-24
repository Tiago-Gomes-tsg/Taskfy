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

test('uma rotina é criada, usada, mudada e apagada pelo celular', async () => {
  const ask = (method, path, data) => conexao.ask(device, method, `/controle/${path}`, data)
  assert.deepEqual((await ask('GET', 'rotinas')).routines, [])
  const { programs, wallpapers, icons, models } = await ask('GET', 'rotinas/opcoes')
  assert.deepEqual([programs.length, wallpapers.length, models[0].name], [3, 5, 'Modo jogo'])
  const save = { action: 'save', id: '', name: 'Modo estudo', icon: icons[1][0], programs: [programs[0].id], volume: 15, wallpaper: wallpapers[1].id }
  const [made] = (await ask('POST', 'rotinas', save)).routines
  assert.equal(made.summary, 'Abre Bloco de Notas, volume em 15%, papel de parede Aurora')
  assert.deepEqual(await ask('POST', 'rotinas', { action: 'run', id: made.id }), { problems: [] })
  assert.equal((await conexao.ask(device, 'GET', '/controle')).sound.volume, 15)
  assert.equal((await ask('GET', 'papeis')).used, wallpapers[1].id)
  assert.equal((await pc.run('controlled')).at(-1), programs[0].id)
  await assert.rejects(ask('POST', 'rotinas', { ...save, name: 'Outra', programs: ['cmd.exe'] }), /menu Iniciar/)
  const [changed] = (await ask('POST', 'rotinas', { ...save, id: made.id, volume: null, wallpaper: '' })).routines
  assert.deepEqual([changed.id, changed.volume, changed.wallpaper], [made.id, null, null])
  assert.deepEqual((await ask('POST', 'rotinas', { action: 'remove', id: made.id })).routines, [])
})

test('Discord, OBS e casa pelo celular, e como passos de uma rotina', async () => {
  const ask = (method, path, data) => conexao.ask(device, method, `/controle/${path}`, data)
  const before = await ask('GET', 'transmissao')
  assert.deepEqual([before.obs.configured, before.discord.configured, (await ask('GET', 'casa')).configured], [false, false, false])
  await pc.run('live')
  const { obs, discord } = await ask('GET', 'transmissao')
  assert.deepEqual([obs.scenes, obs.recording, discord.muted], [['Jogo', 'Conversa', 'Volto já'], false, false])
  assert.equal((await ask('POST', 'transmissao', { action: 'mic_mute', value: true })).discord.muted, true)
  assert.equal((await ask('POST', 'transmissao', { action: 'record', value: true })).obs.recording, true)
  const { devices } = await ask('POST', 'casa', { id: 'light.sala', on: true })
  assert.deepEqual([devices[0].name, devices[0].on], ['Luz da sala', true])
  await assert.rejects(ask('POST', 'casa', { id: 'lock.porta', on: false }), /não está mais/)

  const options = await ask('GET', 'rotinas/opcoes')
  assert.deepEqual([options.obs, options.discord, options.scenes.length, options.home.length], [true, true, 3, 6])
  const save = { action: 'save', id: '', name: 'Fim', icon: 'home', programs: [], volume: null, wallpaper: '', mic: 'unmute', scene: 'Conversa', record: 'stop', home: [{ id: 'light.sala', on: false }] }
  const [made] = (await ask('POST', 'rotinas', save)).routines
  assert.equal(made.summary, 'Desliga Luz da sala, microfone do Discord ligado, cena Conversa, para a gravação do OBS')
  assert.deepEqual(await ask('POST', 'rotinas', { action: 'run', id: made.id }), { problems: [] })
  const after = await ask('GET', 'transmissao')
  assert.deepEqual([after.obs.scene, after.obs.recording, after.discord.muted, (await ask('GET', 'casa')).devices[0].on], ['Conversa', false, false, false])
  await ask('POST', 'rotinas', { action: 'remove', id: made.id })
})
