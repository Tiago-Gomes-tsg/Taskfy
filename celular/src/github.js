// O GitHub da pessoa, só para ler, direto deste celular. As regras são as de taskfy/core/services/github_service.py.
import about from '../../taskfy/resources/github.json' with { type: 'json' }
import { secret, setSecret } from './internet.js'

const API = 'https://api.github.com'
const SITE = 'https://github.com/'
const [TOKEN, ALERTS] = ['github', 'github-avisos'] // Cada um guarda { login, token }.
const MOST = 100
const EXPIRED = 'O token do GitHub venceu ou foi apagado. Crie outro.'
let waitUntil = 0

export const connected = () => Boolean(secret(TOKEN))
export const hasAlerts = () => Boolean(secret(ALERTS))
export const login = () => secret(TOKEN)?.login ?? ''

/** Guarda o token depois que o GitHub o aceita, e devolve o nome da conta. */
export async function connect(token) {
  token = token.trim()
  if (!/^github_pat_\w{20,300}$/.test(token)) throw new Error('Cole o código inteiro. Ele começa com github_pat_.')
  const account = await accountOf(token)
  if (account.login !== login()) await setSecret(ALERTS, null) // É de outra conta.
  await setSecret(TOKEN, { login: account.login, token })
  return account.login
}

export async function connectAlerts(token) {
  token = token.trim()
  if (!/^ghp_\w{20,300}$/.test(token)) throw new Error('Cole o código inteiro. Ele começa com ghp_.')
  const account = await accountOf(token)
  if (account.scopes !== 'notifications') throw new Error('Este token pode mais, ou menos, do que ler os avisos. Crie outro só com notifications marcado.')
  if (account.login !== login()) throw new Error(`Este token é da conta ${account.login}, e o Taskfy está com a conta ${login()}.`)
  await setSecret(ALERTS, { login: account.login, token })
}

export async function disconnect() {
  await setSecret(TOKEN, null)
  await setSecret(ALERTS, null)
}

async function accountOf(token) {
  const { reply, data } = await get(token, '/user')
  if (!data?.login) throw new Error('O GitHub não disse de quem é este token. Tente de novo.')
  return { login: data.login, scopes: (reply.headers.get('x-oauth-scopes') ?? '').split(',').map((scope) => scope.trim()).filter(Boolean).join(',') }
}

/** Tudo da tela. Uma parte que falha não esconde as outras. */
export async function overview() {
  if (!connected()) throw new Error('Conecte a sua conta do GitHub primeiro.')
  const found = { projects: [], tasks: [], alerts: [], problems: {} }
  const parts = { projects, tasks, ...(hasAlerts() && { alerts }) }
  await Promise.all(Object.entries(parts).map(async ([name, action]) => {
    try { found[name] = await action() } catch (error) { found.problems[name] = error.message }
  }))
  return found
}

const projects = async () => readProjects(await ask(TOKEN, '/user/repos', { sort: 'pushed', per_page: MOST }))
const tasks = async () => readTasks(...await Promise.all(['assigned', 'created'].map((filter) => ask(TOKEN, '/issues', { filter, state: 'open', sort: 'updated', per_page: MOST }))))
const alerts = async () => readAlerts(await ask(ALERTS, '/notifications', { per_page: 50 })) // Só o que não foi lido.

async function ask(name, path, query) {
  const { token } = secret(name) ?? {}
  try {
    const { data } = await get(token, `${path}?${new URLSearchParams(query)}`)
    return Array.isArray(data) ? data.filter((item) => item && typeof item === 'object') : []
  } catch (error) {
    if (error.expired && secret(name)?.token === token) await setSecret(name, null)
    throw error
  }
}

async function get(token, path) {
  if (waitUntil > Date.now()) throw new Error(waitText(waitUntil - Date.now()))
  let reply
  try {
    reply = await fetch(API + path, {
      headers: { Accept: 'application/vnd.github+json', Authorization: `Bearer ${token}`, 'X-GitHub-Api-Version': '2022-11-28' },
      redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(20_000), // O token não segue para outro endereço.
    })
  } catch (error) { throw new Error('Não foi possível falar com o GitHub. Confira a internet.', { cause: error }) }
  const data = await reply.json().catch(() => null)
  if (reply.status === 200) return { reply, data }
  if (reply.status === 401) throw Object.assign(new Error(EXPIRED), { expired: true })
  const header = (name) => reply.headers.get(name)
  if ([403, 429].includes(reply.status) && (header('retry-after') || header('x-ratelimit-remaining') === '0')) {
    const wait = (Number(header('retry-after')) || 0) * 1000 || (Number(header('x-ratelimit-reset')) || 0) * 1000 - Date.now()
    waitUntil = Date.now() + Math.min(3_600_000, Math.max(60_000, wait))
    throw new Error(waitText(waitUntil - Date.now()))
  }
  if ([403, 404].includes(reply.status)) throw new Error('O token não tem permissão para ler esta parte. Confira os passos.')
  throw new Error(`O GitHub respondeu com um erro (${reply.status}). Tente de novo.`)
}

function waitText(time) {
  const minutes = Math.max(1, Math.ceil(time / 60_000))
  return `O GitHub pediu para esperar ${minutes} ${minutes === 1 ? 'minuto' : 'minutos'}.`
}

/** Só páginas do GitHub são abertas, diga o que disser a resposta. */
const pageOf = (url) => (typeof url === 'string' && url.startsWith(SITE) ? url : '')
const joined = (...parts) => parts.filter(Boolean).join(', ')

// Cada item é { title, detail, url, when }, com when em UTC, como o GitHub manda.

export const readProjects = (data) => data.map((item) => ({
  title: item.full_name ?? '',
  detail: joined(item.private ? 'privado' : 'público', item.language, item.open_issues_count && `${item.open_issues_count} em aberto`, item.archived && 'arquivado'),
  url: pageOf(item.html_url), when: item.pushed_at || item.updated_at || '',
}))

/** Issues e pull requests em aberto. O que está nas duas listas é para a pessoa. */
export function readTasks(assigned, created) {
  const found = new Map()
  for (const [whose, items] of [['para você', assigned], ['aberto por você', created]]) {
    for (const item of items) {
      const url = pageOf(item.html_url)
      if (!url || found.has(url)) continue
      const repository = url.slice(SITE.length).split('/').slice(0, 2).join('/')
      found.set(url, {
        title: item.title ?? '', url, when: item.updated_at ?? '',
        detail: joined(`${repository}#${item.number}`, 'pull_request' in item ? 'pull request' : 'issue', whose, item.draft && 'rascunho'),
      })
    }
  }
  return [...found.values()].sort((a, b) => (a.when < b.when ? 1 : a.when > b.when ? -1 : 0))
}

export const readAlerts = (data) => data.map((item) => {
  const [subject, repository] = [item.subject ?? {}, item.repository ?? {}]
  let url = pageOf(repository.html_url)
  // A resposta traz o endereço da API, e não o da página.
  const [, kind, number] = /\/(issues|pulls|commits)\/(\w+)$/.exec(subject.url ?? '') ?? []
  if (url && kind) url += { issues: '/issues/', pulls: '/pull/', commits: '/commit/' }[kind] + number
  else if (url && subject.type === 'Release') url += '/releases'
  return { title: subject.title ?? '', detail: joined(repository.full_name, about.reasons[item.reason]), url, when: item.updated_at ?? '' }
})
