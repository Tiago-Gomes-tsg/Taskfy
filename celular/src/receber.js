// Guarda no Taskfy uma foto, um vídeo ou um arquivo escolhido neste celular.
import * as conexao from './conexao.js'
import * as dados from './dados.js'
import { ponte } from './ponte.js'

const PIECE = 1_500_000
const KINDS = {
  book: /\.(epub|pdf|cbz|cbr|cb7|mobi|azw3)$/i, music: /\.(mp3|wav|ogg|opus|flac|m4a|aac|wma)$/i, video: /\.(mp4|mkv|webm|avi|mov|m4v)$/i,
  image: /\.(jpe?g|png|webp|gif|bmp)$/i, document: /\.(docx?|odt|txt|md|xlsx?|pptx?|csv)$/i,
}

export const kindOf = (name) => Object.keys(KINDS).find((kind) => KINDS[kind].test(name)) ?? 'other'

export function toBase64(bytes) {
  let text = ''
  for (let start = 0; start < bytes.length; start += 0x8000) text += String.fromCharCode(...bytes.subarray(start, start + 0x8000))
  return btoa(text)
}

/** Vai em pedaços, para um vídeo longo não precisar caber inteiro na memória. */
export async function store(blob, name, onprogress = () => {}) {
  const id = dados.hex(16)
  const about = { name, title: name.replace(/\.[^.]+$/, '') || name, kind: kindOf(name) }
  try {
    for (let start = 0; ; start += PIECE) {
      const last = start + PIECE >= blob.size
      const bytes = new Uint8Array(await blob.slice(start, start + PIECE).arrayBuffer())
      const { sha256 } = await ponte.store({ id, ...about, last, base64: toBase64(bytes) })
      onprogress(blob.size ? Math.min(100, Math.floor(((start + bytes.length) * 100) / blob.size)) : 100)
      if (!last) continue
      conexao.filesChanged()
      return sha256
    }
  } catch (error) {
    ponte.store({ id, cancel: true }).catch(() => {})
    throw error
  }
}
