import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { test } from 'node:test'
import * as dados from '../src/dados.js'
import { evaluate, strength } from '../src/protecao.js'
import { kindOf, store, toBase64 } from '../src/receber.js'
import { startBridge } from './pc.js'

const root = path.resolve(import.meta.dirname, '../..')
const good = { lock: true, patch: '2026-11-05', encryption: 5, debugging: false, accessibility: [], listeners: ['com.google.android.gms'], wifi: 4 }
const states = (facts) => Object.fromEntries(evaluate(facts, new Date('2026-12-23')).map((check) => [check.key, check.state]))

test('o que o Android não conta nunca aparece como certo', () => {
  assert.deepEqual(new Set(Object.values(states(good))), new Set(['ok']))
  assert.deepEqual(states({ ...good, lock: false, wifi: 0, encryption: 1, patch: '2026-01-05', debugging: true, accessibility: ['com.exemplo.x'] }),
    { security: 'bad', wifi: 'bad', encryption: 'bad', update: 'bad', developer: 'warn', accessibility: 'warn', notifications: 'ok' })
  const lost = states({ lock: true, wifi: -1 })
  for (const key of ['update', 'encryption', 'accessibility', 'notifications', 'wifi']) assert.equal(lost[key], 'unknown', key)
  assert.equal(states({ ...good, listeners: ['com.googlex.falso'] }).notifications, 'warn')
})

test('a força da senha é a mesma do PC', () => {
  const texts = ['a', 'senha123', 'aaaaaaaaaaaa', 'Casa2024', 'correto cavalo bateria', 'x9$Kq2!vLp0Zr', 'çãé'.repeat(4), '12345', 'abcdefghijkl', 'Z'.repeat(5) + 'ab1!'.repeat(30)]
  const code = 'import json,sys;from taskfy.core.cyber.reading import password as p;print(json.dumps([[c.state,c.value] for t in json.loads(sys.argv[1]) for c in p(t)]))'
  const pc = JSON.parse(execFileSync(process.env.TASKFY_PYTHON || 'python', ['-c', code, JSON.stringify(texts)], { cwd: root }))
  assert.deepEqual(texts.map((text) => { const { state, value } = strength(text); return [state, value] }), pc)
})

test('uma foto ou um arquivo é guardado inteiro, em pedaços', async () => {
  const bridge = await startBridge()
  await dados.open('receber')
  try {
    const bytes = crypto.getRandomValues(new Uint8Array(60_000))
    const big = new Blob(Array(60).fill(bytes))
    const steps = []
    const sha256 = await store(big, 'Férias.JPG', (percent) => steps.push(percent))
    const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', await big.arrayBuffer()))
    assert.equal(sha256, Buffer.from(hash).toString('hex'))
    assert.deepEqual(steps, [41, 83, 100])
    const empty = await store(new Blob([]), 'vazio.txt')
    assert.match(empty, /^e3b0c442/)
  } finally { bridge.stop() }
  assert.deepEqual(['a.pdf', 'b.MP4', 'c.jpeg', 'd', 'e.docx', 'f.flac'].map(kindOf), ['book', 'video', 'image', 'other', 'document', 'music'])
  assert.equal(toBase64(new Uint8Array([0, 255, 16])), 'AP8Q')
})
