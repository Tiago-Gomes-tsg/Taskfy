// A senha opcional de Finanças, com as mesmas regras de money_lock.py. Só o hash fica guardado, e vai para os outros aparelhos.
// Fecha as telas e a IA. Não criptografa o que está guardado.
import * as dados from './dados.js'

const KIND = 'money_lock'
const ROUNDS = 600_000
const MOST_ROUNDS = 5_000_000
const [SHORTEST, LONGEST] = [4, 64]
const [FREE_TRIES, WAIT] = [5, 30_000]
const LETTERS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789' // Sem as que se confundem.
const KEPT = /^pbkdf2\$([1-9][0-9]{0,7})\$([0-9a-f]{32})\$([0-9a-f]{64})$/
export const AI_REFUSED = 'Finanças está bloqueada com senha, e a IA não lê nem muda nada nela. Só a pessoa abre, na tela Finanças. Não peça a senha.'

let opened = '' // O hash que valia quando abriu. Uma senha nova fecha de novo.
let [wrong, until] = [0, 0]
const kept = () => dados.list(KIND)[0] ?? {}

export const on = () => Boolean(kept().secret)
export const isOpen = () => !kept().secret || kept().secret === opened
export const close = () => { opened = '' }

const plain = (password) => password.normalize('NFKC')
const bare = (code) => code.toUpperCase().replace(/[^A-Z0-9]/g, '')
const toHex = (bytes) => [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('')

async function hash(text, rounds = ROUNDS, salt = crypto.getRandomValues(new Uint8Array(16))) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(text), 'PBKDF2', false, ['deriveBits'])
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: rounds }, key, 256)
  return `pbkdf2$${rounds}$${toHex(salt)}$${toHex(new Uint8Array(bits))}`
}

async function same(text, secret) {
  const [, rounds, salt] = KEPT.exec(secret ?? '') ?? []
  if (!rounds || Number(rounds) > MOST_ROUNDS) return false
  return await hash(text, Number(rounds), Uint8Array.from(salt.match(/../g), (pair) => parseInt(pair, 16))) === secret
}

async function check(text, secret, problem) {
  const left = until - Date.now()
  if (left > 0) throw new Error(`Muitas tentativas. Espere ${Math.ceil(left / 1000)} segundos.`)
  if (await same(text, secret)) { wrong = 0; return }
  wrong += 1
  if (wrong >= FREE_TRIES) until = Date.now() + WAIT
  throw new Error(problem)
}

function checkNew(password, again) {
  const { length } = [...plain(password)]
  if (length < SHORTEST || length > LONGEST) throw new Error(`Use uma senha de ${SHORTEST} a ${LONGEST} caracteres.`)
  if (password !== again) throw new Error('As duas senhas não são iguais.')
}

const save = async (secret, recovery) => dados.save(await dados.uidOf(KIND), KIND, { secret, recovery })

/** Devolve o código de recuperação, que só aparece agora. */
async function keep(password) {
  const code = [...crypto.getRandomValues(new Uint32Array(16))].map((value) => LETTERS[value % LETTERS.length]).join('')
  const secret = await hash(plain(password))
  await save(secret, await hash(code))
  opened = secret
  return code.match(/.{4}/g).join('-')
}

export async function open(password) {
  const { secret } = kept()
  if (!secret) return
  await check(plain(password), secret, 'Senha incorreta.')
  opened = secret
}

export async function turnOn(password, again) {
  if (on()) throw new Error('O bloqueio já está ligado.')
  checkNew(password, again)
  return keep(password)
}

/** Devolve um código novo. O de antes deixa de valer. */
export async function change(current, password, again) {
  checkNew(password, again)
  await open(current)
  return keep(password)
}

export async function turnOff(current) {
  await open(current)
  await save('', '')
}

/** Desliga com o código. Nada de Finanças se apaga. */
export async function recover(code) {
  await check(bare(code), kept().recovery, 'Este código não é o da senha atual.')
  await save('', '')
}
