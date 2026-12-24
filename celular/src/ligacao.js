// A ligação com o computador que continua com o aplicativo fechado: avisos, copiar e colar e achar o celular.
// Aqui ficam só as escolhas. Quem trabalha é a parte do Android, em Ligacao.java.
import * as dados from './dados.js'
import { ponte } from './ponte.js'

export const PARTS = ['notices', 'clip', 'ring']
// Bancos, carteiras e quem guarda senhas ou códigos ficam desligados até a pessoa insistir.
const PRIVATE = /banc|bank|bradesco|ita[uú]|santander|nubank|\bnu\b|nequi|sicoob|sicredi|caixa|picpay|pagbank|pagseguro|paypal|mercado ?pago|mercadopago|\bwise\b|binance|crypto|corretora|invest|carteira|wallet|gpay|authenticat|autentica|otp|senha|password|bitwarden|1password|lastpass|dashlane|keepass|keeper|gov\.?br/i

export const isPrivate = ({ id, name }) => PRIVATE.test(name) || PRIVATE.test(id.replaceAll('.', ' ')) || PRIVATE.test(id)

export const choices = () => ({ notices: false, clip: false, ring: false, apps: [], ...dados.get('link', {}) })
export const on = () => PARTS.some((name) => choices()[name])

/** O que a parte do Android precisa para falar com os computadores. */
function forAndroid() {
  const { notices, clip, ring, apps } = choices()
  const peers = dados.get('peers', []).filter((peer) => peer.port)
    .map(({ id, name, fingerprint, tokens, port, addresses }) => ({ id, name, fingerprint, tokens, port, addresses }))
  return { device: dados.get('device'), notices, clip, ring, apps, peers }
}

let told = ''

/** Conta ao Android quando algo mudou. Sem nada ligado, ele não fica com nenhuma senha dos computadores. */
export async function tell(ask = false) {
  const now = on() ? forAndroid() : { peers: [] }
  const text = JSON.stringify(now)
  if (text === told && !ask) return
  told = text
  await ponte.linkSet(now, ask).catch((error) => {
    told = ''
    throw error
  })
}

export async function choose(changes) {
  const turning = PARTS.some((name) => changes[name] && !choices()[name])
  await dados.set('link', { ...choices(), ...changes })
  await tell(turning)
}

/** Os aplicativos em ordem: os escolhidos, os comuns e, por fim, os reservados. */
export function sortApps(apps, chosen = choices().apps) {
  const place = (app) => (chosen.includes(app.id) ? 0 : isPrivate(app) ? 2 : 1)
  return [...apps].sort((a, b) => place(a) - place(b) || a.name.localeCompare(b.name, 'pt-BR'))
}
