import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import JSZip from 'jszip'
import { loadEnv } from 'vite'
import { search } from '../ferramentas/publico.js'
import { PHONE_APP, RELEASES } from '../src/versao.js'

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')

test('o celular diz uma versão só, e baixa do mesmo lugar que o computador mostra', () => {
  const { version } = JSON.parse(read('../package.json'))
  assert.match(read('../android/app/build.gradle'), new RegExp(`versionName "${version.replaceAll('.', '\\.')}"`))
  const about = read('../../taskfy/core/about.py')
  assert.ok(about.includes(`RELEASES = "${RELEASES}"`))
  assert.equal(PHONE_APP, `${RELEASES}/download/${about.match(/\/download\/([\w.-]+)"/)[1]}`)
})

test('o aplicativo público não leva o Client ID desta máquina', () => {
  const env = loadEnv('publico', new URL('..', import.meta.url).pathname.replace(/^\/(\w:)/, '$1'))
  assert.equal(env.VITE_SPOTIFY_ID, '')
  assert.equal(env.VITE_PUBLICO, '1')
})

test('a conferência acha o que não pode ir junto', async () => {
  const zip = new JSZip()
  zip.file('assets/a.js', 'const id="SEGREDO-123"')
  zip.file('res/b.xml', Buffer.from('fulano', 'utf16le'))
  zip.file('c.txt', 'nada')
  const apk = await zip.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' })
  assert.deepEqual(await search(apk, [['o código', 'segredo-123'], ['a pessoa', 'Fulano'], ['a senha', 'outra']]), ['o código, em assets/a.js', 'a pessoa, em res/b.xml'])
})
