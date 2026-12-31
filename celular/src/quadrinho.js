// Quadrinhos: CBZ, que é um ZIP, e CBR, que é um RAR. Um CBZ de outro aparelho é lido página por página, sem baixar inteiro.
import JSZip from 'jszip'
import { byNumber } from './ordem.js'

export const PICTURES = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', gif: 'image/gif', bmp: 'image/bmp' }
export const MOST_PICTURE = 60_000_000
const MOST_LIST = 20_000_000
const typeOf = (name) => PICTURES[name.split('.').pop().toLowerCase()]
const isPage = (name) => typeOf(name) && !name.startsWith('__MACOSX')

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

/** As páginas em ordem: quantas são e o conteúdo de cada uma. O conteúdo diz se é ZIP ou RAR, porque o nome às vezes engana. */
export async function comicPages(data, wasm) {
  const start = new Uint8Array(data.slice(0, 4))
  return String.fromCharCode(...start) === 'Rar!' ? rarPages(data, wasm) : zipPages(data)
}

const inOrder = (names, read) => {
  const pages = names.filter(isPage).sort(byNumber)
  if (!pages.length) throw new Error('Sem páginas.')
  return { count: pages.length, page: async (index) => new Blob([await read(pages[index])], { type: typeOf(pages[index]) }) }
}

async function zipPages(data) {
  const zip = await JSZip.loadAsync(data)
  return inOrder(Object.keys(zip.files).filter((name) => !zip.files[name].dir), (name) => unpack(zip.file(name), MOST_PICTURE))
}

async function rarPages(data, wasm) {
  const { createExtractorFromData } = await import('node-unrar-js')
  const book = await createExtractorFromData({ data, wasmBinary: await wasm() })
  const files = [...book.getFileList().fileHeaders].filter((file) => !file.flags.directory)
  if (files.some((file) => file.flags.encrypted)) throw new Error('Protegido.')
  const sizes = new Map(files.map((file) => [file.name, file.unpSize]))
  return inOrder([...sizes.keys()], (name) => {
    if (sizes.get(name) > MOST_PICTURE) throw new Error('Grande demais.')
    const [file] = [...book.extract({ files: [name] }).files]
    // A biblioteca guarda tudo o que abre. Sem isto, o quadrinho inteiro acabaria na memória.
    delete book.dataFiles[book.getExtractedFileName(name)]
    if (!file?.extraction) throw new Error('A página está danificada.')
    return file.extraction
  })
}

/** O mesmo, lendo do endereço só o índice do ZIP e a página pedida. Falha quando o ZIP ou o endereço não deixam. */
export async function comicByParts(url, size) {
  const read = async (from, to) => {
    const reply = await fetch(url, { headers: { Range: `bytes=${from}-${to - 1}` } })
    if (reply.status !== 206) {
      await reply.body?.cancel()
      throw new Error('Sem trechos.')
    }
    const bytes = new Uint8Array(await reply.arrayBuffer())
    if (bytes.length !== to - from) throw new Error('Trecho incompleto.')
    return bytes
  }
  const end = await read(Math.max(0, size - 65_557), size)
  const view = (bytes) => new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  const last = view(end)
  let at = end.length - 22
  while (at >= 0 && !(last.getUint32(at, true) === 0x06054b50 && at + 22 + last.getUint16(at + 20, true) === end.length)) at -= 1
  if (at < 0) throw new Error('Não é um ZIP.')
  const [amount, length, offset] = [last.getUint16(at + 10, true), last.getUint32(at + 12, true), last.getUint32(at + 16, true)]
  if (amount === 0xffff || offset === 0xffffffff || length > MOST_LIST || offset + length > size) throw new Error('ZIP grande demais.')
  const list = await read(offset, offset + length)
  const table = view(list)
  const entries = new Map()
  for (let place = 0; place + 46 <= list.length && table.getUint32(place, true) === 0x02014b50;) {
    const [flags, method, packed, whole] = [table.getUint16(place + 8, true), table.getUint16(place + 10, true), table.getUint32(place + 20, true), table.getUint32(place + 24, true)]
    const [nameSize, extra, comment] = [28, 30, 32].map((field) => table.getUint16(place + field, true))
    const name = new TextDecoder(flags & 0x800 ? 'utf-8' : 'windows-1252').decode(list.subarray(place + 46, place + 46 + nameSize))
    if (isPage(name)) {
      if (flags & 1 || ![0, 8].includes(method) || packed > MOST_PICTURE || whole > MOST_PICTURE) throw new Error('Este ZIP não abre em partes.')
      entries.set(name, { method, packed, start: table.getUint32(place + 42, true), head: 30 + nameSize + extra })
    }
    place += 46 + nameSize + extra + comment
  }
  return inOrder([...entries.keys()], async (name) => {
    const { method, packed, start, head } = entries.get(name)
    // O cabeçalho da página pode ser um pouco maior que o do índice. A folga evita quase sempre um segundo pedido.
    let bytes = await read(start, Math.min(size, start + head + packed + 256))
    if (view(bytes).getUint32(0, true) !== 0x04034b50) throw new Error('A página está danificada.')
    const from = 30 + view(bytes).getUint16(26, true) + view(bytes).getUint16(28, true)
    if (from + packed > bytes.length) bytes = await read(start, start + from + packed)
    const content = bytes.subarray(from, from + packed)
    return method === 0 ? content : inflate(content)
  })
}

async function inflate(content) {
  const pieces = []
  let size = 0
  for await (const piece of streamOf(new Blob([content]).stream().pipeThrough(new DecompressionStream('deflate-raw')))) {
    size += piece.length
    if (size > MOST_PICTURE) throw new Error('Grande demais.')
    pieces.push(piece)
  }
  return new Blob(pieces)
}

// O WebView ainda não percorre um ReadableStream com for await em todas as versões.
async function* streamOf(stream) {
  const reader = stream.getReader()
  try {
    for (let next = await reader.read(); !next.done; next = await reader.read()) yield next.value
  } finally {
    reader.cancel().catch(() => {})
  }
}
