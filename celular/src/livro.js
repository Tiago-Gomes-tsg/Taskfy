// Abre livros dentro do celular: EPUB, PDF, CBZ e texto.
import JSZip from 'jszip'

const IMAGES = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', gif: 'image/gif', svg: 'image/svg+xml', bmp: 'image/bmp' }
const extension = (name) => name.split('.').pop().toLowerCase()

// Um arquivo pequeno pode virar gigabytes ao abrir. São os mesmos limites do computador.
const MOST_TEXT = 50_000_000
const MOST_PICTURE = 60_000_000

/** Um arquivo de dentro do ZIP. O tamanho que ele diz ter não é confiável, então a conta é feita enquanto ele abre. */
export function unpack(file, limit) {
  return new Promise((resolve, reject) => {
    const pieces = []
    let size = 0
    const stream = file.internalStream('uint8array')
    stream.on('data', (piece) => {
      size += piece.length
      if (size <= limit) return pieces.push(piece)
      stream.pause()
      pieces.length = 0
      return reject(new Error('Grande demais.'))
    }).on('error', reject).on('end', () => resolve(new Blob(pieces))).resume()
  })
}
const unpackText = async (file) => (await unpack(file, MOST_TEXT)).text()

/** O texto do livro em partes: [texto, lugar]. Serve para as fontes dos cadernos. */
export async function readTexts(name, data) {
  const kind = extension(name)
  if (kind === 'docx') return [[await readWord(data), '']]
  if (!['epub', 'pdf', 'txt', 'md'].includes(kind)) throw new Error('Um caderno lê PDF, EPUB, Word e texto.')
  if (kind === 'txt' || kind === 'md') return [[decode(data), '']]
  const book = await openBook(name, data)
  try {
    const found = []
    let size = 0
    for (let index = 0; index < book.count; index += 1) {
      const text = await book.text(index)
      size += text.length
      if (size > MOST_TEXT) throw new Error('Este arquivo tem texto demais para um caderno.')
      found.push([text, `${kind === 'pdf' ? 'p.' : 'parte'} ${index + 1}`])
    }
    return found
  } finally {
    book.close()
  }
}

async function readWord(data) {
  try {
    const zip = await JSZip.loadAsync(data)
    const paragraphs = named(parseXml(await unpackText(zip.file('word/document.xml'))), 'p')
    return paragraphs.map((item) => named(item, 't').map((node) => node.textContent).join('')).join('\n\n')
  } catch (error) {
    throw new Error('Este documento está danificado ou protegido.', { cause: error })
  }
}

function decode(data) {
  const [first, second] = new Uint8Array(data)
  if ((first === 0xff && second === 0xfe) || (first === 0xfe && second === 0xff)) {
    return new TextDecoder(first === 0xff ? 'utf-16le' : 'utf-16be').decode(data)
  }
  try { return new TextDecoder('utf-8', { fatal: true }).decode(data) } catch { return new TextDecoder('windows-1252').decode(data) }
}

/** Um quadrinho lido direto do site, uma página de cada vez. `urlOf` diz onde está cada página. */
export function openOnline(count, urlOf) {
  const load = async (index) => {
    const image = new Image()
    image.src = await urlOf(index)
    image.alt = `Página ${index + 1}`
    await image.decode()
    return image
  }
  const loaded = new Map()
  const get = (index) => {
    if (!loaded.has(index)) loaded.set(index, load(index))
    return loaded.get(index)
  }
  return {
    count, pages: true, close: () => loaded.clear(),
    async show(index) {
      for (const other of loaded.keys()) if (Math.abs(other - index) > 1) loaded.delete(other)
      try {
        const image = await get(index)
        if (index + 1 < count) get(index + 1).catch(() => loaded.delete(index + 1))
        return image
      } catch (error) {
        loaded.delete(index)
        throw new Error('A página não abriu. Confira a internet e tente de novo.', { cause: error })
      }
    },
  }
}

/** Devolve quantas partes o livro tem, se são páginas prontas e como mostrar cada uma. */
export async function openBook(name, data) {
  const open = { epub: openEpub, pdf: openPdf, cbz: openComic }[extension(name)] ?? openText
  try {
    return await open(data)
  } catch (error) {
    throw new Error('Este livro está danificado ou protegido.', { cause: error })
  }
}

function openText(data) {
  const text = decode(data)
  const parts = text.match(/[\s\S]{1,20000}(?:\n|$)|[\s\S]{1,20000}/g) ?? ['']
  return {
    count: parts.length, pages: false, close() {},
    show(index) {
      const pre = document.createElement('pre')
      pre.style.fontFamily = 'inherit'
      pre.style.fontSize = 'inherit'
      pre.textContent = parts[index]
      return pre
    },
  }
}

function urls() {
  let made = []
  return {
    make: (blob) => { const url = URL.createObjectURL(blob); made.push(url); return url },
    clear() { made.forEach((url) => URL.revokeObjectURL(url)); made = [] },
  }
}

async function openComic(data) {
  const zip = await JSZip.loadAsync(data)
  const names = Object.keys(zip.files).filter((name) => IMAGES[extension(name)] && !zip.files[name].dir && !name.startsWith('__MACOSX'))
  names.sort((a, b) => a.localeCompare(b, 'pt-BR', { numeric: true }))
  if (!names.length) throw new Error('Sem páginas.')
  const kept = urls()
  return {
    count: names.length, pages: true, close: kept.clear,
    async show(index) {
      const blob = new Blob([await unpack(zip.file(names[index]), MOST_PICTURE)], { type: IMAGES[extension(names[index])] })
      kept.clear()
      const image = new Image()
      image.src = kept.make(blob)
      image.alt = `Página ${index + 1}`
      await image.decode()
      return image
    },
  }
}

async function openPdf(data) {
  const pdfjs = await import('pdfjs-dist')
  const worker = await import('pdfjs-dist/build/pdf.worker.min.mjs?url')
  pdfjs.GlobalWorkerOptions.workerSrc = worker.default
  // Um PDF grande chega como endereço, e só os trechos usados vão para a memória.
  const source = typeof data === 'string' ? { url: new URL(data, location.href).href, disableAutoFetch: true, disableStream: true, rangeChunkSize: 1 << 19 } : { data }
  const loading = pdfjs.getDocument({ ...source, isEvalSupported: false })
  const book = await loading.promise
  let drawing
  return {
    count: book.numPages, pages: true, close: () => loading.destroy(),
    async text(index) {
      const { items } = await (await book.getPage(index + 1)).getTextContent()
      return items.map((item) => item.str + (item.hasEOL ? '\n' : '')).join('')
    },
    async show(index, width) {
      const page = await book.getPage(index + 1)
      const scale = width / page.getViewport({ scale: 1 }).width
      const viewport = page.getViewport({ scale: scale * Math.min(3, devicePixelRatio || 1) })
      const canvas = document.createElement('canvas')
      canvas.width = viewport.width
      canvas.height = viewport.height
      canvas.style.width = `${width}px`
      canvas.setAttribute('role', 'img')
      const text = (await page.getTextContent()).items.map((item) => item.str).join(' ')
      canvas.setAttribute('aria-label', text.slice(0, 4000) || `Página ${index + 1}`)
      drawing?.cancel()
      drawing = page.render({ canvas, viewport })
      await drawing.promise.catch(() => {})
      return canvas
    },
  }
}

export function resolvePath(base, target) {
  const parts = target.startsWith('/') ? [] : base.split('/').slice(0, -1)
  for (const part of decodeURIComponent(target.split('#')[0]).split('/')) {
    if (part === '..') parts.pop()
    else if (part && part !== '.') parts.push(part)
  }
  return parts.join('/')
}

const parseXml = (text) => new DOMParser().parseFromString(text, 'application/xml')
const named = (root, name) => [...root.getElementsByTagNameNS('*', name)]

async function openEpub(data) {
  const zip = await JSZip.loadAsync(data)
  const read = async (name) => { const file = zip.file(name); return file ? unpackText(file) : undefined }
  if (zip.file('META-INF/encryption.xml') && zip.file('META-INF/rights.xml')) throw new Error('Protegido.')
  const root = named(parseXml(await read('META-INF/container.xml')), 'rootfile')[0].getAttribute('full-path')
  const book = parseXml(await read(root))
  const items = new Map(named(book, 'item').map((item) => [item.getAttribute('id'), item.getAttribute('href')]))
  const chapters = named(book, 'itemref').map((ref) => items.get(ref.getAttribute('idref'))).filter(Boolean)
    .map((href) => resolvePath(root, href)).filter((name) => zip.file(name))
  if (!chapters.length) throw new Error('Sem capítulos.')
  const kept = urls()
  return {
    count: chapters.length, pages: false, close: kept.clear,
    async text(index) {
      const { body } = new DOMParser().parseFromString(await read(chapters[index]), 'text/html')
      body.querySelectorAll('script, style').forEach((node) => node.remove())
      body.querySelectorAll('p, div, h1, h2, h3, h4, h5, h6, li, tr, blockquote, br').forEach((node) => node.append('\n\n'))
      return body.textContent
    },
    async show(index) {
      kept.clear()
      const image = async (target) => {
        const name = resolvePath(chapters[index], target)
        const file = zip.file(name)
        return file && IMAGES[extension(name)] ? kept.make(new Blob([await unpack(file, MOST_PICTURE)], { type: IMAGES[extension(name)] })) : null
      }
      return cleanChapter(await read(chapters[index]), image)
    },
  }
}

const KEEP = new Set(('a abbr aside b blockquote br caption center cite code dd del dfn div dl dt em figcaption figure footer h1 h2 h3 h4 h5 h6 ' +
  'header hr i img ins kbd li main mark nav ol p pre q ruby rp rt s samp section small span strong sub sup table tbody td tfoot th thead tr u ul var').split(' '))

/** Copia só o texto, a formatação simples e as imagens do próprio livro. Nada do livro executa. */
async function cleanChapter(text, image) {
  const source = new DOMParser().parseFromString(text, 'text/html')
  const result = document.createDocumentFragment()
  const copy = async (from, to) => {
    for (const node of from.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) to.append(node.data)
      if (node.nodeType !== Node.ELEMENT_NODE) continue
      const name = node.localName
      if (['script', 'style', 'template', 'iframe', 'object', 'title', 'noscript'].includes(name)) continue
      if (name === 'img' || name === 'image') {
        const url = await image(node.getAttribute('src') ?? node.getAttribute('xlink:href') ?? node.getAttribute('href') ?? '')
        if (!url) continue
        const picture = new Image()
        picture.src = url
        picture.alt = node.getAttribute('alt') ?? ''
        to.append(picture)
        continue
      }
      // Os endereços dos links saem: dentro do aplicativo eles não levariam a lugar nenhum.
      const target = KEEP.has(name) ? document.createElement(name === 'a' ? 'span' : name) : to
      if (target !== to) to.append(target)
      await copy(node, target)
    }
  }
  await copy(source.body, result)
  return result
}
