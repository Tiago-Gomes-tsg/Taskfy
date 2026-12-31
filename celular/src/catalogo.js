// Lê os repositórios: catálogos OPDS 1.x e alguns sites conhecidos.
// As regras são as de taskfy/integrations/catalogs. Uma mudança lá precisa ser repetida aqui.
import { childrenOf, parseXml, readText, textIn } from './internet.js'
import * as extensoes from './extensoes.js'
import { byName } from './ordem.js'

const FEED = 'application/atom+xml'
const SEARCH = 'application/opensearchdescription+xml'
const STREAM = 'http://vaemendis.net/opds-pse/stream'
const PSE = 'http://vaemendis.net/opds-pse/ns'
const FREE = ['http://opds-spec.org/acquisition', 'http://opds-spec.org/acquisition/open-access']
const OTHER = ['self', 'related', 'start', 'up', 'search', 'next', 'previous', 'alternate']
const KINDS = { 'application/epub+zip': 'epub', 'application/pdf': 'pdf', 'application/vnd.comicbook+zip': 'cbz', 'application/x-cbz': 'cbz', 'application/zip': 'cbz' }
const GUTENBERG = 'https://www.gutenberg.org/ebooks/search.opds/?query='

const join = (href, base) => { try { return new URL(href, base).href.replaceAll('%7B', '{').replaceAll('%7D', '}') } catch { return '' } }
const suffix = (address) => address.split('?')[0].split('.').pop().toLowerCase()
const kindOfName = (address) => (['epub', 'pdf', 'cbz'].includes(suffix(address)) ? suffix(address) : '')
const plain = (html) => (new DOMParser().parseFromString(html.slice(0, 20_000).replace(/<[^<>]*>/g, ' '), 'text/html').body?.textContent ?? '').split(/\s+/).filter(Boolean).join(' ')
const entry = (values) => ({ author: '', summary: '', cover: '', feed: '', downloads: [], pages: '', count: 0, ...values })

/** `home` é o endereço que a pessoa escolheu, quando este veio das respostas dele. Só ele pode ser da rede de casa. */
export async function openFeed(url, login, home = url) {
  if (extensoes.isOurs(url)) return extensoes.openFeed(url)
  const reply = await readText(url, { login, home })
  return parse(reply.text, reply.url)
}

export function parse(text, url) {
  const known = readKnown(text, url)
  if (known) return known
  if (/^\s*[[{]/.test(text)) {
    throw new Error(/"apk"/.test(text) && /"pkg"/.test(text)
      ? 'Este é um repositório de extensões do Mihon. Adicione pelo Taskfy do computador, em Estante, Repositórios, e as fontes aparecem aqui também.'
      : 'Este catálogo usa um formato que o Taskfy não lê. Use um endereço OPDS 1.x.')
  }
  const root = parseXml(text)
  if (!root) throw new Error('Este endereço não é um catálogo OPDS. Procure o link OPDS nas configurações do site ou servidor.')
  if (root.localName === 'entry') return { title: textIn(root, 'title'), entries: [readEntry(root, url)], next: '', search: '' }
  if (root.localName !== 'feed') throw new Error('Este endereço abre uma página comum, não um catálogo OPDS. Use o link OPDS do site ou servidor.')
  let next = ''
  let search = ''
  for (const link of childrenOf(root, 'link')) {
    const { rel, kind, href } = readLink(link, url)
    if (rel === 'next') next = href
    else if (rel === 'search' && (href.includes('{searchTerms') || (kind === SEARCH && !search))) search = href
  }
  // O Gutenberg aponta para uma descrição de busca que não existe. Uma busca na estante em português fica nela.
  if (new URL(url).host === 'www.gutenberg.org') search = `${url.startsWith(`${GUTENBERG}l.pt`) ? `${GUTENBERG}l.pt%20` : GUTENBERG}{searchTerms}`
  return { title: textIn(root, 'title'), entries: childrenOf(root, 'entry').map((item) => readEntry(item, url)), next, search }
}

export async function search(template, text, login, home) {
  let url = template
  if (!url.includes('{searchTerms')) {
    const reply = await readText(url, { login, home })
    const root = parseXml(reply.text)
    const found = root && [...root.getElementsByTagName('*')].find((item) => item.localName === 'Url' && (item.getAttribute('type') ?? '').startsWith(FEED))
    url = found ? join(found.getAttribute('template') ?? '', reply.url) : ''
  }
  if (!url.includes('{searchTerms')) throw new Error('A busca deste repositório não funciona no Taskfy.')
  return openFeed(fillSearch(url, text), login, home)
}

export const fillSearch = (template, text) =>
  template.replace(/\{searchTerms\??\}/g, () => encodeURIComponent(text.trim())).replace(/\{[^}]*\}/g, '')

/** O endereço de uma página, contando do zero. O modelo é uma lista, um por linha, ou um endereço com {pageNumber}. */
export function pageUrl(template, index) {
  if (!template.includes('{pageNumber')) return template.split('\n')[index]
  return template.replace(/\{pageNumber(?::(\d))?\}/g, (_all, digits) => String(index).padStart(Number(digits ?? 0), '0')).replaceAll('{maxWidth}', '1600')
}

const readLink = (link, base) => {
  const href = (link.getAttribute('href') ?? '').trim()
  return { rel: link.getAttribute('rel') ?? '', kind: (link.getAttribute('type') ?? '').split(';')[0].trim().toLowerCase(), href: href && join(href, base) }
}

function textOf(element, name) {
  const found = childrenOf(element, name)[0]
  return (found?.getAttribute('type') === 'html' ? plain(found.textContent) : textIn(element, name)).slice(0, 600)
}

function readEntry(element, base) {
  const images = {}
  const downloads = new Map()
  let [feed, pages, count] = ['', '', 0]
  for (const link of childrenOf(element, 'link')) {
    const { rel, kind, href } = readLink(link, base)
    if (!href) continue
    if (rel === STREAM && href.includes('{pageNumber}')) {
      const total = Number(link.getAttributeNS(PSE, 'count'))
      if (Number.isInteger(total) && total > 0) [pages, count] = [href, total]
    } else if (FREE.includes(rel)) {
      const book = KINDS[kind] ?? kindOfName(href)
      // O Gutenberg lista primeiro a versão sem imagens.
      if (book && (!downloads.has(book) || downloads.get(book).includes('noimages'))) downloads.set(book, href)
    } else if (/^http:\/\/opds-spec\.org\/(image|thumbnail)/.test(rel)) images[rel.includes('thumbnail') ? 'small' : 'large'] = href
    else if (kind === FEED && !OTHER.includes(rel) && !feed) feed = href
  }
  const title = textOf(element, 'title') || 'Sem título'
  return entry({
    id: textOf(element, 'id') || feed || pages || [...downloads.values()][0] || title, title, feed, pages, count,
    author: childrenOf(element, 'author').map((item) => textOf(item, 'name')).filter(Boolean).join(', '),
    summary: textOf(element, 'summary') || textOf(element, 'content'), cover: images.small ?? images.large ?? '',
    downloads: [...downloads].map(([kind, url]) => ({ kind, url })),
  })
}

// Sites sem catálogo OPDS cujos autores deixam ler ou copiar as obras.

const READERS = [
  ['www.peppercarrot.com', '/0_sources/episodes', pepperAndCarrot], ['homemgrilo.com', '/wp-json/wp/v2/comic', homemGrilo],
  ['densho810.com', '/free/', blackJack], ['archive.org', '/advancedsearch.php', archiveList], ['archive.org', '/metadata/', archiveItem],
]

export function readKnown(text, url) {
  const { host, pathname } = new URL(url)
  const reader = READERS.find(([site, start]) => site === host && pathname.startsWith(start))?.[2]
  if (!reader) return null
  try {
    return { next: '', search: '', ...reader(text, url) }
  } catch (error) {
    throw new Error('Este site mudou de formato e o Taskfy não conseguiu ler a lista.', { cause: error })
  }
}

function pepperAndCarrot(text, url) {
  const entries = []
  for (const episode of JSON.parse(text)) {
    const [, number, name] = /^ep(\d+)_([\w.,'&!-]+)$/.exec(episode.name) ?? []
    if (!number) continue
    const language = episode.translated_languages.includes('pt') ? 'pt' : 'en'
    const image = join(`${episode.name}/low-res/${language}_Pepper-and-Carrot_by-David-Revoy_E${number}`, url)
    // A página 0 é a faixa do título e não entra no total.
    entries.push(entry({ id: episode.name, title: `Episódio ${Number(number)}: ${name.replaceAll('-', ' ')}`, author: 'David Revoy',
      summary: 'Quadrinho livre, licença Creative Commons Atribuição 4.0. peppercarrot.com', cover: `${image}.jpg`, pages: `${image}P{pageNumber:2}.jpg`, count: Number(episode.total_pages) + 1 }))
  }
  return { title: 'Pepper&Carrot', entries }
}

function homemGrilo(text) {
  const entries = JSON.parse(text).map((comic) => {
    // A página aponta para uma cópia em outro servidor, que muitas vezes diz que a imagem não existe.
    const pages = [...comic.content.rendered.matchAll(/data-orig-file="https:\/\/[^"\s]*?homemgrilo\.com\/(wp-content\/uploads\/[^"\s?]+)/g)].map(([, path]) => `https://homemgrilo.com/${path}`)
    return entry({ id: `homem-grilo-${comic.id}`, title: plain(comic.title.rendered), author: 'Cadu Simões',
      summary: 'Licença Creative Commons Atribuição-CompartilhaIgual 4.0. homemgrilo.com', cover: pages[0], pages: pages.join('\n'), count: pages.length })
  })
  return { title: 'Homem-Grilo', entries: entries.filter((item) => item.count) }
}

/** Os volumes na página do autor. Ele pede que o título e o nome dele apareçam. */
function blackJack(text, url) {
  const paths = [...new Set([...text.matchAll(/href="(dl\/(?:enbj\d{3}|\d{3}bj)\.zip)"/g)].map(([, path]) => path))]
  const japanese = (path) => !path.includes('enbj')
  paths.sort((a, b) => japanese(a) - japanese(b) || (a < b ? -1 : 1))
  if (!paths.length) throw new Error('Sem volumes.')
  return { title: 'Give My Regards to Black Jack', entries: paths.map((path) => {
    const number = Number(/\d+/.exec(path)[0])
    return entry({ id: path, title: `${japanese(path) ? 'ブラックジャックによろしく' : 'Give My Regards to Black Jack'}, volume ${number}`, author: japanese(path) ? '佐藤秀峰' : 'SHUHO SATO',
      summary: `${japanese(path) ? 'Em japonês' : 'Em inglês'}. Cerca de 400 MB, pode demorar. Distribuído pelo autor.`,
      cover: join(`img/img-free-${number - 1}.png`, url), downloads: [{ kind: 'pdf', url: join(path, url) }] })
  }) }
}

function archiveList(text) {
  const entries = JSON.parse(text).response.docs.map((item) => {
    const name = encodeURIComponent(item.identifier)
    return entry({ id: name, title: String(item.title), author: String(item.creator ?? ''), summary: 'Publicado pelo autor no Internet Archive',
      cover: `https://archive.org/services/img/${name}`, feed: `https://archive.org/metadata/${name}` })
  })
  return { title: 'Internet Archive', entries: entries.sort((a, b) => byName(a.title, b.title)) }
}

function archiveItem(text) {
  const { metadata: about, files } = JSON.parse(text)
  const name = encodeURIComponent(about.identifier)
  const entries = files.filter((file) => file.source === 'original' && kindOfName(file.name)).map((file) => entry({
    id: `${name}/${file.name}`, title: String(about.title), author: String(about.creator ?? ''), summary: plain(String(about.description ?? '')).slice(0, 600),
    cover: `https://archive.org/services/img/${name}`,
    downloads: [{ kind: kindOfName(file.name), url: `https://archive.org/download/${name}/${file.name.split('/').map(encodeURIComponent).join('/')}` }] }))
  return { title: String(about.title), entries }
}
