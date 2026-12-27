// Leitura de sites e servidores que a pessoa adicionou. As senhas ficam só neste celular.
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

export const secret = (name) => dados.get('secrets', {})[name]

export function setSecret(name, value) {
  const all = { ...dados.get('secrets', {}) }
  if (value === null) delete all[name]
  else all[name] = value
  return dados.set('secrets', all)
}
