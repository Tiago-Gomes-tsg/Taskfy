// A ligação com o computador que continua com o aplicativo fechado: ficar ligado, copiar e colar e achar o celular.
// Aqui ficam só as escolhas. Quem trabalha é a parte do Android, em Ligacao.java.
import * as dados from './dados.js'
import { ponte } from './ponte.js'

// `data` deixa a ligação usar o pacote de dados com o aplicativo fechado.
const USUAL = { keep: true, clip: false, ring: false, data: false }
const PARTS = Object.keys(USUAL)

export function choices() {
  const saved = dados.get('link', {})
  return Object.fromEntries(PARTS.map((name) => [name, saved[name] ?? USUAL[name]]))
}
const computers = () => dados.get('peers', []).filter((peer) => peer.port)
/** Ligada, e com algum computador para falar. Sem `keep`, as outras partes também param. */
export const on = () => choices().keep && computers().length > 0

/** O que a parte do Android precisa para falar com os computadores. */
function forAndroid() {
  const peers = computers().map(({ id, name, fingerprint, tokens, met, port, addresses, pairedAt }) => (
    { id, name, fingerprint, tokens: [...tokens, ...Object.values(met ?? {})], port, addresses, pairedAt }))
  return { device: dados.get('device'), ...choices(), peers }
}

let told = ''

/** Conta ao Android quando algo mudou. Com tudo desligado, ele não fica com nenhuma senha dos computadores. */
export async function tell(ask = false) {
  const working = on()
  const now = working ? forAndroid() : { peers: [] }
  // Na primeira vez o Android pergunta se pode mostrar o aviso fixo.
  const first = working && !dados.get('linkAsked')
  const text = JSON.stringify(now)
  if (text === told && !ask && !first) return
  told = text
  try {
    await ponte.linkSet(now, ask || first)
    if (first) await dados.set('linkAsked', true)
  } catch (error) {
    told = ''
    throw error
  }
}

export async function choose(changes) {
  const turning = PARTS.some((name) => changes[name] && !choices()[name])
  await dados.set('link', { ...choices(), ...changes })
  await tell(turning)
}
