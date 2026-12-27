// As contas que um computador da pessoa passa para este celular. O outro lado está em taskfy/link/accounts.py.
// Nada vem sem dois cliques: Passar contas no computador e Receber aqui. O que chega vai para o cofre do Android.
import * as conexao from './conexao.js'
import * as dados from './dados.js'
import * as github from './github.js'
import * as google from './google.js'
import { safe, secret, setSecret } from './internet.js'
import * as spotify from './spotify.js'

const EVERY = 60_000
const TAKEN = 'contas' // No cofre: { conta: { from, mark, own } }
const looked = new Map()

const text = (data, key, pattern) => {
  if (typeof data?.[key] !== 'string' || !pattern.test(data[key])) throw new Error('O computador enviou uma conta que o Taskfy não reconhece.')
  return data[key]
}
const ANY = /^[^\r\n]{1,4000}$/

/** O que este celular sabe usar sozinho. O resto ele usa pelo computador. */
function known(id) {
  if (id === 'github') {
    return {
      read: () => (secret('github') ? { token: secret('github').token, alerts: secret('github-avisos')?.token ?? '', login: secret('github').login } : null),
      async keep(data) {
        const [token, alerts, login] = [text(data, 'token', /^github_pat_\w{20,300}$/), text(data, 'alerts', /^(ghp_\w{20,300})?$/), text(data, 'login', /^[\w-]{1,100}$/)]
        await setSecret('github', { login, token })
        await setSecret('github-avisos', alerts ? { login, token: alerts } : null)
      },
    }
  }
  if (id === 'spotify') {
    return {
      read: () => (dados.get('spotify-client') ? { client_id: dados.get('spotify-client') } : null),
      keep: (data) => dados.set('spotify-client', text(data, 'client_id', /^[0-9a-f]{32}$/i)),
    }
  }
  // Uma senha só vale para um endereço que já está na lista daqui.
  const [, kind, address] = /^(repository|jellyfin):(.+)$/s.exec(id) ?? []
  if (kind === 'repository' && dados.list('repository').some((item) => item.url === address && item.username)) {
    return { read: () => (secret(id) ? { password: secret(id) } : null), keep: (data) => setSecret(id, text(data, 'password', ANY)) }
  }
  if (kind === 'jellyfin' && dados.list('anime').some((item) => item.kind === 'jellyfin' && item.url.startsWith(`${address}#`))) {
    return {
      read: () => (secret(id) ? { user_id: secret(id).user_id, token: secret(id).token } : null),
      keep: (data) => setSecret(id, { user_id: text(data, 'user_id', /^[\w-]{1,100}$/), token: text(data, 'token', /^[\w-]{1,300}$/) }),
    }
  }
  return null
}

const same = (one, other) => JSON.stringify(Object.entries(one ?? {}).sort()) === JSON.stringify(Object.entries(other ?? {}).sort())

/** O que a pessoa conectou aqui nunca é trocado, e o que ela desconectou aqui não volta sozinho. */
function isNew(device, item) {
  const account = known(item.id)
  if (!account) return false
  const [here, old] = [account.read(), secret(TAKEN)?.[item.id]]
  if (here && !(old && old.from === device && same(old.own, here))) return false
  return !(old && old.from === device && old.mark === item.mark)
}

const state = () => dados.get('accounts', {})
const change = (id, changes) => dados.set('accounts', { ...state(), [id]: { ...state()[id], ...changes } })

/** O que um computador oferece: { wanted: true, false ou nulo enquanto a pessoa não respondeu, list }. */
export const offerOf = (id) => ({ wanted: state()[id]?.wanted ?? null, list: state()[id]?.list ?? [] })
export const offers = () => conexao.peers().map((peer) => ({ peer, ...offerOf(peer.id) })).filter((offer) => offer.list.length)

/** Como cada conta fica neste celular: `here`, `enter` (falta entrar), `soon` ou `computer`. */
export function place(item) {
  if (item.id === 'google') return google.connected() ? 'here' : 'enter'
  if (item.id === 'spotify') return spotify.connected() ? 'here' : 'enter'
  if (item.id === 'github') return github.connected() ? 'here' : 'soon'
  if (/^(repository|jellyfin):/.test(item.id)) return known(item.id)?.read() ? 'here' : 'soon'
  return 'computer'
}

const ask = async (id, method, path, data) => {
  const { accounts } = await conexao.ask(id, method, path, data)
  return accounts
}

/** Pergunta a um computador o que ele tem, e recebe o que é novo se a pessoa quis. Devolve os nomes do que chegou. */
export async function look(id) {
  const answer = await ask(id, 'GET', '/contas')
  const list = (Array.isArray(answer) ? answer : []).slice(0, 200)
    .filter((item) => ['id', 'name', 'mark'].every((key) => typeof item?.[key] === 'string')).map(({ id: key, name, mark }) => ({ id: key, name, mark }))
  if (JSON.stringify(list) !== JSON.stringify(offerOf(id).list)) {
    await change(id, { list })
    conexao.changed()
  }
  if (offerOf(id).wanted !== true) return []
  const wanted = list.filter((item) => isNew(id, item))
  if (!wanted.length) return []
  if (!safe()) throw new Error('O cofre do Android não abriu. Reinicie o celular e tente de novo.')
  const values = await ask(id, 'POST', '/contas/receber', { ids: wanted.map((item) => item.id) })
  const came = []
  for (const item of wanted) {
    // A pessoa pode ter conectado uma, ou desistido, enquanto a resposta vinha.
    if (offerOf(id).wanted !== true || !conexao.peers().some((peer) => peer.id === id)) break
    if (!values?.[item.id] || !isNew(id, item)) continue
    try {
      await known(item.id).keep(values[item.id])
    } catch (error) {
      console.warn(error.message)
      continue
    }
    await setSecret(TAKEN, { ...secret(TAKEN), [item.id]: { from: id, mark: item.mark, own: known(item.id).read() } })
    came.push(item.name)
  }
  if (came.length) conexao.changed()
  return came
}

export async function take(id) {
  await change(id, { wanted: true })
  return look(id)
}
export const refuse = (id) => change(id, { wanted: false })

async function sometimes(id) {
  if (Date.now() - (looked.get(id) ?? 0) < EVERY) return
  looked.set(id, Date.now())
  try {
    await look(id)
  } catch (error) {
    // 403: o computador não passa as contas. 404: o Taskfy de lá é antigo.
    if ([403, 404].includes(error.status) && offerOf(id).list.length) {
      await change(id, { list: [] })
      conexao.changed()
    } else if (!error.status) console.warn(error.message)
  }
}

export function start() {
  conexao.afterSync.add(sometimes)
  // O que foi escolhido para um computador não vale para ele se for conectado de novo.
  conexao.onStatus(() => {
    const ids = new Set(conexao.peers().map((peer) => peer.id))
    const kept = Object.entries(state()).filter(([id]) => ids.has(id))
    if (kept.length !== Object.keys(state()).length) dados.set('accounts', Object.fromEntries(kept))
  })
}
