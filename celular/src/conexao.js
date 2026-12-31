// A conta: o grupo de aparelhos. O protocolo está em docs/conexao-entre-aparelhos.md.
import * as dados from './dados.js'
import * as ligacao from './ligacao.js'
import { byNumber } from './ordem.js'
import { ponte } from './ponte.js'

const ID = /^[0-9a-f]{32}$/
const SHA = /^[0-9a-f]{64}$/
const online = new Map()
const listeners = new Set()
let running = null
let again = false

/** Chamadas com cada computador que acabou de sincronizar. */
export const afterSync = new Set()
export const onStatus = (listener) => listeners.add(listener)
/** `files`: os arquivos deste celular mudaram. */
const tell = (files = false) => listeners.forEach((listener) => listener(files))

export const changed = () => tell()

export const peers = () => dados.get('peers', [])
export const isOnline = (id) => Date.now() - (online.get(id) ?? 0) < 90_000
/** O que as telas mostram sobre os aparelhos. */
export const summary = () => JSON.stringify([peers().map((peer) => [peer.id, peer.name, peer.problem, peer.library, isOnline(peer.id)]), takenOut().map((item) => item.at), dados.get('accounts'), dados.get('perfil')])
export const syncing = () => Boolean(running)
export const deviceName = () => dados.get('name', 'Meu celular')

async function savePeers(list) {
  await dados.set('peers', list)
  // A parte que trabalha com o aplicativo fechado usa os mesmos computadores.
  ligacao.tell().catch(() => {})
}
const savePeer = (id, changes) => savePeers(peers().map((peer) => (peer.id === id ? { ...peer, ...changes } : peer)))
const aboutMe = () => ({ name: deviceName(), kind: 'phone', port: 0, addresses: [] })

function cleanAbout(about, address) {
  const addresses = [address, ...(Array.isArray(about?.addresses) ? about.addresses : [])]
  return {
    name: String(about?.name ?? '').trim().slice(0, 60) || 'Aparelho',
    kind: about?.kind === 'phone' ? 'phone' : 'computer',
    port: Number.isInteger(about?.port) && about.port > 0 && about.port < 65536 ? about.port : 0,
    addresses: [...new Set(addresses.filter((item) => /^[0-9a-zA-Z.:-]{1,253}$/.test(item ?? '')))].slice(0, 8),
  }
}

// Entrar no grupo

export const cleanCode = (text) => text.toUpperCase().replace(/[^2-9A-HJ-NP-Z]/g, '')

export function readInvitation(text) {
  if (!/^taskfy:\/\/parear\?/.test(text)) throw new Error('Este QR code não é do Taskfy.')
  const values = new URLSearchParams(text.split('?')[1])
  return { addresses: (values.get('h') ?? '').split(',').filter(Boolean), port: Number(values.get('p')), code: values.get('c') ?? '' }
}

async function proof(code, side, server, client, id, nonce) {
  const bytes = new TextEncoder()
  const key = await crypto.subtle.importKey('raw', bytes.encode(code), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
  const text = ['taskfy-pair-1', side, server, client, id, nonce].join('|')
  const signature = new Uint8Array(await crypto.subtle.sign('HMAC', key, bytes.encode(text)))
  return [...signature].map((byte) => byte.toString(16).padStart(2, '0')).join('')
}

export async function join({ addresses, port, code }) {
  code = cleanCode(code)
  if (code.length !== 12) throw new Error('O código tem 12 letras e números.')
  // Todos ao mesmo tempo: um computador pode ter endereços que só existem dentro dele, e cada um demora a desistir.
  const { address, server } = await Promise.any(addresses.map(async (candidate) => ({
    address: candidate, server: (await ponte.see({ address: candidate, port })).fingerprint,
  }))).catch(() => {
    throw new Error('Não encontrei o computador. Confira se os dois estão na mesma rede, se a conexão está ligada nele e se o firewall do Windows deixou o Taskfy passar.')
  })
  const [id, certificate, nonce] = [dados.get('device'), dados.get('certificate'), dados.hex(16)]
  const body = {
    id, fingerprint: certificate, nonce, me: aboutMe(),
    proof: await proof(code, 'client', server, certificate, id, nonce),
  }
  const reply = await ponte.request({
    address, port, fingerprint: server, method: 'POST', path: '/pair',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  const answer = parseReply(reply)
  // O certificado visto entra na prova. Quem estivesse no meio da conexão seria descoberto aqui.
  if (answer.proof !== (await proof(code, 'server', server, certificate, id, nonce)) || !ID.test(answer.id)) {
    throw new Error('O outro aparelho não provou que conhece o código. Nada foi conectado.')
  }
  return admit(answer, server, address, port)
}

async function admit(answer, server, address, port) {
  if (!ID.test(answer.id)) throw new Error('O outro aparelho enviou dados inválidos.')
  const before = peers().find((item) => item.id === answer.id)
  if (before && before.fingerprint !== server) throw new Error(`${before.name} já está na lista com outra identidade. Desconecte-o e conecte de novo.`)
  const peer = {
    id: answer.id, fingerprint: server, tokens: [String(answer.token)], pairedAt: new Date().toISOString(),
    met: {}, via: '', epoch: '', received: 0, sent: 0, library: '', ...cleanAbout({ ...answer.me, port }, address),
  }
  const { [peer.id]: _left, ...left } = dados.get('left', {})
  await dados.set('left', left)
  await keepOut(peer.id)
  await savePeers([...peers().filter((item) => item.id !== peer.id), peer])
  online.set(peer.id, Date.now())
  sync()
  return peer
}

async function sha256(text) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, '0')).join('')
}

/**
 * Entra sem código: o computador pergunta à pessoa se permite. `show` recebe o número que também aparece lá.
 * O valor deste celular só é mostrado depois do valor do computador. Quem estivesse no meio da conexão teria
 * de escolher antes de ver, e os números das duas telas seriam diferentes. Veja taskfy/link/knock.py.
 * Nada é aceito antes de `agreed()`: quem atendeu neste endereço poderia dar a permissão a si mesmo, então a pessoa
 * também confirma aqui que os números são iguais.
 */
export async function askToJoin({ address, port }, show, signal, agreed) {
  const server = (await ponte.see({ address, port })).fingerprint
  const [id, certificate, nonce] = [dados.get('device'), dados.get('certificate'), dados.hex(16)]
  const send = async (path, data) => parseReply(await ponte.request({
    address, port, fingerprint: server, method: 'POST', path, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }))
  const { ticket, nonce: theirs } = await send('/pair/ask', { id, fingerprint: certificate, commitment: await sha256(nonce), me: aboutMe() })
  await send('/pair/show', { ticket, nonce })
  const digest = await sha256(['taskfy-knock-1', server, certificate, id, nonce, theirs].join('|'))
  show(String(BigInt(`0x${digest}`) % 1_000_000n).padStart(6, '0'))
  let answer = null
  while (!signal.aborted) {
    await new Promise((resolve) => setTimeout(resolve, answer ? 200 : 1000))
    if (signal.aborted) return null
    if (!answer) {
      const found = await send('/pair/wait', { ticket })
      if (found.token) answer = found
    }
    if (answer && agreed() && !signal.aborted) return admit(answer, server, address, port)
  }
  return null
}

function parseReply({ status, body }) {
  let answer
  try { answer = JSON.parse(body) } catch { answer = null }
  if (status >= 400 || !answer || typeof answer !== 'object') {
    const error = new Error(answer?.error ?? 'O outro aparelho enviou uma resposta inválida.')
    error.status = status
    throw error
  }
  return answer
}

/** `moment`: quando ele saiu, se outro aparelho contou. Uma apresentação mais antiga que isso não o traz de volta. */
export async function forget(id, moment = new Date().toISOString()) {
  const gone = peers().find((peer) => peer.id === id)
  await dados.set('left', { ...dados.get('left', {}), [id]: moment })
  // Ele também conhece as senhas que deu aos outros.
  await savePeers(peers().filter((peer) => peer.id !== id).map((peer) => {
    const { [id]: _given, ...met } = peer.met ?? {}
    return { ...peer, met }
  }))
  online.delete(id)
  ponte.screenState().then((state) => state.on && state.fingerprint === gone?.fingerprint && ponte.hideScreen()).catch(() => {})
  const files = { ...dados.get('files', {}) }
  delete files[id]
  await dados.set('files', files)
  tell()
}

/** Os que estão aqui só porque este os apresentou. */
export const broughtBy = (id) => peers().filter((peer) => peer.via === id)

const KEEP_OUT = 30 * 24 * 60 * 60 * 1000
/**
 * Os que outro computador removeu, do mais novo ao mais antigo. Eles já não valem aqui, e a pessoa decide se voltam:
 * um aparelho em mãos erradas poderia remover todos os outros. Igual a taken_out em taskfy/link/service.py.
 */
export const takenOut = () => Object.values(dados.get('takenOut', {})).filter((item) => Date.now() - Date.parse(item.at) < KEEP_OUT)
  .sort((a, b) => (a.at < b.at ? 1 : -1))

/** A pessoa concorda com a remoção. */
export async function keepOut(id) {
  const { [id]: gone, ...rest } = dados.get('takenOut', {})
  if (!gone) return
  await dados.set('takenOut', rest)
  tell()
}

async function takeOut(peer, teller, moment) {
  const { [teller]: _given, ...met } = peer.met ?? {} // Quem removeu conhece a senha que deu.
  const by = peers().find((item) => item.id === teller)?.name ?? 'outro aparelho'
  const all = Object.entries({ ...dados.get('takenOut', {}), [peer.id]: { peer: { ...peer, met }, by, at: new Date().toISOString() } })
  await dados.set('takenOut', Object.fromEntries(all.sort((a, b) => (a[1].at < b[1].at ? 1 : -1)).slice(0, 20)))
  await forget(peer.id, moment)
}

export async function bringBack(id) {
  const gone = dados.get('takenOut', {})[id]
  if (!gone || peers().some((peer) => peer.id === id)) throw new Error('Este aparelho não está mais na lista. Conecte de novo.')
  const { [id]: moment, ...left } = dados.get('left', {})
  await dados.set('left', left)
  // Depois da remoção, para não valer a de quem ainda a repete.
  const pairedAt = new Date(Math.max(Date.now(), (Date.parse(moment) || 0) + 1000)).toISOString()
  await savePeers([...peers(), { ...gone.peer, pairedAt, epoch: '', received: 0, sent: 0, library: '', problem: '' }])
  await keepOut(id)
  tell()
  sync()
}

/** O endereço do Tailscale, que funciona em qualquer rede: de 100.64.0.0 a 100.127.255.255. */
export const awayAddress = (peer) => peer.addresses.find((item) => /^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+$/.test(item))

// Pedidos

const credentials = (token) => ({
  'X-Taskfy-Device': dados.get('device'), Authorization: `Bearer ${token}`, 'Content-Type': 'application/json',
})

/** Dos endereços dados, o primeiro que responder com a identidade certa. */
const alive = (peer, addresses) =>
  Promise.any(addresses.map(async (address) => {
    const { fingerprint } = await ponte.see({ address, port: peer.port })
    if (fingerprint !== peer.fingerprint) throw new Error('outro aparelho')
    return [address]
  })).catch(() => [])

const PRIVATE = 'p1.'
const isPrivate = (token) => token.startsWith(PRIVATE)
/** As senhas que os dois combinaram e as que vieram de quem os apresentou. */
export const tokensOf = (peer) => [...peer.tokens, ...Object.values(peer.met ?? {})]

/** Troca a senha que outra pessoa pode conhecer por uma que só os dois conhecem, como em taskfy/link/service.py. */
async function makePrivate(id) {
  let peer = peers().find((item) => item.id === id)
  if (!peer || tokensOf(peer).every(isPrivate)) return
  const fresh = peer.tokens.find(isPrivate) ?? PRIVATE + btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32)))).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')
  // Ela é guardada antes de ser enviada, para o caso de só a resposta se perder.
  if (!peer.tokens.includes(fresh)) await savePeer(id, { tokens: [...peer.tokens, fresh].slice(-5) })
  try {
    await ask(id, 'POST', '/token', { token: fresh })
  } catch (error) {
    if (error.status === 404) return // O Taskfy de lá é antigo.
    throw error
  }
  peer = peers().find((item) => item.id === id)
  if (peer) await savePeer(id, { tokens: peer.tokens.filter(isPrivate), met: {} })
}

/** Procura um endereço em que o aparelho responda e uma senha que ele aceite. */
async function attempt(id, send) {
  const peer = peers().find((item) => item.id === id)
  if (!peer) throw new Error('Este aparelho não está conectado à sua conta.')
  let refused = null
  const known = (address) => ({ address, port: peer.port })
  let places = peer.addresses.slice(0, 1).map(known)
  // O último endereço que funcionou, depois os outros que ele já informou e, por fim, quem responder na rede.
  for (let round = 0; round < 3; round += 1) {
    for (const { address, port } of places) {
      for (const token of tokensOf(peer)) {
        try {
          const target = { address, port, fingerprint: peer.fingerprint, headers: credentials(token) }
          const result = await send(target)
          online.set(id, Date.now())
          if (address !== peer.addresses[0] || port !== peer.port) {
            const others = peer.addresses.filter((item) => item !== address)
            await savePeer(id, { addresses: [address, ...others].slice(0, 8), port })
          }
          return result
        } catch (error) {
          if (error.status === 401) refused = error
          else if (error.status) throw error
          else break
        }
      }
    }
    if (refused || round === 2) break
    if (round === 0) {
      places = (await alive(peer, peer.addresses.slice(1))).map(known)
      continue
    }
    // Qualquer um na rede pode responder com o número dele. A impressão digital diz qual resposta vale.
    places = (await ponte.find().catch(() => [])).filter((item) => item.id === id)
    if (!places.length) break
  }
  if (refused) throw refused
  online.delete(id)
  throw new Error(`${peer.name} está desligado ou fora de alcance.`)
}

// O agente deste celular atende como se fosse um aparelho, e as telas dele não mudam.
const HERE = 'aqui'

export const ask = async (id, method, path, data) =>
  id === HERE ? (await import('./agente/aqui.js')).ask(method, path, data) : attempt(id, async (target) =>
    parseReply(await ponte.request({ ...target, method, path, body: data === undefined ? undefined : JSON.stringify(data) })))

/**
 * Um caminho para muitos pedidos seguidos ao mesmo aparelho. O primeiro, `path`, acha o endereço e a senha.
 * `get` devolve bytes sem passar por texto. `post` nunca se repete sozinho.
 */
export const direct = (id, path, first = {}) => attempt(id, async (target) => {
  const post = async (where, data) => parseReply(await ponte.request({ ...target, method: 'POST', path: where, body: JSON.stringify(data) }))
  const answer = await post(path, first)
  const url = await ponte.directUrl(target)
  return {
    answer, post,
    async get(where) {
      const reply = await (await fetch(`${url}?p=${encodeURIComponent(where)}`, { cache: 'no-store' })).arrayBuffer()
      // Os dois primeiros bytes são o número da resposta do outro aparelho.
      const status = new DataView(reply).getUint16(0)
      const body = reply.slice(2)
      if (status >= 400) parseReply({ status, body: new TextDecoder().decode(body) })
      online.set(id, Date.now())
      return body
    },
  }
})

/** O computador passa a ver a tela deste celular, até alguém parar. Devolve se a pessoa deixou. */
export async function showScreen(id) {
  // Primeiro acha o endereço, para o Android perguntar uma vez só.
  const target = await attempt(id, async (found) => {
    parseReply(await ponte.request({ ...found, method: 'GET', path: '/controle' }))
    return found
  })
  return (await ponte.showScreen({ ...target, name: peers().find((peer) => peer.id === id)?.name })).on
}

// Sincronizar

export function sync() {
  if (running) {
    again = true
    return running
  }
  running = (async () => {
    tell()
    do {
      again = false
      for (const peer of peers().filter((item) => item.port)) {
        try {
          await syncWith(peer.id)
          await savePeer(peer.id, { problem: '' })
        } catch (error) {
          await savePeer(peer.id, { problem: error.message })
        }
      }
    } while (again)
  })().finally(() => {
    running = null
    tell()
  })
  return running
}

const SYNC_AT_MOST = 120_000 // Com cada um, para um aparelho lento não segurar os outros.

async function syncWith(id) {
  const files = await ownFiles()
  const version = files.map((file) => file.sha256).sort().join('').slice(0, 4000) + files.length
  let answer
  const until = Date.now() + SYNC_AT_MOST
  for (;;) {
    if (Date.now() > until) {
      again = true // O resto vai na próxima volta, depois dos outros aparelhos.
      return
    }
    const peer = peers().find((item) => item.id === id)
    if (!peer) return
    const changes = await dados.changesSince(peer.sent)
    answer = await ask(id, 'POST', '/sync', {
      me: aboutMe(), epoch: peer.epoch, since: peer.received, records: changes.records, removed: {}, library: version,
    })
    // Ele pode ter sido desconectado enquanto a resposta vinha.
    if (peers().find((item) => item.id === id)?.pairedAt !== peer.pairedAt) return
    if (answer.epoch !== peer.epoch) {
      await savePeer(id, { epoch: answer.epoch, received: 0, sent: 0 })
      if (peer.sent || peer.received) continue
    }
    await dados.apply(answer.records)
    const known = peers().find((item) => item.id === id)
    if (!known) return
    // Os endereços novos vêm antes dos antigos, para os que já não valem saírem da lista.
    await savePeer(id, {
      sent: changes.position, received: answer.position, lastSeen: new Date().toISOString(),
      ...cleanAbout({ ...answer.me, addresses: [...(answer.me?.addresses ?? []), ...known.addresses.slice(1)] }, known.addresses[0]),
      kind: known.kind,
    })
    await takeNews(id, answer)
    if (!changes.more && !answer.more) break
  }
  await makePrivate(id)
  for (const work of afterSync) await work(id)
  if (!answer.library_known) await ask(id, 'POST', '/library', { files, version })
  if (peers().find((item) => item.id === id)?.library !== answer.library) {
    const { files: theirs } = await ask(id, 'GET', '/library')
    await dados.set('files', { ...dados.get('files', {}), [id]: theirs })
    await savePeer(id, { library: answer.library })
  }
}

/** Um momento contado por outro aparelho. Um que ainda não chegou venceria toda remoção feita depois, então não vale. */
const past = (moment) => {
  const time = Date.parse(moment)
  return time <= Date.now() + 24 * 60 * 60 * 1000 ? time : NaN
}

/** Aparelhos que saíram do grupo e os que entraram por outro computador. */
async function takeNews(teller, answer) {
  for (const [id, moment] of Object.entries(answer.removed ?? {})) {
    const peer = peers().find((item) => item.id === id)
    if (peer && id !== teller && Date.parse(peer.pairedAt) <= past(moment)) await takeOut(peer, teller, moment)
  }
  for (const item of (answer.introductions ?? []).slice(0, 50)) {
    if (!peers().some((peer) => peer.id === teller)) return
    if (!ID.test(item.id) || !SHA.test(item.fingerprint) || item.id === dados.get('device') || item.id === teller) continue
    const paired = past(item.paired_at)
    const left = Math.max(past(answer.removed?.[item.id]) || 0, Date.parse(dados.get('left', {})[item.id]) || 0)
    const token = String(item.token)
    if (!(paired > left) || token.length < 40 || token.length > 200 || isPrivate(token)) continue
    const known = peers().find((peer) => peer.id === item.id)
    if (known) {
      // Uma senha para cada um que apresenta, e nenhuma depois que os dois já têm a deles.
      if (known.fingerprint === item.fingerprint && !known.tokens.some(isPrivate) && known.met?.[teller] !== token) {
        await savePeer(item.id, { met: { ...known.met, [teller]: token } })
      }
      continue
    }
    const about = cleanAbout(item.me, null)
    if (!about.port) continue
    await savePeers([...peers(), {
      id: item.id, fingerprint: item.fingerprint, tokens: [], met: { [teller]: token }, via: teller,
      pairedAt: new Date(Math.min(paired, Date.now())).toISOString(), epoch: '', received: 0, sent: 0, library: '', ...about,
    }])
    await keepOut(item.id)
    again = true
  }
}

// Arquivos

export function filesChanged() {
  tell(true)
  sync()
}

async function ownFiles() {
  return (await ponte.downloads()).map((file) => ({
    ...file, file_id: file.sha256.slice(0, 32), folder: 'Baixados',
  }))
}

/** Um item por conteúdo, com os aparelhos que têm uma cópia. */
export async function library() {
  const items = new Map()
  const add = (device, file) => {
    const item = items.get(file.sha256) ?? { ...file, copies: [] }
    item.copies.push({ device, id: file.file_id })
    items.set(file.sha256, item)
  }
  for (const file of await ownFiles()) add('here', file)
  for (const [device, files] of Object.entries(dados.get('files', {}))) {
    if (peers().some((peer) => peer.id === device)) files.forEach((file) => add(device, file))
  }
  return [...items.values()].sort((a, b) => byNumber(a.title, b.title))
}

export const isHere = (item) => item.copies.some((copy) => copy.device === 'here')
export const reachable = (item) => isHere(item) || item.copies.some((copy) => isOnline(copy.device))

export function places(item) {
  const names = new Map(peers().map((peer) => [peer.id, peer.name]))
  return [...new Set(item.copies.map((copy) => (copy.device === 'here' ? 'Este celular' : names.get(copy.device))))]
}

async function fromAnyone(item, action) {
  const copies = item.copies.filter((copy) => copy.device !== 'here')
  copies.sort((a, b) => isOnline(b.device) - isOnline(a.device))
  let problem = new Error('Nenhum aparelho tem mais este arquivo.')
  for (const copy of copies) {
    try {
      // Um pedido pequeno confirma o endereço e a senha antes de abrir o arquivo.
      return await attempt(copy.device, async (target) => {
        const check = await ponte.request({
          ...target, method: 'GET', path: `/files/${copy.id}`, headers: { ...target.headers, Range: 'bytes=0-0' },
        })
        if (check.status >= 400) parseReply(check)
        return action({ ...target, method: 'GET', path: `/files/${copy.id}` })
      })
    } catch (error) { problem = error }
  }
  throw problem
}

/** Endereço para abrir o arquivo: a cópia daqui ou, sem baixar, a do outro aparelho. */
export const urlOf = (item) =>
  isHere(item) ? ponte.localUrl(item.sha256) : fromAnyone(item, (target) => ponte.streamUrl({ ...target, name: item.name, size: item.size }))

export async function download(item) {
  const { sha256, name, size, kind, title } = item
  await fromAnyone(item, (target) => ponte.download({ ...target, sha256, name, size, kind, title }))
  filesChanged()
}

/** Manda a um computador um arquivo que está neste celular. */
export async function send(item, id) {
  // Um pedido pequeno confirma o endereço e a senha, e um envio que falha no meio não recomeça sozinho.
  let ready
  await attempt(id, async (target) => {
    parseReply(await ponte.request({ ...target, method: 'GET', path: '/library' }))
    ready = target
  })
  await ponte.send({ ...ready, sha256: item.sha256, name: item.name })
  sync()
}

export async function removeDownload(item) {
  await ponte.remove(item.sha256)
  filesChanged()
}
