// A conversa que ficou trabalhando depois que a pessoa foi para outra tela. O olho continua contando o que acontece.
import * as conexao from '../conexao.js'
import * as persona from '../persona.js'
import { toast } from '../tela.js'
import * as estado from './estado.js'

const EVERY = 4000
let turn = 0

export function follow(device, id, where) {
  const mine = ++turn
  let missed = 0
  const again = () => setTimeout(look, EVERY)
  async function look() {
    // Quem voltou para a conversa já vê tudo nela.
    if (mine !== turn || location.hash === where) return
    if (document.hidden) return again()
    try {
      const { threads } = await conexao.ask(device, 'GET', '/agente')
      if (mine !== turn || location.hash === where) return
      const thread = threads.find((item) => String(item.id) === String(id))
      missed = 0
      if (thread?.state) {
        estado.show(thread.state === 'waiting' ? 'waiting' : 'thinking', { agent: thread.engine, source: 'agent', where })
        return again()
      }
      if (thread) toast(`${persona.name()} terminou.`, 'Abrir', () => { location.hash = where })
    } catch {
      missed += 1
      if (missed < 5) return again()
    }
    estado.show('idle', { source: 'agent' })
  }
  again()
}
