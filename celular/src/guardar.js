// Guarda neste celular os arquivos dos outros aparelhos, para usar quando eles estiverem desligados.
import * as conexao from './conexao.js'
import * as dados from './dados.js'

export const LIMITS = [1, 2, 5, 10, 20, 50]
const GIGA = 1024 ** 3
let running = null

export const settings = () => ({ kinds: [], limit: 5, never: [], ...dados.get('guardar', {}) })
export const configure = (changes) => dados.set('guardar', { ...settings(), ...changes })
export const working = () => Boolean(running)

/** O que a pessoa tirou do celular não volta sozinho. */
export const forget = (sha256) => configure({ never: [...new Set([...settings().never, sha256])].slice(-2000) })

/** Os que faltam, do menor para o maior, até o espaço que a pessoa deu acabar. */
export function wanted(items, { kinds, limit, never }) {
  let used = items.filter(conexao.isHere).reduce((sum, item) => sum + item.size, 0)
  return items.filter((item) => kinds.includes(item.kind) && !conexao.isHere(item) && !never.includes(item.sha256)).sort((a, b) => a.size - b.size)
    .filter((item) => (used + item.size <= limit * GIGA ? (used += item.size) : false))
}

/** Longe de casa a cópia gastaria os dados móveis: só vale na mesma rede. */
const near = (item) => item.copies.some(({ device }) => {
  const peer = conexao.peers().find((other) => other.id === device)
  return peer && conexao.isOnline(device) && peer.addresses[0] !== conexao.awayAddress(peer)
})

export function run() {
  running ??= (async () => {
    const failed = new Set()
    for (;;) {
      if (!settings().kinds.length) return
      const next = wanted(await conexao.library(), settings()).find((item) => !failed.has(item.sha256) && near(item))
      if (!next) return
      try { await conexao.download(next) } catch { failed.add(next.sha256) } // Fica para a próxima vez.
    }
  })().finally(() => { running = null })
  return running
}
