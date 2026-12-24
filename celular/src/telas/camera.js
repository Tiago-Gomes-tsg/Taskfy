import * as conexao from '../conexao.js'
import { ponte } from '../ponte.js'
import { store } from '../receber.js'
import { button, chips, empty, formatSize, h, icon, iconButton, row, toast, warn } from '../tela.js'
import { details } from './arquivos.js'
import { pause } from './musica.js'

export const [title, tab, parent, still] = ['Câmera', 'mais', 'mais', true]
const LONGEST = 10 * 60_000
const MINE = /^Taskfy-\d{4}-\d\d-\d\d-\d{6}\./

// Cada filtro desenha a imagem no quadro. Os nomes são os do PC.
const plain = (filter) => (pen, video, width, height) => {
  pen.filter = filter
  pen.drawImage(video, 0, 0, width, height)
  pen.filter = 'none'
}
const small = document.createElement('canvas')
const FILTERS = {
  none: ['Sem filtro', plain('none')],
  bw: ['Preto e branco', plain('grayscale(1) contrast(1.1)')],
  sepia: ['Sépia', plain('sepia(.9)')],
  vivid: ['Cores vivas', plain('saturate(1.7) contrast(1.08)')],
  mirror: ['Espelho', (pen, video, width, height) => {
    pen.drawImage(video, 0, 0, width, height)
    pen.save()
    pen.translate(width, 0)
    pen.scale(-1, 1)
    pen.drawImage(video, 0, 0, video.videoWidth / 2, video.videoHeight, 0, 0, width / 2, height)
    pen.restore()
  }],
  pixels: ['Pixels', (pen, video, width, height) => {
    small.width = 72
    small.height = Math.max(1, Math.round((72 * height) / width))
    small.getContext('2d').drawImage(video, 0, 0, small.width, small.height)
    pen.imageSmoothingEnabled = false
    pen.drawImage(small, 0, 0, width, height)
    pen.imageSmoothingEnabled = true
  }],
}
let filter = 'none'
let side = 'environment'

const fileName = (extension) => {
  const now = new Date()
  const two = (value) => String(value).padStart(2, '0')
  return `Taskfy-${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}-${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}.${extension}`
}

export async function render(place) {
  const video = h('video', { playsinline: true })
  video.muted = true
  const canvas = h('canvas', { class: 'foto', role: 'img', 'aria-label': 'Imagem da câmera' })
  const pen = canvas.getContext('2d')
  const sign = h('span', { class: 'ligada', role: 'status' })
  const box = h('div', { class: 'visor' })
  const captures = h('div', {})
  const status = h('p', { class: 'dica', role: 'status' })
  let stream = null
  let recorder = null
  let ticking = null
  let closed = false
  let opening = false

  const draw = () => {
    if (!stream) return
    if (video.videoWidth) {
      if (canvas.width !== video.videoWidth || canvas.height !== video.videoHeight) {
        // Mudar o tamanho no meio estragaria a gravação. O vídeo segue como começou.
        if (!recorder) [canvas.width, canvas.height] = [video.videoWidth, video.videoHeight]
      }
      FILTERS[filter][1](pen, video, canvas.width, canvas.height)
    }
    requestAnimationFrame(draw)
  }

  const off = () => {
    stream?.getTracks().forEach((track) => track.stop())
    stream = null
    video.srcObject = null
  }

  async function on() {
    if (opening) return
    opening = true
    off()
    try {
      const next = await navigator.mediaDevices.getUserMedia({ video: { facingMode: side, width: { ideal: 1920 }, height: { ideal: 1080 } } })
      if (closed || document.hidden) return next.getTracks().forEach((track) => track.stop())
      stream = next
      video.srcObject = next
      await video.play()
      canvas.classList.toggle('virada', side === 'user')
      show()
      requestAnimationFrame(draw)
    } catch (error) {
      off()
      show()
      throw new Error(error.name === 'NotAllowedError' ? 'Permita o uso da câmera nas configurações do aplicativo.' : 'Não consegui abrir a câmera. Outro aplicativo pode estar usando.', { cause: error })
    } finally { opening = false }
  }

  async function keep(blob, extension, done) {
    status.textContent = 'Guardando…'
    try {
      const sha256 = await store(blob, fileName(extension), (percent) => { if (percent < 100) status.textContent = `Guardando, ${percent}%` })
      // Se a galeria falhar, a cópia do Taskfy continua lá.
      const gallery = await ponte.deliver(sha256, 'gallery').catch(() => false)
      toast(gallery ? `${done} na galeria e em Arquivos.` : `${done} em Arquivos.`)
      await list()
    } finally { status.textContent = '' }
  }

  async function photo() {
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92))
    if (!blob) throw new Error('A câmera ainda não mostrou a imagem.')
    await keep(blob, 'jpg', 'Foto guardada')
  }

  async function record() {
    const sound = await navigator.mediaDevices.getUserMedia({ audio: true }).catch(() => null)
    if (!stream || closed) return sound?.getTracks().forEach((track) => track.stop())
    pause()
    const picture = canvas.captureStream(30)
    const tracks = [...picture.getTracks(), ...(sound?.getTracks() ?? [])]
    // O MP4 abre em qualquer aplicativo. O WebM fica para um WebView antigo.
    const type = ['video/mp4;codecs=avc1.42E028,mp4a.40.2', 'video/mp4', 'video/webm'].find((item) => MediaRecorder.isTypeSupported(item))
    const pieces = []
    const began = Date.now()
    recorder = new MediaRecorder(new MediaStream(tracks), { mimeType: type, videoBitsPerSecond: 8_000_000 })
    recorder.ondataavailable = ({ data }) => { if (data.size) pieces.push(data) }
    recorder.onstop = () => {
      clearInterval(ticking)
      tracks.forEach((track) => track.stop())
      recorder = null
      show()
      const extension = type.includes('mp4') ? 'mp4' : 'webm'
      if (pieces.length) keep(new Blob(pieces, { type: type.split(';')[0] }), extension, 'Vídeo guardado').catch((error) => warn(error.message))
    }
    recorder.start(1000)
    if (!sound) toast('Gravando sem som, porque o microfone não foi permitido.')
    ticking = setInterval(() => {
      const passed = Date.now() - began
      clock(passed)
      if (passed >= LONGEST) recorder?.stop()
    }, 500)
    show()
    clock(0)
  }

  const clock = (passed) => {
    const seconds = Math.floor(passed / 1000)
    sign.textContent = `Gravando ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
  }

  function show() {
    if (!stream) {
      return void box.replaceChildren(empty('camera', 'A câmera está desligada', 'Ela só fica ligada enquanto esta tela está aberta.', button('Ligar a câmera', on, { kind: 'primary', icon: 'camera' })))
    }
    sign.textContent = 'Câmera ligada'
    const pick = (key) => {
      filter = key
      const next = chips('Filtro', Object.entries(FILTERS).map(([name, [text]]) => [name, text]), filter, pick)
      next.scrollLeft = bar.scrollLeft
      bar.replaceWith(next)
      bar = next
    }
    let bar = chips('Filtro', Object.entries(FILTERS).map(([key, [text]]) => [key, text]), filter, pick)
    const turn = async () => { side = side === 'user' ? 'environment' : 'user'; await on() }
    box.replaceChildren(h('div', { class: 'moldura' }, canvas, sign), bar, h('div', { class: 'controles mb-3' },
      iconButton('Trocar de câmera', 'restore', turn, { disabled: Boolean(recorder) }),
      recorder
        ? h('button', { type: 'button', class: 'btn btn-icone grande gravando', 'aria-label': 'Parar de gravar', onclick: () => recorder?.stop() }, icon('stop', 28))
        : iconButton('Tirar foto', 'camera', photo, { class: 'btn btn-icone grande' }),
      iconButton('Gravar vídeo', 'record', record, { disabled: Boolean(recorder) })))
  }

  async function list() {
    const items = (await conexao.library()).filter((item) => MINE.test(item.name) && conexao.isHere(item)).sort((a, b) => b.name.localeCompare(a.name))
    captures.replaceChildren(...(items.length ? [h('h2', { class: 'secao' }, 'Suas capturas'),
      h('div', { class: 'lista' }, items.slice(0, 40).map((item) => row({
        name: item.kind === 'video' ? 'play' : 'image', title: item.title.replace(/^Taskfy-(\d+)-(\d+)-(\d+)-(\d\d)(\d\d)\d\d$/, '$3/$2/$1 às $4:$5'),
        detail: `${item.kind === 'video' ? 'Vídeo' : 'Foto'} · ${formatSize(item.size)}`, onclick: () => details(item, items, list) })))] : []))
  }

  // Fora da tela a câmera desliga, e uma gravação termina e é guardada.
  const hide = () => {
    if (document.hidden) {
      recorder?.stop()
      off()
      show()
    }
  }
  document.addEventListener('visibilitychange', hide)
  show()
  place.append(box, status, captures)
  await list()
  return () => {
    closed = true
    recorder?.stop()
    off()
    document.removeEventListener('visibilitychange', hide)
  }
}
