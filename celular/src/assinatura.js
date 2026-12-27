// A chave com que este celular assina o que faz na tela de um computador, quando tem o acesso completo.
// Quem confere é o programa em packaging/acesso, e as regras são as de taskfy/link/signing.py. Há uma para cada computador.
import * as dados from './dados.js'

const KIND = { name: 'ECDSA', namedCurve: 'P-256' }
const text64 = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes)))
const making = new Map()

async function make(id) {
  const name = `full-key:${id}`
  const saved = dados.get(name)
  if (saved) return saved
  // A chave não pode ser lida nem por este aplicativo: ela só assina.
  const { privateKey, publicKey } = await crypto.subtle.generateKey(KIND, false, ['sign', 'verify'])
  // O primeiro byte só diz que os dois números do ponto vêm inteiros.
  const point = text64((await crypto.subtle.exportKey('raw', publicKey)).slice(1))
  await dados.set(name, { privateKey, point })
  return dados.get(name)
}

/** A chave deste celular para o computador `id`. */
export function keyFor(id) {
  if (!making.has(id)) making.set(id, make(id).catch((error) => { making.delete(id); throw error }))
  return making.get(id)
}

let last = 0
export async function sign({ privateKey }, challenge, text) {
  last = Math.max(last + 1, Date.now())
  const count = last
  const message = new TextEncoder().encode(`taskfy-acesso-1\n${challenge}\n${count}\n${text}`)
  return { count, text, sign: text64(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, privateKey, message)) }
}

/** O que a pessoa compara com a pergunta que o Windows mostra no computador. */
export async function numberOf(point) {
  const bytes = Uint8Array.from(atob(point), (letter) => letter.charCodeAt(0))
  const sum = new DataView(await crypto.subtle.digest('SHA-256', bytes)).getBigUint64(0)
  return String(sum % 10n ** 12n).padStart(12, '0').match(/.{3}/g).join(' ')
}
