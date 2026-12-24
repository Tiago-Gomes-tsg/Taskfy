import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { after, before, test } from 'node:test'
import * as dados from '../src/dados.js'
import * as estado from '../src/olho/estado.js'
import * as voz from '../src/voz/voz.js'

// Uma saída de som que toca cada pedaço em poucos milésimos. A comparação com o PC fica em tests/test_her_voice.py.
const played = []
class Som {
  currentTime = 0
  destination = {}
  resume = async () => { this.state = 'running' }
  suspend = async () => { this.state = 'suspended' }
  createGain = () => (this.gain = { gain: { value: 1 }, connect() {}, disconnect() {} })
  createAnalyser = () => ({ fftSize: 0, connect() {}, disconnect() {}, getFloatTimeDomainData: (into) => into.fill(0.4) })
  createBuffer = (_channels, length, rate) => ({ duration: length / rate, copyToChannel() {} })
  createBufferSource() {
    const source = { connect() {}, stop: () => { source.stopped = true; source.onended?.() }, start: (at) => { played.push({ at, source }); source.timer = setTimeout(() => source.onended?.(), 120) } }
    return source
  }
}

before(async () => {
  globalThis.AudioContext = Som
  await dados.open('voz')
})
after(() => { delete globalThis.AudioContext })

test('os controles ficam em um registro só, dentro do que a voz consegue', async () => {
  assert.deepEqual(voz.settings(), voz.USUAL)
  await voz.save({ pitch: 20 })
  await voz.save({ speed: 150 })
  assert.deepEqual(voz.settings(), { speed: 150, pitch: 20, robot: 100 })
  assert.equal(dados.list('voice').length, 1)
  await voz.save({ speed: 900, robot: 'x' })
  assert.deepEqual(voz.settings(), { speed: 200, pitch: 20, robot: 100 })
  await voz.save(voz.USUAL)
})

test('o normal antigo que ficou guardado vira o de hoje, e uma escolha é respeitada', async () => {
  await dados.save(await dados.uidOf('voice'), 'voice', { speed: 120, pitch: 50, robot: 60 }) // Como a versão 2.26.0 guardava.
  assert.deepEqual(voz.settings(), { speed: 120, pitch: 50, robot: 100 })
  await voz.save({ robot: 60 })
  assert.equal(voz.settings().robot, 61)
  await voz.save({ robot: 30 })
  assert.equal(voz.settings().robot, 30)
  await voz.save(voz.USUAL)
})

test('fala uma frase depois da outra, mexe o olho e se cala na hora', async () => {
  played.length = 0
  estado.now.level = 0
  assert.equal(await voz.say('Bom dia. Boa noite.', { volume: 0.5 }), true)
  assert.equal(played.length, 2)
  assert.ok(played[1].at > played[0].at + 0.5)
  assert.ok(estado.now.level > 0.9)
  assert.equal(await voz.say('☃'), false)

  const long = voz.say('Esta frase não chega ao fim.')
  await new Promise((resolve) => { setTimeout(resolve, 5) })
  voz.hush()
  assert.equal(await long, false)
  assert.ok(played.at(-1).source.stopped || played.length === 2)

  const first = voz.say('Uma.')
  const second = voz.say('Outra.')
  assert.deepEqual(await Promise.all([first, second]), [false, true])
})

test('nada mais usa a voz do Android', () => {
  for (const file of ['Voz.java', 'TaskfyLink.java']) {
    const code = readFileSync(new URL(`../android/app/src/main/java/app/taskfy/celular/${file}`, import.meta.url), 'utf8')
    assert.ok(!code.includes('speech.tts'), file)
  }
})
