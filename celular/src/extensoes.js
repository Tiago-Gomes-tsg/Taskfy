// As fontes das extensões do Mihon, que rodam no computador. O celular lê e escolhe por ele: nada é instalado aqui.
// Os endereços são os de taskfy/core/services/extension_service.py.
import * as conexao from './conexao.js'

const HOME = 'http://extensoes.invalid/'
export const isOurs = (url) => String(url ?? '').startsWith(HOME)

/** Se o texto é um link de repositório do Mihon. O computador confere de novo, em repository_link. */
export const isLink = (text) => /^\W*(tachiyomi|mihon|aniyomi):\/\/add-repo\b/i.test(text) || /(^|\/)(index(\.min)?\.(json|pb)|repo\.json)\W*([?#].*)?$/i.test(text.trim())

/** O endereço é de um repositório do Mihon, que se adiciona de outro jeito. */
export class RepositoryLink extends Error {
  constructor() { super('Este é um repositório de extensões do Mihon. Adicione em Repositórios de leitura, com o computador ligado.') }
}

// A primeira parte do endereço diz de qual computador ele é. Guarda quem respondeu por ela.
const owners = new Map()
const markOf = (url) => url.slice(HOME.length).split('/')[0]

async function ask(path, url) {
  const all = conexao.peers().filter((peer) => peer.port)
  if (!all.length) throw new Error('Conecte o computador que tem as extensões para ler por aqui.')
  const first = owners.get(markOf(url))
  const order = [...all].sort((a, b) => (b.id === first) - (a.id === first) || conexao.isOnline(b.id) - conexao.isOnline(a.id))
  let refused
  for (const peer of order) {
    try {
      const answer = await conexao.ask(peer.id, 'POST', `/extensoes/${path}`, { url })
      owners.set(markOf(url), peer.id)
      return answer
    } catch (error) {
      if (peer.id === first) throw error
      refused = error.status === 404 ? new Error(`Atualize o Taskfy em ${peer.name} para ler as extensões por aqui.`, { cause: error }) : (refused ?? error)
    }
  }
  throw refused
}

const entry = (item) => ({
  id: item.id, title: item.title, author: item.author, summary: item.summary, cover: item.cover_url, feed: item.feed_url,
  downloads: [], pages: item.pages_url, count: item.page_count, series: item.series,
})

export async function openFeed(url) {
  const feed = await ask('abrir', url)
  return { title: feed.title, entries: feed.entries.map(entry), next: feed.next, search: feed.search }
}

export async function pictureUrl(url) {
  const { type, data } = await ask('imagem', url)
  return `data:${type};base64,${data}`
}

export const count = async (pages) => (await ask('capitulo', pages)).count

/** O capítulo depois deste, ou nada quando é o último. */
export async function following(pages) {
  const { entry: found } = await ask('seguinte', pages)
  return found && entry(found)
}

// Adicionar e instalar. Cada pedido vira um trabalho no computador, porque pode passar do tempo de espera do celular.

const post = (id, path, data = {}) => conexao.ask(id, 'POST', `/extensoes/${path}`, data)

/** Os computadores que atendem agora, cada um com o que ele diz das extensões dele. */
export async function computers() {
  const all = conexao.peers().filter((peer) => peer.port)
  if (!all.length) throw new Error('Conecte o seu computador em Aparelhos. As extensões rodam nele, e o celular lê por ele.')
  let problem
  const found = await Promise.all(all.map(async (peer) => {
    try { return { id: peer.id, name: peer.name, ...await post(peer.id, 'sobre') } } catch (error) {
      problem = error.status === 404 ? new Error(`Atualize o Taskfy em ${peer.name} para adicionar por aqui.`, { cause: error }) : error
      return null
    }
  }))
  if (!found.some(Boolean)) throw problem
  return found.filter(Boolean)
}

/** O computador de onde vem este repositório. */
export async function computerOf(url) {
  const found = (await computers()).find((item) => item.home === url)
  if (!found) throw new Error('O computador que tem estas extensões não respondeu. Deixe o Taskfy aberto nele.')
  return found
}

/** Faz e espera terminar. `tell` recebe quanto do leitor de extensões já baixou, ou nada. */
export async function work(id, action, value = '', { download = false, tell = () => {}, pause = 1000 } = {}) {
  const { work: key } = await post(id, 'fazer', { action, value, download })
  let lost = 0
  for (let wait = Math.min(250, pause); ; wait = pause) {
    await new Promise((resolve) => setTimeout(resolve, wait))
    let now
    try { now = await post(id, 'andamento', { work: key }) } catch (error) {
      // A rede do celular cai por instantes, e o trabalho continua no computador.
      if (error.status || ++lost > 5) throw error
      continue
    }
    lost = 0
    if (now.error) throw new Error(now.error)
    if (now.done) return now.result
    tell(now.percent)
  }
}
