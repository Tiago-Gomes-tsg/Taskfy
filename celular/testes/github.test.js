import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { after, before, beforeEach, test } from 'node:test'
import * as dados from '../src/dados.js'
import * as github from '../src/github.js'
import { startPc } from './pc.js'

const [MAIN, NOTICES] = [`github_pat_${'a'.repeat(40)}`, `ghp_${'b'.repeat(36)}`]
const SITE = 'https://github.com/ana/app'
const issue = (number, more) => ({ title: `Item ${number}`, number, html_url: `${SITE}/issues/${number}`, updated_at: `2026-12-0${number}T10:00:00Z`, ...more })
const notice = (subject, reason) => ({ subject, reason, repository: { full_name: 'ana/app', html_url: SITE }, updated_at: '2026-12-01T10:00:00Z' })
const sample = {
  projects: [{ full_name: 'ana/app', private: true, language: 'Python', open_issues_count: 2, html_url: SITE, pushed_at: '2026-12-20T10:00:00Z' },
    { full_name: 'ana/velho', private: false, archived: true, html_url: 'https://exemplo.com/x', updated_at: '2026-01-20T10:00:00Z' }],
  tasks: [[issue(3), issue(1, { pull_request: {}, draft: true })], [issue(3), issue(5), issue(6, { html_url: 'javascript:1' })]],
  alerts: [notice({ title: 'A', url: 'https://api.github.com/repos/ana/app/pulls/7' }, 'mention'), notice({ title: 'B', url: 'https://api.github.com/repos/ana/app/issues/8' }, 'nova'),
    notice({ title: 'C', type: 'Release', url: 'https://api.github.com/repos/ana/app/releases/9' }, 'subscribed'), notice({ title: 'D', type: 'CheckSuite', url: null }, 'ci_activity'), {}],
}

let pc
let seen
let answers
before(async () => { pc = await startPc() })
after(() => pc.stop())
let turn = 0
beforeEach(async () => {
  await dados.open(`github-${turn += 1}`)
  seen = []
  answers = {}
  globalThis.fetch = async (address, options) => {
    const { origin, pathname, searchParams } = new URL(address)
    assert.equal(origin, 'https://api.github.com')
    assert.ok(!options.method && options.redirect === 'error')
    const token = options.headers.Authorization.slice(7)
    seen.push([pathname, token])
    if (answers[pathname]) return answers[pathname]()
    if (pathname === '/user') return Response.json({ login: 'ana' }, { headers: token === NOTICES ? { 'x-oauth-scopes': 'notifications' } : {} })
    if (pathname === '/issues') return Response.json(sample.tasks[searchParams.get('filter') === 'assigned' ? 0 : 1])
    return Response.json(pathname === '/notifications' ? sample.alerts : sample.projects)
  }
})

test('o celular lê o GitHub sozinho e mostra o mesmo que o computador', async () => {
  assert.equal(await github.connect(` ${MAIN}\n`), 'ana')
  await github.connectAlerts(NOTICES)
  seen = []
  const { projects, tasks, alerts, problems } = await github.overview()
  assert.deepEqual([projects, tasks, alerts], await pc.run('github', sample))
  assert.deepEqual(problems, {})
  assert.deepEqual(new Set(seen.map(String)), new Set([['/user/repos', MAIN], ['/issues', MAIN], ['/notifications', NOTICES]].map(String)))
})

test('só guarda token que pode pouco, e desconectar apaga', async () => {
  for (const wrong of ['', `ghp_${'a'.repeat(36)}`, 'github_pat_curto']) await assert.rejects(github.connect(wrong), /github_pat_/)
  await github.connect(MAIN)
  answers['/user'] = () => Response.json({ login: 'ana' }, { headers: { 'x-oauth-scopes': 'notifications, repo' } })
  await assert.rejects(github.connectAlerts(NOTICES), /só com notifications/)
  answers['/user'] = () => Response.json({ login: 'outra' }, { headers: { 'x-oauth-scopes': 'notifications' } })
  await assert.rejects(github.connectAlerts(NOTICES), /conta outra/)
  assert.equal(github.hasAlerts(), false)
  await github.disconnect()
  assert.equal(github.connected(), false)
})

test('uma parte que falha não esconde as outras, e o token recusado é esquecido', async () => {
  await github.connect(MAIN)
  answers['/issues'] = () => new Response('', { status: 403 })
  const found = await github.overview()
  assert.match(found.problems.tasks, /permissão/)
  assert.equal(found.projects.length, 2)
  const { run } = await import('../src/agente/ferramentas.js')
  assert.match(await run('ver_github', {}), /falta o token dos avisos[^]*permissão[^]*ana\/app/)
  answers['/user/repos'] = () => new Response('', { status: 401 })
  await github.overview()
  assert.equal(github.connected(), false)
})

test('espera quando o GitHub pede', async () => {
  await github.connect(MAIN)
  answers['/user/repos'] = () => new Response('', { status: 403, headers: { 'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '1' } })
  assert.match((await github.overview()).problems.projects, /esperar 1 minuto\./)
  const before = seen.length
  await github.overview()
  assert.equal(seen.length, before)
})
