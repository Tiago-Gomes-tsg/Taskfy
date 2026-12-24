// A saúde dos aparelhos. As regras ficam em taskfy/core/tools/health.py: o computador devolve as conclusões prontas.
import * as conexao from './conexao.js'
import * as dados from './dados.js'
import { ponte } from './ponte.js'

const HOUR = 3_600_000

/** A análise de um computador agora, ou a última que ele mandou. */
export async function ofComputer(id) {
  try {
    const report = { ...(await conexao.ask(id, 'GET', '/saude')), at: dados.utcNow() }
    if (!Array.isArray(report.checks)) throw new Error('Atualize o Taskfy deste computador para ver a análise aqui.')
    await dados.set('health', { ...dados.get('health', {}), [id]: report })
    return report
  } catch (error) {
    const saved = dados.get('health', {})[id]
    if (!saved) throw error
    return { ...saved, old: true }
  }
}

/** Envia a análise deste celular aos computadores, que assim também a mostram. */
export async function ofPhone() {
  const facts = { ...(await ponte.health()), kind: 'phone', name: conexao.deviceName() }
  let report = null
  let problem = new Error('Conecte este celular a um computador para ver a análise.')
  for (const peer of conexao.peers().filter((item) => item.port)) {
    try {
      report = { ...(await conexao.ask(peer.id, 'POST', '/saude', { facts })), at: dados.utcNow() }
    } catch (error) { problem = error }
  }
  if (!report?.checks) throw problem
  await dados.set('health', { ...dados.get('health', {}), here: report })
  return report
}

export function sendSometimes() {
  const last = Date.parse(dados.get('health', {}).here?.at ?? 0) || 0
  if (ponte.native && conexao.peers().length && Date.now() - last > 6 * HOUR) ofPhone().catch(() => {})
}
