// O Spotify direto deste celular, sem o computador. Responde como taskfy/ui/leisure_remote.py, para a tela ser a mesma.
// As regras do Spotify: só botões controlam, nunca IA nem voz; nada é calculado a partir do que foi ouvido; desconectar apaga tudo.
import * as dados from './dados.js'
import { secret, setSecret } from './internet.js'
import { ponte } from './ponte.js'

const API = 'https://api.spotify.com/v1'
const TOKEN = 'https://accounts.spotify.com/api/token'
const NAME = 'spotify'
const PORT = 47815
const DELAY = 400
const SCOPES = 'user-read-playback-state user-modify-playback-state user-read-currently-playing user-read-recently-played '
  + 'user-top-read playlist-read-private playlist-read-collaborative user-library-read user-library-modify'
const AGAIN = 'O acesso ao Spotify venceu ou foi retirado. Conecte de novo.'

/** Vem de .env.local, que não vai para o repositório. Sem ele, a pessoa cola o dela. */
const ownClient = import.meta.env?.VITE_SPOTIFY_ID ?? ''
/** O que veio de um computador da pessoa vale antes. Ele só diz qual é o app, e não abre a conta. */
export const client = () => dados.get('spotify-client') ?? ownClient
export const connected = () => Boolean(secret(NAME))
let liked = { uri: '', value: false }
let waitUntil = 0
let renewing = null

export function disconnect() {
  liked = { uri: '', value: false }
  return setSecret(NAME, null)
}

const base64 = (bytes) => btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')
const random = (size) => base64(crypto.getRandomValues(new Uint8Array(size)))

async function reach(url, options) {
  try { return await fetch(url, options) } catch (error) { throw new Error('Não foi possível falar com o Spotify. Confira a internet.', { cause: error }) }
}

async function askToken(fields, before = {}) {
  const reply = await reach(TOKEN, { method: 'POST', body: new URLSearchParams(fields) })
  const data = await reply.json().catch(() => ({}))
  if (reply.ok && data.access_token) {
    return { client: fields.client_id, access: data.access_token, refresh: data.refresh_token ?? before.refresh, expires: Date.now() + ((data.expires_in ?? 3600) - 60) * 1000 }
  }
  if (data.error === 'invalid_grant') {
    await disconnect()
    throw new Error(AGAIN)
  }
  if (data.error === 'invalid_client') throw new Error('O Spotify não conhece este Client ID. Confira se copiou o código inteiro.')
  throw new Error(`O Spotify não concluiu o acesso (${reply.status}). Tente de novo.`)
}

/** Abre o site do Spotify e espera a pessoa aceitar. A senha só é digitada lá. */
export async function connect(id = client()) {
  id = id.trim()
  if (!/^[0-9a-f]{32}$/i.test(id)) throw new Error('O Client ID tem 32 letras e números. Ele aparece na página do seu app no Spotify.')
  const [verifier, state] = [random(64), random(24)]
  const challenge = base64(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))))
  const query = new URLSearchParams({ client_id: id, response_type: 'code', state, scope: SCOPES, code_challenge_method: 'S256', code_challenge: challenge })
  const url = `https://accounts.spotify.com/authorize?${query}&redirect_uri=${encodeURIComponent('http://127.0.0.1:')}{port}${encodeURIComponent('/callback')}`
  const { code, port } = await ponte.signIn({ url, state, port: PORT })
  if (!code) throw new Error('O acesso não foi aceito no site do Spotify.')
  await setSecret(NAME, await askToken({ grant_type: 'authorization_code', code, redirect_uri: `http://127.0.0.1:${port}/callback`, client_id: id, code_verifier: verifier }))
}

/** Uma renovação por vez: cada uma troca a chave que a próxima usaria. */
function access(refused = '') {
  const tokens = secret(NAME)
  if (!tokens) throw new Error('Conecte a sua conta do Spotify primeiro.')
  if (tokens.access !== refused && Date.now() < tokens.expires) return tokens.access
  renewing ??= askToken({ grant_type: 'refresh_token', refresh_token: tokens.refresh, client_id: tokens.client }, tokens)
    .then(async (fresh) => {
      if (!connected()) throw new Error(AGAIN) // Desconectou enquanto renovava.
      await setSecret(NAME, fresh)
      return fresh.access
    }).finally(() => { renewing = null })
  return renewing
}

async function call(method, path, query = {}, body) {
  const left = waitUntil - Date.now()
  if (left > 0) throw new Error(`O Spotify pediu para esperar ${Math.ceil(left / 1000)} segundos.`)
  const address = `${API}${path}${Object.keys(query).length ? `?${new URLSearchParams(query)}` : ''}`
  const send = (key) => reach(address, { method, headers: { Authorization: `Bearer ${key}`, ...(body && { 'Content-Type': 'application/json' }) }, body: body && JSON.stringify(body) })
  let key = await access()
  let reply = await send(key)
  if (reply.status === 401) {
    key = await access(key)
    reply = await send(key)
  }
  const data = await reply.json().catch(() => ({})) // Alguns comandos respondem com um texto que não diz nada.
  if (reply.ok) return data
  if (reply.status === 401) {
    await disconnect()
    throw new Error(AGAIN)
  }
  if (reply.status === 429) {
    const seconds = Number(reply.headers.get('retry-after')) || 60
    waitUntil = Date.now() + seconds * 1000
    throw new Error(`O Spotify pediu para esperar ${seconds} segundos.`)
  }
  const { reason = '', message = '' } = data.error ?? {}
  if (reply.status === 404 && (reason === 'NO_ACTIVE_DEVICE' || /device/i.test(message))) throw Object.assign(new Error('Nenhum Spotify está aberto para tocar.'), { noDevice: true })
  if (reason === 'PREMIUM_REQUIRED') throw new Error('O Spotify só aceita este controle em contas Premium.')
  if (reply.status === 403) throw new Error('O Spotify não permite esta ação agora.')
  throw new Error(`O Spotify respondeu com um erro (${reply.status}). Tente de novo.`)
}

export function readItem(data) {
  if (!data?.uri || !data.name) return null
  const artists = (data.artists ?? []).map((artist) => artist.name).filter(Boolean).join(', ')
  const owner = data.show ?? data.owner ?? {}
  const images = data.images?.length ? data.images : (data.album ?? data.show)?.images ?? []
  return {
    uri: data.uri, title: data.name, detail: artists || owner.name || owner.display_name || '',
    // Da maior para a menor. A do meio basta para uma lista.
    cover: images[Math.floor(images.length / 2)]?.url ?? '', link: data.external_urls?.spotify ?? '', duration: data.duration_ms ?? 0,
  }
}
const readItems = (rows) => (rows ?? []).map(readItem).filter(Boolean)

async function player() {
  if (!connected()) return { connected: false, playing: null }
  const now = await call('GET', '/me/player', { additional_types: 'track,episode' })
  if (!now.device) return { connected: true, playing: null }
  const item = readItem(now.item)
  if (item && liked.uri !== item.uri) {
    const { items, 0: first } = await call('GET', '/me/library/contains', { uris: item.uri })
    liked = { uri: item.uri, value: (items?.[0] ?? first) === true }
  }
  return {
    connected: true,
    playing: {
      item, playing: Boolean(now.is_playing), position: now.progress_ms ?? 0, device: now.device.name ?? '', device_id: now.device.id ?? '',
      volume: now.device.supports_volume === false ? null : now.device.volume_percent ?? null, shuffle: Boolean(now.shuffle_state), repeat: now.repeat_state ?? 'off', liked: Boolean(item) && liked.value,
    },
  }
}

const devices = async () => ((await call('GET', '/me/player/devices')).devices ?? []).filter((item) => item.id && !item.is_restricted)

async function play({ context, uris, start }) {
  const body = context ? { context_uri: context } : uris?.length ? { uris: uris.slice(0, 100) } : {}
  if (start && (context || uris?.length)) {
    body.offset = { uri: start }
    // O corte em 100 não pode deixar de fora a música escolhida.
    if (body.uris && !body.uris.includes(start)) body.uris = uris.slice(uris.indexOf(start), uris.indexOf(start) + 100)
  }
  try {
    await call('PUT', '/me/player/play', {}, body)
  } catch (error) {
    if (!error.noDevice) throw error
    // Só um celular. Uma caixa de som não deve começar a tocar de surpresa.
    const phone = (await devices()).find((item) => item.type === 'Smartphone')
    if (!phone) throw new Error('Abra o Spotify neste celular, volte aqui e toque de novo.', { cause: error })
    await call('PUT', '/me/player/play', { device_id: phone.id }, body)
  }
}

const between = (value, low, high) => Math.min(high, Math.max(low, Math.round(Number(value) || 0)))
const ACTIONS = {
  play, pause: () => call('PUT', '/me/player/pause'), next: () => call('POST', '/me/player/next'), previous: () => call('POST', '/me/player/previous'),
  seek: ({ value }) => call('PUT', '/me/player/seek', { position_ms: between(value, 0, 1e9) }),
  volume: ({ value }) => call('PUT', '/me/player/volume', { volume_percent: between(value, 0, 100) }),
  shuffle: ({ value }) => call('PUT', '/me/player/shuffle', { state: Boolean(value) }),
  queue: ({ uri }) => call('POST', '/me/player/queue', { uri }),
  move: ({ value }) => call('PUT', '/me/player', {}, { device_ids: [value] }),
  async like({ uri, value }) {
    await call(value ? 'PUT' : 'DELETE', '/me/library', { uris: uri })
    liked = { uri, value: Boolean(value) }
  },
}

async function pages(path, read) {
  const found = []
  for (let offset = 0; offset < 200; offset += 50) {
    const data = await call('GET', path, { limit: 50, offset })
    found.push(...(data.items ?? []).map((row) => row && read(row)).filter(Boolean))
    if (!data.next) break
  }
  return found
}

const LISTS = {
  devices: async () => ({ devices: (await devices()).map(({ id, name }) => ({ id, name })) }),
  playlists: async () => ({ items: await pages('/me/playlists', readItem) }),
  tracks: async (value) => ({
    items: value === 'liked' ? await pages('/me/tracks', (row) => readItem(row.track))
      : await pages(`/playlists/${encodeURIComponent(value.split(':').at(-1))}/items`, (row) => readItem(row.item ?? row.track)),
  }),
  search: async (value) => ({ items: readItems((await call('GET', '/search', { q: value.slice(0, 200), type: 'track', limit: 10 })).tracks?.items) }),
  recent: async () => ({ items: readItems((await call('GET', '/me/player/recently-played', { limit: 50 })).items?.map((row) => row.track)) }),
  top: async (value) => ({ items: readItems((await call('GET', '/me/top/tracks', { time_range: value || 'short_term', limit: 50 })).items) }),
}

export async function ask(method, path, data) {
  if (method === 'GET') return player()
  if (path === 'spotify/lista') return LISTS[data.list](data.value)
  await ACTIONS[data.action](data)
  // O Spotify demora um instante para contar a mudança.
  await new Promise((resolve) => setTimeout(resolve, DELAY))
  return player()
}
