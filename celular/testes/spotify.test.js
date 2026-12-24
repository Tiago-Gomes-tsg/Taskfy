import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { before, beforeEach, test } from 'node:test'
import * as dados from '../src/dados.js'
import * as guardar from '../src/guardar.js'
import { ponte } from '../src/ponte.js'
import * as spotify from '../src/spotify.js'

const CLIENT = '0123456789abcdef0123456789abcdef'
let seen
let answers
let tokens
const song = (number) => ({ uri: `spotify:track:${number}`, name: `Música ${number}`, artists: [{ name: 'Banda' }], album: { images: [{ url: 'g' }, { url: 'm' }, { url: 'p' }] }, duration_ms: 1000 })

before(() => dados.open('spotify'))
beforeEach(async () => {
  seen = []
  answers = {}
  tokens = 0
  ponte.signIn = async (options) => { seen.push(options); return { code: 'codigo', port: 50000 } }
  globalThis.fetch = async (url, { method = 'GET', headers = {}, body } = {}) => {
    const { host, pathname, searchParams } = new URL(url)
    if (host === 'accounts.spotify.com') {
      tokens += 1
      seen.push(Object.fromEntries(body))
      return answers.token?.shift() ?? Response.json({ access_token: `a${tokens}`, refresh_token: `r${tokens}`, expires_in: 3600 })
    }
    const path = `${method} ${pathname.replace('/v1', '')}`
    seen.push({ path, query: Object.fromEntries(searchParams), body: body && JSON.parse(body), key: headers.Authorization })
    return answers[path]?.shift() ?? new Response(null, { status: 204 })
  }
  await spotify.disconnect()
  await spotify.connect(CLIENT)
})

test('entra sem senha nem segredo, com o endereço da porta que abriu', async () => {
  const [{ url, state }, exchange] = seen
  assert.match(url, /redirect_uri=http%3A%2F%2F127\.0\.0\.1%3A\{port\}%2Fcallback$/)
  assert.ok(url.includes(state) && url.includes('code_challenge_method=S256'))
  assert.equal(exchange.redirect_uri, 'http://127.0.0.1:50000/callback')
  const digest = Buffer.from(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(exchange.code_verifier))).toString('base64url')
  assert.ok(url.includes(`code_challenge=${digest}&`) || url.includes(`code_challenge=${digest}`))
  assert.ok(!('client_secret' in exchange))
  await assert.rejects(spotify.connect('curto'), /32 letras/)
})

test('mostra o que toca como o computador mostra', async () => {
  answers['GET /me/player'] = [Response.json({ device: { id: 'd', name: 'Celular', volume_percent: 40 }, item: song(1), is_playing: true, progress_ms: 5 })]
  answers['GET /me/library/contains'] = [Response.json([true])]
  const { playing } = await spotify.ask('GET', 'spotify')
  assert.deepEqual([playing.item.title, playing.item.detail, playing.item.cover, playing.liked, playing.volume], ['Música 1', 'Banda', 'm', true, 40])
  assert.deepEqual(await spotify.ask('GET', 'spotify'), { connected: true, playing: null })
})

test('sem nada aberto toca só em um celular', async () => {
  const none = () => Response.json({ error: { status: 404, reason: 'NO_ACTIVE_DEVICE' } }, { status: 404 })
  answers['PUT /me/player/play'] = [none()]
  answers['GET /me/player/devices'] = [Response.json({ devices: [{ id: 'caixa', type: 'Speaker' }, { id: 'cel', type: 'Smartphone' }] })]
  await spotify.ask('POST', 'spotify', { action: 'play', uris: Array.from({ length: 150 }, (_, index) => `u${index}`), start: 'u120' })
  const plays = seen.filter((item) => item.path === 'PUT /me/player/play')
  assert.equal(plays[1].query.device_id, 'cel')
  assert.equal(plays[1].body.uris[0], 'u120')
  answers['PUT /me/player/play'] = [none()]
  answers['GET /me/player/devices'] = [Response.json({ devices: [{ id: 'caixa', type: 'Speaker' }] })]
  await assert.rejects(spotify.ask('POST', 'spotify', { action: 'play' }), /Abra o Spotify neste celular/)
})

test('renova o acesso uma vez só, e o que foi retirado é apagado', async () => {
  const refused = () => new Response('{}', { status: 401 })
  answers['GET /me/playlists'] = [refused(), refused()]
  await Promise.all([spotify.ask('POST', 'spotify/lista', { list: 'playlists' }), spotify.ask('POST', 'spotify/lista', { list: 'playlists' })])
  assert.equal(tokens, 2)
  answers['GET /me/playlists'] = [refused()]
  answers.token = [Response.json({ error: 'invalid_grant' }, { status: 400 })]
  await assert.rejects(spotify.ask('POST', 'spotify/lista', { list: 'playlists' }), /Conecte de novo/)
  assert.equal(spotify.connected(), false)
  assert.ok(!JSON.stringify(dados.get('secrets')).includes('r2'))
})

test('guardar no celular respeita o tipo, o espaço e o que a pessoa tirou', () => {
  const file = (sha256, kind, gigas, device = 'pc') => ({ sha256, kind, size: gigas * 1024 ** 3, copies: [{ device }] })
  const items = [file('a', 'book', 0.5, 'here'), file('b', 'book', 3), file('c', 'book', 0.2), file('d', 'video', 0.1), file('e', 'book', 0.1), file('f', 'book', 0.25)]
  const found = guardar.wanted(items, { kinds: ['book'], limit: 1, never: ['e'] })
  assert.deepEqual(found.map((item) => item.sha256), ['c', 'f'])
})
