// Leitura de sites e servidores que a pessoa adicionou. As senhas ficam neste celular.
import * as dados from './dados.js'
import { ponte } from './ponte.js'

export async function read(url, options = {}) {
  if (url.startsWith('data:')) return { url, bytes: new Uint8Array(await (await fetch(url)).arrayBuffer()) }
  const reply = await ponte.web({ url, ...options })
  return { url: reply.url, bytes: Uint8Array.from(atob(reply.base64), (letter) => letter.charCodeAt(0)) }
}

/** O XML diz a própria codificação na primeira linha. */
export function decode(bytes) {
  const [, name] = /^<\?xml[^>]*encoding=["']([\w-]+)["']/.exec(new TextDecoder('latin1').decode(bytes.slice(0, 200)).trimStart()) ?? []
  try { return new TextDecoder(name ?? 'utf-8').decode(bytes) } catch { return new TextDecoder().decode(bytes) }
}

export async function readText(url, options) {
  const reply = await read(url, options)
  return { url: reply.url, text: decode(reply.bytes) }
}

export async function readJson(url, options) {
  const { text } = await readText(url, options)
  try { return JSON.parse(text) } catch { return null }
}

export function parseXml(text) {
  const page = new DOMParser().parseFromString(text, 'application/xml')
  return page.getElementsByTagName('parsererror').length ? null : page.documentElement
}

export const childrenOf = (element, name) => [...element.children].filter((child) => child.localName === name)
export const textIn = (element, name) => (childrenOf(element, name)[0]?.textContent ?? '').split(/\s+/).filter(Boolean).join(' ')

const isLocal = (host) => (/^\d+(\.\d+){3}$/.test(host) && /^(10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host)) || host === 'localhost' || host.endsWith('.local') || !host.includes('.')

/** Completa o que foi colado. Servidores de casa raramente têm certificado, então ali o padrão é http. */
export function completeUrl(text) {
  const typed = text.trim()
  if (!typed) throw new Error('Cole um endereço.')
  const url = typed.includes('://') ? typed : `${isLocal(typed.split(/[/:]/)[0]) ? 'http' : 'https'}://${typed}`
  let parts
  try { parts = new URL(url) } catch { throw new Error('Este endereço não é válido.') }
  if (!/^https?:$/.test(parts.protocol)) throw new Error('O endereço precisa começar com http:// ou https://.')
  if (parts.username || parts.password) throw new Error('Tire o usuário e a senha do endereço e use os campos abaixo.')
  return url
}

// As senhas e os acessos. No aplicativo eles vão para o disco cifrados com uma chave do cofre do Android, que não sai
// deste celular. Veja Cofre.java. No navegador de desenvolvimento não há cofre, e eles ficam como estão.
let opened = null
let writing = Promise.resolve()

/** Abre o cofre. Chame depois de dados.open() e antes de qualquer tela. */
export async function openSecrets() {
  opened = null
  if (!ponte.native) return
  const [sealed, plain] = [dados.get('sealed'), dados.get('secrets')]
  let found = {}
  if (sealed) {
    // Uma chave perdida não volta. As contas pedem para entrar de novo.
    try { found = JSON.parse(await ponte.unseal(sealed)) } catch (error) { console.warn('O cofre do celular não abriu.', error.message) }
  }
  if (plain) {
    // Versões antigas guardavam sem cifrar.
    try {
      await dados.set('sealed', await ponte.seal(JSON.stringify({ ...found, ...plain })))
      await dados.set('secrets', null)
    } catch (error) {
      console.warn('O cofre do celular não guardou.', error.message)
      return
    }
  }
  opened = { ...found, ...plain }
}

/** Se o que for guardado agora fica no cofre. */
export const safe = () => !ponte.native || opened !== null
const all = () => opened ?? dados.get('secrets') ?? {}
export const secret = (name) => all()[name]

export function setSecret(name, value) {
  const next = { ...all() }
  if (value === null) delete next[name]
  else next[name] = value
  if (!opened) return dados.set('secrets', next)
  opened = next
  // Uma escrita por vez, para a última valer.
  writing = writing.catch(() => {}).then(async () => dados.set('sealed', await ponte.seal(JSON.stringify(opened))))
  return writing
}
