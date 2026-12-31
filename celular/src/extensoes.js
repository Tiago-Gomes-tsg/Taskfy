// As fontes das extensões do Mihon, que rodam no computador. O celular só lê por ele: nada é instalado aqui.
// Os endereços são os de taskfy/core/services/extension_service.py.
import * as conexao from './conexao.js'

const HOME = 'http://extensoes.invalid/'
export const isOurs = (url) => String(url ?? '').startsWith(HOME)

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
