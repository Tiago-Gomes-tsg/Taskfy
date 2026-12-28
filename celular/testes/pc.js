// Liga um Taskfy de PC de teste e a ponte de desenvolvimento, para o código do celular conversar com ele.
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'
import { ponte } from '../ferramentas/ponte.js'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const python = process.env.TASKFY_PYTHON || 'python'

export async function startPc(...options) {
  const child = spawn(python, [path.join(root, 'ferramentas', 'pc_de_teste.py'), ...options], {
    stdio: ['pipe', 'pipe', 'inherit'], env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
  })
  child.setMaxListeners(0)
  const waiting = []
  createInterface({ input: child.stdout }).on('line', (line) => waiting.shift()?.(JSON.parse(line)))
  const read = () =>
    new Promise((resolve, reject) => {
      waiting.push(resolve)
      child.once('exit', () => reject(new Error('O Taskfy de teste fechou.')))
    })
  const { port } = await read()
  return {
    port,
    async run(command, value) {
      const answer = read()
      child.stdin.write(`${JSON.stringify({ command, value })}\n`)
      const { ok, error } = await answer
      if (error) throw new Error(error)
      return ok
    },
    stop: () => new Promise((resolve) => { child.on('exit', resolve); child.stdin.end() }),
  }
}

/** Faz o fetch do código do celular passar pela ponte. */
export async function startBridge() {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'taskfy-ponte-'))
  const bridge = ponte({ folder, discoveryPort: 1 })
  const server = http.createServer((request, response) => bridge.answer(request, response, () => response.end()))
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const original = globalThis.fetch
  const base = `http://127.0.0.1:${server.address().port}`
  globalThis.fetch = (url, options) => original(String(url).startsWith('/') ? base + url : url, options)
  return {
    folder,
    linked: bridge.linked,
    reminders: bridge.reminders,
    widgets: bridge.widgets,
    stop() {
      globalThis.fetch = original
      server.closeAllConnections()
      server.close()
      fs.rmSync(folder, { recursive: true, force: true })
    },
  }
}
