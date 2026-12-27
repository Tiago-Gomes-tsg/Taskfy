// A foto da câmera, reduzida por src/foto.js em um navegador de verdade, porque o Node não desenha imagens.
import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import { test } from 'node:test'
import { MOST, SIDE } from '../src/perfil.js'

const chrome = [process.env.CHROME_PATH, 'C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', '/usr/bin/google-chrome']
  .find((file) => file && fs.existsSync(file))

// 50 megapixels deitados, com a marca de girar um quarto. O vermelho é o alto da foto.
const PAGE = `<script type="module">
import { small } from '/foto.js'
const tell = (value) => fetch('/pronto', { method: 'POST', body: JSON.stringify(value) })
try {
  const canvas = Object.assign(document.createElement('canvas'), { width: 8160, height: 6120 })
  const context = canvas.getContext('2d')
  context.fillStyle = '#00f'; context.fillRect(0, 0, 8160, 6120)
  context.fillStyle = '#f00'; context.fillRect(0, 0, 2000, 6120)
  const photo = await new Promise((done) => canvas.toBlob(done, 'image/jpeg', 0.95))
  const exif = new Uint8Array([0xff, 0xe1, 0, 34, 69, 120, 105, 102, 0, 0, 77, 77, 0, 42, 0, 0, 0, 8, 0, 1, 1, 18, 0, 3, 0, 0, 0, 1, 0, 6, 0, 0, 0, 0, 0, 0])
  const text = await small(new File([photo.slice(0, 2), exif, photo.slice(2)], 'IMG_1.jpg', { type: 'image/jpeg' }), ${SIDE}, ${MOST})
  const image = new Image()
  image.src = text
  await image.decode()
  const seen = Object.assign(document.createElement('canvas'), { width: image.width, height: image.height }).getContext('2d')
  seen.drawImage(image, 0, 0)
  const at = (y) => [...seen.getImageData(144, y, 1, 1).data].slice(0, 3).map((color) => color > 200)
  await tell({ size: [image.width, image.height], length: text.length, start: text.slice(0, 27), top: at(5), bottom: at(370) })
} catch (error) { await tell({ error: String(error) }) }
</script>`

test('uma foto grande e girada do celular fica pequena e em pé', { skip: !chrome && 'sem Chrome neste computador', timeout: 60_000 }, async () => {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'taskfy-foto-'))
  let done
  const answer = new Promise((resolve) => { done = resolve })
  const server = http.createServer(async (request, response) => {
    if (request.method === 'POST') {
      let body = ''
      for await (const part of request) body += part
      response.end()
      return done(JSON.parse(body))
    }
    const script = request.url === '/foto.js'
    response.setHeader('Content-Type', script ? 'text/javascript' : 'text/html')
    response.end(script ? fs.readFileSync(path.resolve(import.meta.dirname, '../src/foto.js')) : PAGE)
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const browser = execFile(chrome, ['--headless=new', '--disable-gpu', '--no-first-run', '--incognito', '--inprivate', `--user-data-dir=${profile}`, `http://127.0.0.1:${server.address().port}/`])
  const closed = new Promise((resolve) => browser.on('exit', resolve))
  try {
    const { length, ...rest } = await answer
    assert.deepEqual(rest, { size: [288, 384], start: 'data:image/jpeg;base64,/9j/', top: [true, false, false], bottom: [false, false, true] })
    assert.ok(length < MOST)
  } finally {
    browser.kill()
    await closed
    server.closeAllConnections()
    server.close()
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 })
  }
})
