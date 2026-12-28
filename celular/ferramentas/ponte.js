// Faz no computador, durante o desenvolvimento, o que o plugin nativo faz no Android:
// conexões TLS conferidas pela impressão digital, arquivos baixados e endereço local de leitura.
import { createHash, randomBytes } from 'node:crypto'
import dgram from 'node:dgram'
import fs from 'node:fs'
import https from 'node:https'
import path from 'node:path'

const streams = new Map()

function connect({ address, port, fingerprint, method = 'GET', path: where = '/', headers = {}, body }) {
  return new Promise((resolve, reject) => {
    const request = https.request({
      host: address, port, method, path: where, headers, rejectUnauthorized: false, agent: false, timeout: 15000,
    })
    request.on('socket', (socket) => {
      socket.once('secureConnect', () => {
        const seen = createHash('sha256').update(socket.getPeerCertificate(true).raw).digest('hex')
        if (!fingerprint || seen !== fingerprint) {
          request.destroy()
          return fingerprint ? reject(new Error('Outro aparelho respondeu neste endereço.')) : resolve({ seen })
        }
        // Só depois de conferir o certificado o pedido é enviado.
        request.end(body)
      })
    })
    request.on('timeout', () => request.destroy(new Error('O outro aparelho não respondeu.')))
    request.on('response', resolve)
    request.on('error', () => reject(new Error('O outro aparelho não respondeu.')))
  })
}

async function text(stream) {
  const parts = []
  for await (const part of stream) parts.push(part)
  return Buffer.concat(parts)
}

/** Um site ou servidor que a pessoa adicionou. A senha vai só ao servidor dela, e o fetch a tira em um desvio. */
async function openSite({ url, login, authorization, body }, range) {
  if (!/^https?:\/\/[^/]/.test(url)) throw new Error('O endereço precisa começar com http:// ou https://.')
  const headers = { 'User-Agent': 'Taskfy/celular' }
  if (login && new URL(login.url).origin === new URL(url).origin) headers.Authorization = `Basic ${Buffer.from(`${login.username}:${login.password}`).toString('base64')}`
  if (authorization) headers.Authorization = authorization
  if (body) headers['Content-Type'] = 'application/json'
  if (range) headers.Range = range
  const reply = await fetch(url, { method: body ? 'POST' : 'GET', headers, body, signal: AbortSignal.timeout(60_000) }).catch(() => {
    throw new Error('Não foi possível conectar ao site. Confira o endereço e a internet.')
  })
  if (reply.ok) return reply
  if ([401, 403].includes(reply.status)) throw new Error('O site recusou o acesso. Confira o usuário e a senha.')
  throw new Error(reply.status === 404 ? 'O site não encontrou esta página.' : `O site respondeu com um erro (${reply.status}).`)
}

export function ponte({ folder = '.ponte', discoveryPort = 47811 } = {}) {
  let linked = {}
  let widgets = {}
  let reminders = { on: false, items: [], fires: [] }
  const safe = (sha256) => {
    if (!/^[0-9a-f]{64}$/.test(sha256)) throw new Error('Arquivo inválido.')
    return path.join(folder, sha256)
  }
  const index = () => {
    try { return JSON.parse(fs.readFileSync(path.join(folder, 'lista.json'), 'utf8')) } catch { return {} }
  }
  const saveIndex = (list) => fs.writeFileSync(path.join(folder, 'lista.json'), JSON.stringify(list))

  const methods = {
    async see(options) {
      return { fingerprint: (await connect({ ...options, fingerprint: undefined })).seen }
    },
    async request(options) {
      const reply = await connect(options)
      return { status: reply.statusCode, body: (await text(reply)).toString() }
    },
    async find() {
      const socket = dgram.createSocket('udp4')
      const found = new Map()
      socket.on('message', (data, sender) => {
        try {
          const { id, name, port } = JSON.parse(data)
          found.set(id, { id, name, port, address: sender.address })
        } catch { /* Outro programa respondeu. */ }
      })
      await new Promise((done) => socket.bind(0, done))
      socket.setBroadcast(true)
      for (const target of ['255.255.255.255', '127.0.0.1']) {
        socket.send('taskfy-quem-esta-ai-1', discoveryPort, target, () => {})
      }
      await new Promise((done) => setTimeout(done, 1200))
      socket.close()
      return { devices: [...found.values()] }
    },
    async streamUrl(options) {
      const token = randomBytes(18).toString('hex')
      streams.set(token, options)
      return { url: `/__ponte/usar/${token}` }
    },
    async directUrl(options) {
      const token = randomBytes(18).toString('hex')
      streams.set(token, options)
      return { url: `/__ponte/direto/${token}` }
    },
    async showScreen() {
      throw new Error('Só o aplicativo do celular mostra a tela dele.')
    },
    async hideScreen() {
      return {}
    },
    async screenState() {
      return { on: false, name: '' }
    },
    async download({ sha256, name, size, kind, title, ...options }) {
      fs.mkdirSync(folder, { recursive: true })
      const target = safe(sha256)
      const reply = await connect(options)
      if (reply.statusCode !== 200) throw new Error('O arquivo não está mais no outro aparelho.')
      const digest = createHash('sha256')
      const file = fs.createWriteStream(`${target}.part`)
      for await (const part of reply) {
        digest.update(part)
        if (!file.write(part)) await new Promise((done) => file.once('drain', done))
      }
      await new Promise((done) => file.end(done))
      if (digest.digest('hex') !== sha256) {
        fs.rmSync(`${target}.part`)
        throw new Error('O arquivo mudou no outro aparelho. Atualize a lista e tente de novo.')
      }
      fs.renameSync(`${target}.part`, target)
      saveIndex({ ...index(), [sha256]: { sha256, name, size, kind, title, modified: Date.now() / 1000 } })
      return {}
    },
    async web(options) {
      const reply = await openSite(options)
      return { url: reply.url, base64: Buffer.from(await reply.arrayBuffer()).toString('base64') }
    },
    // Sem abrir o site: devolve um código de mentira.
    async signIn({ port }) {
      return { code: 'de-mentira', port }
    },
    async cancelSignIn() {
      return {}
    },
    async webUrl(options) {
      const token = randomBytes(18).toString('hex')
      streams.set(token, options)
      return { url: `/__ponte/site/${token}` }
    },
    // Sem abrir o ZIP em que alguns sites entregam o PDF: isso é só do aplicativo.
    async webDownload({ name, kind, title, ...options }) {
      const data = Buffer.from(await (await openSite(options)).arrayBuffer())
      const sha256 = createHash('sha256').update(data).digest('hex')
      fs.mkdirSync(folder, { recursive: true })
      fs.writeFileSync(safe(sha256), data)
      saveIndex({ ...index(), [sha256]: { sha256, name, size: data.length, kind, title, modified: Date.now() / 1000 } })
      return { sha256 }
    },
    async store({ id, base64 = '', last, cancel, name, kind, title }) {
      if (!/^[0-9a-f]{32}$/.test(id)) throw new Error('Arquivo inválido.')
      fs.mkdirSync(folder, { recursive: true })
      const partial = path.join(folder, `novo-${id}.part`)
      if (cancel) return fs.rmSync(partial, { force: true }) ?? {}
      fs.appendFileSync(partial, Buffer.from(base64, 'base64'))
      if (!last) return {}
      const data = fs.readFileSync(partial)
      const sha256 = createHash('sha256').update(data).digest('hex')
      fs.renameSync(partial, safe(sha256))
      saveIndex({ ...index(), [sha256]: { sha256, name, size: data.length, kind, title, modified: Date.now() / 1000 } })
      return { sha256 }
    },
    async send({ sha256, name, ...options }) {
      const data = fs.readFileSync(safe(sha256))
      const give = async (position, piece) => {
        const query = new URLSearchParams({ size: data.length, name, position })
        const reply = await connect({ ...options, method: 'POST', path: `/files/${sha256}?${query}`, headers: { ...options.headers, 'Content-Length': piece.length }, body: piece })
        const answer = JSON.parse((await text(reply)).toString())
        if (reply.statusCode >= 400) throw new Error(answer.error)
        return answer.position
      }
      let position = await give(0, Buffer.alloc(0))
      while (position < data.length) position = await give(position, data.subarray(position, position + 4_194_304))
      return {}
    },
    async deliver() {
      return { done: false }
    },
    // Fatos inventados, para ver a tela no navegador.
    async protection() {
      return { lock: true, patch: '2026-06-05', encryption: 5, debugging: true, accessibility: ['com.exemplo.leitor'], listeners: ['com.google.android.wearable'], wifi: 2 }
    },
    async settings() {
      return {}
    },
    // No navegador não existe aplicativo fechado. As telas usam estes fatos inventados.
    async linkSet({ choices }) {
      linked = choices
      return {}
    },
    async remindersSet({ list }) {
      reminders = list
      return {}
    },
    async remindersState() {
      const next = Math.min(...reminders.items.map((item) => item.at).filter((at) => at > Date.now()))
      return { shows: true, channel: true, exact: true, restricted: false, quiet: false, free: false, next: Number.isFinite(next) ? next : 0 }
    },
    async remindersTest() {
      return {}
    },
    async widgetsSet({ list }) {
      widgets = list
      return {}
    },
    async widgetsState() {
      return { can: true, dia: 0, foguinho: 0 }
    },
    async widgetsAdd() {
      return { done: false }
    },
    async linkState() {
      return { shows: true, free: false, computers: (linked.peers ?? []).map(({ id }) => ({ id, on: true, problem: '' })) }
    },
    async downloads() {
      return { files: Object.values(index()) }
    },
    async localUrl({ sha256 }) {
      safe(sha256)
      return { url: `/__ponte/arquivo/${sha256}` }
    },
    async remove({ sha256 }) {
      fs.rmSync(safe(sha256), { force: true })
      const list = index()
      delete list[sha256]
      saveIndex(list)
      return {}
    },
  }

  async function answer(request, response, next) {
    const { pathname, searchParams } = new URL(request.url, 'http://ponte')
    const [, root, action, id] = pathname.split('/')
    if (root !== '__ponte') return next()
    try {
      if (action === 'direto') {
        // Como em Direto.java: dois bytes com o número da resposta e depois o corpo.
        const prefix = Buffer.alloc(2)
        response.writeHead(200, { 'Content-Type': 'application/octet-stream' })
        try {
          const reply = await connect({ ...streams.get(id), method: 'GET', path: searchParams.get('p') })
          prefix.writeUInt16BE(reply.statusCode)
          response.write(prefix)
          reply.pipe(response)
        } catch (error) {
          prefix.writeUInt16BE(599)
          response.end(Buffer.concat([prefix, Buffer.from(JSON.stringify({ error: error.message }))]))
        }
      } else if (action === 'usar') {
        const { headers, ...options } = streams.get(id)
        const range = request.headers.range
        const reply = await connect({ ...options, headers: { ...headers, ...(range ? { Range: range } : {}) } })
        response.writeHead(reply.statusCode, reply.headers)
        reply.pipe(response)
      } else if (action === 'site') {
        const reply = await openSite(streams.get(id), request.headers.range)
        const headers = {}
        for (const name of ['content-type', 'content-range', 'content-length', 'accept-ranges']) if (reply.headers.has(name)) headers[name] = reply.headers.get(name)
        response.writeHead(reply.status, headers)
        response.end(Buffer.from(await reply.arrayBuffer()))
      } else if (action === 'arquivo') {
        const file = safe(id)
        const { size } = fs.statSync(file)
        const [, first, last] = /bytes=(\d+)-(\d*)/.exec(request.headers.range ?? '') ?? []
        const start = Number(first ?? 0)
        const end = last ? Number(last) : size - 1
        const headers = { 'Accept-Ranges': 'bytes', 'Content-Length': end - start + 1 }
        if (first) headers['Content-Range'] = `bytes ${start}-${end}/${size}`
        response.writeHead(first ? 206 : 200, headers)
        fs.createReadStream(file, { start, end }).pipe(response)
      } else {
        const result = await methods[action](JSON.parse((await text(request)).toString() || '{}'))
        response.setHeader('Content-Type', 'application/json')
        response.end(JSON.stringify(result))
      }
    } catch (error) {
      if (!response.headersSent) response.statusCode = 502
      response.end(JSON.stringify({ error: error.message }))
    }
  }

  return { name: 'ponte', methods, linked: () => linked, reminders: () => reminders, widgets: () => widgets, answer, configureServer: (server) => { server.middlewares.use(answer) } }
}
