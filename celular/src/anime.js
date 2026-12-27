// De onde vêm os episódios: YouTube, serviços oficiais e o Jellyfin da pessoa.
// As regras são as de taskfy/core/services/anime_service.py. Uma mudança lá precisa ser repetida aqui.
import * as dados from './dados.js'
import { childrenOf, completeUrl, parseXml, readJson, readText, secret, setSecret, textIn } from './internet.js'
import { ponte } from './ponte.js'

const SERVICES = {
  'crunchyroll.com': 'Crunchyroll', 'netflix.com': 'Netflix', 'primevideo.com': 'Prime Video', 'disneyplus.com': 'Disney+', 'hbomax.com': 'HBO Max',
  'max.com': 'HBO Max', 'globoplay.globo.com': 'Globoplay', 'pluto.tv': 'Pluto TV', 'play.mercadolivre.com.br': 'Mercado Play',
}
const NAME = /^(?:[a-z]{2,}(?:-[a-z0-9]+)*|[a-z0-9]+(?:-[a-z0-9]+)+)$/i
const belongs = (host, site) => host === site || host.endsWith(`.${site}`)

/** Reconhece um link colado. Só sites oficiais são aceitos. */
export function classify(url) {
  let parts
  try { parts = new URL(url) } catch { return { kind: 'other' } }
  if (!/^https?:$/.test(parts.protocol)) return { kind: 'other' }
  const host = parts.hostname.replace(/^www\./, '')
  if (belongs(host, 'youtube.com') || belongs(host, 'youtu.be')) return youtube(host, parts)
  const site = Object.keys(SERVICES).find((item) => belongs(host, item))
  return site ? { kind: 'service', value: SERVICES[site], title: titleIn(parts.pathname) || SERVICES[site] } : { kind: 'other' }
}

function youtube(host, { pathname, searchParams }) {
  const list = searchParams.get('list') ?? ''
  // Listas RD e parecidas são feitas pelo YouTube para cada pessoa e não podem ser lidas.
  if (/^(?:PL|UU|OL|FL)[\w-]+$/.test(list)) return { kind: 'playlist', value: list }
  const channel = /^\/channel\/(UC[\w-]{22})/.exec(pathname)?.[1]
  if (channel) return { kind: 'channel', value: channel }
  const video = host === 'youtu.be' ? pathname.replaceAll('/', '') : (/^\/(?:embed|shorts|live)\/([\w-]{11})/.exec(pathname)?.[1] ?? searchParams.get('v') ?? '')
  return /^[\w-]{11}$/.test(video) ? { kind: 'video', value: video } : { kind: 'youtube' }
}

function titleIn(path) {
  let last = path.replace(/\/+$/, '').split('/').pop()
  try { last = decodeURIComponent(last) } catch { /* Fica como veio. */ }
  if (last.length < 4 || !last.includes('-') || !NAME.test(last) || ['on-demand', 'live-tv'].includes(last.toLowerCase())) return ''
  const words = last.replaceAll('-', ' ').toLowerCase()
  return words[0].toUpperCase() + words.slice(1)
}

// Gravar

export const seriesUid = (url) => dados.uidOf('anime', '', url)
export const episodesOf = (uid) => dados.list('episode').filter((item) => item.series_id === uid).sort((a, b) => a.number - b.number)

async function create(title, kind, url, cover_url, episodes) {
  const uid = await seriesUid(url)
  if (dados.find(uid)) throw new Error('Isto já está na sua lista.')
  await dados.save(uid, 'anime', { title: (title.trim() || 'Sem título').slice(0, 200), kind, url, cover_url })
  await saveEpisodes(uid, episodes, false)
  return uid
}

async function saveEpisodes(series, found, removeMissing) {
  const changes = []
  const kept = new Set()
  for (const [number, title, address] of found) {
    const uid = await dados.uidOf('episode', series, address)
    kept.add(uid)
    const before = dados.find(uid)
    if (!before) changes.push([uid, 'episode', { series_id: series, number, title, address, watched_at: null, position_ms: 0 }])
    else if (before.number !== number || before.title !== title) changes.push([uid, 'episode', { number, title }])
  }
  if (changes.length) await dados.saveAll(changes)
  const gone = removeMissing ? episodesOf(series).filter((item) => !kept.has(item.uid)).map((item) => item.uid) : []
  if (gone.length) await dados.erase(...gone)
}

/** Adiciona o que um link colado mostra. Devolve as séries novas. */
export async function add(address, username = '', password = '') {
  const url = completeUrl(address)
  const link = classify(url)
  if (link.kind === 'service') return [await create(link.title, 'service', url, '', [[1, 'Episódio 1', `${url}#1`]])]
  if (link.kind === 'youtube') throw new Error('Cole o link de uma playlist ou de um vídeo do YouTube.')
  if (link.kind !== 'other') {
    const key = `youtube:${link.kind}:${link.value}`
    if (dados.find(await seriesUid(key))) throw new Error('Isto já está na sua lista.')
    const { title, videos } = await readYoutube(link.kind, link.value)
    if (!videos.length) throw new Error('Não há vídeos públicos neste link.')
    return [await create(title, 'youtube', key, `https://i.ytimg.com/vi/${videos[0].id}/mqdefault.jpg`, numbered(videos))]
  }
  if (username.trim()) return addServer(url, username.trim(), password)
  throw new Error('O Taskfy não aceita este site. Ele abre playlists e vídeos do YouTube, serviços oficiais como Crunchyroll, Netflix e Pluto TV e o seu servidor Jellyfin. Se este endereço é o do seu Jellyfin, preencha também o usuário.')
}

export async function remove(series) {
  await dados.erase(...episodesOf(series.uid).map((item) => item.uid), series.uid)
  const server = series.url.split('#')[0]
  if (series.kind === 'jellyfin' && !dados.list('anime').some((item) => item.url.startsWith(`${server}#`))) await setSecret(`jellyfin:${server}`, null)
}

/** Procura episódios novos na origem. */
export async function refresh(series) {
  if (series.kind === 'youtube') {
    const [, kind, value] = series.url.split(':')
    // A lista pública tem só uma parte da playlist, então o que saiu dela continua aqui.
    if (kind !== 'video') await saveEpisodes(series.uid, numbered((await readYoutube(kind, value)).videos), false)
  } else if (series.kind === 'jellyfin') {
    const [server, id] = series.url.split('#')
    const found = await jellyfin(server, `/Shows/${encodeURIComponent(id)}/Episodes?userId=${encodeURIComponent(session(server).user_id)}`)
    const episodes = found.map((item, index) => {
      const place = item.ParentIndexNumber != null && item.IndexNumber != null ? `T${item.ParentIndexNumber} E${item.IndexNumber} · ` : ''
      return [index + 1, `${place}${item.Name}`, String(item.Id)]
    })
    if (episodes.length) await saveEpisodes(series.uid, episodes, true)
  }
}

/** Os serviços oficiais não contam quantos episódios há, então a pessoa conta. */
export async function setEpisodeCount(series, total) {
  if (!Number.isInteger(total) || total < 1 || total > 2000) throw new Error('Informe um número de 1 a 2000.')
  await saveEpisodes(series.uid, Array.from({ length: total }, (_, index) => [index + 1, `Episódio ${index + 1}`, `${series.url}#${index + 1}`]), true)
}

/** Onde o episódio abre fora do Taskfy, ou null quando ele toca aqui dentro. */
export function outside(series, episode) {
  if (series.kind === 'service') return /^https?:\/\//.test(series.url) ? series.url : null
  if (series.kind !== 'youtube' || !/^[\w-]{11}$/.test(episode.address)) return null
  // Dentro da playlist, o YouTube passa sozinho para o próximo episódio.
  const list = /^youtube:playlist:([\w-]+)$/.exec(series.url)?.[1]
  return `https://www.youtube.com/watch?v=${episode.address}${list ? `&list=${list}` : ''}`
}

const WATCHED_AT = 0.9 // O fim de um episódio são os créditos.

export const mark = (uid, watched) => dados.save(uid, 'episode', { watched_at: watched ? dados.utcNow() : null, position_ms: 0 })

/** Guarda onde o vídeo parou. */
export async function savePosition(uid, seconds, duration) {
  if (!dados.find(uid)) return
  if (duration > 0 && seconds >= duration * WATCHED_AT) {
    if (!dados.find(uid).watched_at) await mark(uid, true)
  } else if (Math.abs((dados.find(uid).position_ms ?? 0) - seconds * 1000) > 1000) await dados.save(uid, 'episode', { position_ms: Math.round(seconds * 1000) })
}

// YouTube: as listas públicas. Os vídeos tocam no próprio YouTube.

const FEED = 'https://www.youtube.com/feeds/videos.xml'
const NUMBERED = /^(.*?)[\s|:–-]*(?<![\p{L}\d_])(?:EP|EPIS[ÓO]DIO|EPISODE)(?![\p{L}\d_])[\s.#:]*(\d{1,4})(?![\p{L}\d_])/iu
const nameOf = (title) => NUMBERED.exec(title)?.[1].trim().toLowerCase() ?? ''
const numberOf = (title) => Number(NUMBERED.exec(title)?.[2] ?? 0)

export function numbered(videos) {
  const byTitle = videos.length > 0 && videos.every((video) => numberOf(video.title))
  return videos.map((video, index) => [byTitle ? numberOf(video.title) : index + 1, video.title, video.id])
}

async function readFeed(query) {
  const root = parseXml((await readText(`${FEED}?${query}`)).text)
  if (!root) throw new Error('O YouTube não entregou a lista de vídeos. Tente de novo mais tarde.')
  const channel = textIn(root, 'channelId')
  return {
    title: textIn(root, 'title'), channel: channel && !channel.startsWith('UC') ? `UC${channel}` : channel,
    videos: childrenOf(root, 'entry').map((item) => ({ id: textIn(item, 'videoId'), title: textIn(item, 'title') })).filter((video) => video.id),
  }
}

async function readYoutube(kind, value) {
  if (kind === 'video') {
    const about = await readJson(`https://www.youtube.com/oembed?format=json&url=${encodeURIComponent(`https://www.youtube.com/watch?v=${value}`)}`)
    if (!about?.title) throw new Error('O YouTube não informou o nome deste vídeo.')
    return { title: about.title, videos: [{ id: value, title: about.title }] }
  }
  const { title, channel, videos } = await readFeed(`${kind}_id=${encodeURIComponent(value)}`)
  if (kind === 'channel') return { title, videos: videos.reverse() }
  const names = new Set(videos.map((video) => nameOf(video.title)))
  // A lista tem só os 15 primeiros. Os vídeos recentes da mesma série no canal entram também.
  if (videos.length >= 15 && channel && names.size === 1 && !names.has('')) {
    const recent = await readFeed(`channel_id=${encodeURIComponent(channel)}`).catch(() => ({ videos: [] }))
    const known = new Set(videos.map((video) => video.id))
    videos.push(...recent.videos.filter((video) => names.has(nameOf(video.title)) && !known.has(video.id)))
  }
  return { title, videos }
}

// Jellyfin

function session(server) {
  const saved = secret(`jellyfin:${server}`)
  if (!saved) throw Object.assign(new Error('Entre no servidor Jellyfin também neste celular, ou receba as contas do computador em Mais, na sua conta.'), { server })
  return saved
}

const header = (token) => `MediaBrowser Client="Taskfy", Device="Celular", DeviceId="${dados.get('device')}", Version="0.2.0"${token ? `, Token="${token}"` : ''}`

async function jellyfin(server, path) {
  const answer = await readJson(`${server}${path}`, { authorization: header(session(server).token) })
  return (answer?.Items ?? []).filter((item) => item.Id && item.Name)
}

export async function signIn(server, username, password) {
  const answer = await readJson(`${server}/Users/AuthenticateByName`, { authorization: header(), body: JSON.stringify({ Username: username, Pw: password }) })
  if (!answer?.User?.Id || !answer.AccessToken) throw new Error('Este endereço não respondeu como um servidor Jellyfin.')
  await setSecret(`jellyfin:${server}`, { user_id: String(answer.User.Id), token: String(answer.AccessToken) })
}

async function addServer(address, username, password) {
  const { origin, pathname } = new URL(address)
  // O endereço do navegador termina em /web/ e pode ter uma página depois.
  const server = `${origin}${pathname.split('/web')[0].replace(/\/+$/, '')}`
  await signIn(server, username, password)
  const found = await jellyfin(server, `/Items?userId=${encodeURIComponent(session(server).user_id)}&includeItemTypes=Series,Movie&recursive=true&sortBy=SortName&limit=500`)
  if (!found.length) throw new Error('Este servidor não tem séries nem filmes para este usuário.')
  const added = []
  for (const item of found) {
    const url = `${server}#${item.Id}`
    if (dados.find(await seriesUid(url))) continue
    added.push(await create(item.Name, 'jellyfin', url, `${server}/Items/${encodeURIComponent(item.Id)}/Images/Primary?fillWidth=240`, item.Type === 'Movie' ? [[1, item.Name, String(item.Id)]] : []))
  }
  return added
}

export function streamOf(series, episode) {
  const server = series.url.split('#')[0]
  // Só o começo do endereço é público: a senha vai no cabeçalho, não no endereço.
  return ponte.webUrl({ url: `${server}/Videos/${encodeURIComponent(episode.address)}/stream?static=true`, authorization: header(session(server).token), video: true })
}
