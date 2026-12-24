// Testes do próprio celular. Cada um limpa o que usou quando termina.
const wait = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds))
const number = (value) => value.toLocaleString('pt-BR', { maximumFractionDigits: value >= 10 ? 0 : 1 })

// Medidas

const WORK = `onmessage = async ({ data: time }) => {
  const block = new Uint8Array(1 << 20)
  const until = performance.now() + time
  const began = performance.now()
  let total = 0
  while (performance.now() < until) { await crypto.subtle.digest('SHA-256', block); total += 1 }
  postMessage(total * 1000 / (performance.now() - began))
}`

export async function cpu() {
  const url = URL.createObjectURL(new Blob([WORK], { type: 'text/javascript' }))
  const measure = async (count) => {
    const workers = Array.from({ length: count }, () => new Worker(url))
    try {
      const speeds = await Promise.all(workers.map((worker) => new Promise((resolve, reject) => {
        worker.onmessage = ({ data }) => resolve(data)
        worker.onerror = () => reject(new Error('O teste do processador não terminou.'))
        worker.postMessage(2000)
      })))
      return speeds.reduce((sum, speed) => sum + speed, 0)
    } finally { workers.forEach((worker) => worker.terminate()) }
  }
  try {
    const count = navigator.hardwareConcurrency || 4
    const one = await measure(1)
    return `${number(one)} MB/s em um núcleo, ${number(await measure(count))} MB/s em ${count} linhas`
  } finally { URL.revokeObjectURL(url) }
}

export async function storage() {
  const size = 64
  const { quota = 0, usage = 0 } = await navigator.storage.estimate()
  if (quota - usage < size * 4e6) throw new Error('Há pouco espaço livre para este teste.')
  const folder = await navigator.storage.getDirectory()
  const block = new Uint8Array(1 << 20)
  // Dados aleatórios, para o aparelho não ganhar tempo comprimindo.
  for (let start = 0; start < block.length; start += 65536) crypto.getRandomValues(block.subarray(start, start + 65536))
  try {
    const file = await folder.getFileHandle('teste.bin', { create: true })
    const writing = await file.createWritable()
    let began = performance.now()
    for (let index = 0; index < size; index += 1) await writing.write(block)
    await writing.close()
    const written = (size * 1000) / (performance.now() - began)
    began = performance.now()
    const data = new Uint8Array(await (await file.getFile()).arrayBuffer())
    const read = (size * 1000) / (performance.now() - began)
    if (data.length !== size * block.length || !block.every((byte, index) => byte === data[data.length - block.length + index])) throw new Error('O que foi lido é diferente do que foi gravado.')
    return `${number(written)} MB/s gravando, ${number(read)} MB/s lendo da memória do sistema`
  } finally { await folder.removeEntry('teste.bin').catch(() => {}) }
}

const HOST = 'https://speed.cloudflare.com'

export async function network() {
  const megabits = (bytes, began) => (bytes * 8) / 1000 / (performance.now() - began)
  try {
    const delays = []
    for (let index = 0; index < 5; index += 1) {
      const began = performance.now()
      await (await fetch(`${HOST}/__down?bytes=0`, { cache: 'no-store' })).arrayBuffer()
      delays.push(performance.now() - began)
    }
    const stop = new AbortController()
    const timer = setTimeout(() => stop.abort(), 4000)
    let bytes = 0
    let began = performance.now()
    try {
      while (!stop.signal.aborted) {
        const response = await fetch(`${HOST}/__down?bytes=25000000`, { cache: 'no-store', signal: stop.signal })
        if (!response.ok) throw new Error(String(response.status))
        for (const reader = response.body.getReader(); ;) {
          const { done, value } = await reader.read()
          if (done) break
          bytes += value.length
        }
      }
    } catch (error) {
      if (error.name !== 'AbortError') throw error
    } finally { clearTimeout(timer) }
    const down = megabits(bytes, began)
    const block = new Uint8Array(1 << 20)
    bytes = 0
    began = performance.now()
    while (performance.now() - began < 4000) {
      const response = await fetch(`${HOST}/__up`, { method: 'POST', body: block, signal: AbortSignal.timeout(15000) })
      if (!response.ok) throw new Error(String(response.status))
      bytes += block.length
    }
    return `${number(down)} Mb/s baixando, ${number(megabits(bytes, began))} Mb/s enviando, resposta em ${Math.round(delays.sort((a, b) => a - b)[2])} ms`
  } catch {
    throw new Error('Sem resposta do teste de internet. Confira a conexão e tente de novo.')
  }
}

// Para ver, ouvir e tocar

function fullScreen({ h }, ...content) {
  const dialog = h('dialog', { class: 'tela-cheia' }, ...content)
  dialog.addEventListener('close', () => {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {})
    dialog.remove()
  })
  document.getElementById('sheet').append(dialog)
  dialog.showModal()
  dialog.requestFullscreen?.().catch(() => {})
  return dialog
}

export function screen({ h }) {
  const colors = ['#ffffff', '#ff0000', '#00ff00', '#0000ff', '#000000', '#808080']
  let index = 0
  const area = h('button', { type: 'button', class: 'cor', 'aria-label': 'Próxima cor', onclick: () => { index += 1; paint() } }, h('span', {}, 'Toque para mudar a cor. Depois da última, o teste termina.'))
  const paint = () => {
    if (index >= colors.length) return dialog.close()
    area.style.background = colors[index]
    if (index) area.replaceChildren()
  }
  const dialog = fullScreen({ h }, area)
  paint()
}

export function touch({ h, toast }) {
  const [columns, rows] = innerWidth < innerHeight ? [8, 14] : [14, 8]
  const cells = Array.from({ length: columns * rows }, () => h('i', {}))
  const grid = h('div', { class: 'grade', style: `grid-template:repeat(${rows},1fr)/repeat(${columns},1fr)` }, cells)
  const paint = (event) => {
    const area = grid.getBoundingClientRect()
    for (const point of event.getCoalescedEvents?.() ?? [event]) {
      const column = Math.floor(((point.clientX - area.left) * columns) / area.width)
      const line = Math.floor(((point.clientY - area.top) * rows) / area.height)
      if (column >= 0 && column < columns && line >= 0) cells[line * columns + column]?.classList.add('tocada')
    }
    if (cells.every((cell) => cell.classList.contains('tocada')) && dialog.open) {
      dialog.close()
      toast('A tela inteira respondeu ao toque.')
    }
  }
  const dialog = fullScreen({ h }, grid, h('button', { type: 'button', class: 'btn btn-secondary parar', onclick: () => dialog.close() }, 'Parar'))
  // No quadro todo, para as partes debaixo do botão também contarem.
  dialog.addEventListener('pointerdown', paint)
  dialog.addEventListener('pointermove', (event) => (event.buttons || event.pointerType === 'touch') && paint(event))
}

export function sound({ sheet, button, h }) {
  const context = new AudioContext()
  const play = (side) => async () => {
    await context.resume()
    const [tone, volume, pan] = [context.createOscillator(), context.createGain(), context.createStereoPanner()]
    tone.frequency.value = 440
    pan.pan.value = side
    const now = context.currentTime
    volume.gain.setValueAtTime(0, now)
    volume.gain.linearRampToValueAtTime(0.3, now + 0.05)
    volume.gain.setValueAtTime(0.3, now + 0.9)
    volume.gain.linearRampToValueAtTime(0, now + 1)
    tone.connect(volume).connect(pan).connect(context.destination)
    tone.start(now)
    tone.stop(now + 1)
    await wait(1000)
  }
  const { dialog } = sheet('Som', h('p', {}, 'Muitos celulares tocam os dois lados no mesmo alto-falante. Com fones, a diferença aparece.'),
    h('div', { class: 'acoes' }, button('Esquerda', play(-1)), button('Direita', play(1)), button('Os dois', play(0))))
  dialog.addEventListener('close', () => context.close())
}

async function media(constraints, what) {
  try {
    return await navigator.mediaDevices.getUserMedia(constraints)
  } catch (error) {
    throw new Error(error.name === 'NotAllowedError' ? `Permita o uso ${what} para fazer este teste.` : `Não consegui abrir o teste ${what}.`, { cause: error })
  }
}

export async function microphone({ sheet, h }) {
  const stream = await media({ audio: true }, 'do microfone')
  const context = new AudioContext()
  const analyser = context.createAnalyser()
  context.createMediaStreamSource(stream).connect(analyser)
  const samples = new Float32Array(analyser.fftSize)
  const level = h('div', { style: 'width:0%' })
  const heard = h('p', { class: 'mt-3', role: 'status' }, 'Fale alguma coisa.')
  const timer = setInterval(() => {
    analyser.getFloatTimeDomainData(samples)
    const volume = Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length)
    level.style.width = `${Math.min(100, volume * 400)}%`
    if (volume > 0.04 && heard.textContent !== 'O microfone está captando.') heard.textContent = 'O microfone está captando.'
  }, 80)
  const { dialog } = sheet('Microfone', h('div', { class: 'barra' }, level), heard)
  dialog.addEventListener('close', () => {
    clearInterval(timer)
    stream.getTracks().forEach((track) => track.stop())
    context.close()
  })
}

export async function camera({ sheet, button, h }) {
  let side = 'environment'
  let stream = await media({ video: { facingMode: side } }, 'da câmera')
  const video = h('video', { autoplay: true, playsinline: true })
  video.muted = true
  video.srcObject = stream
  const stop = () => stream.getTracks().forEach((track) => track.stop())
  const turn = async () => {
    side = side === 'user' ? 'environment' : 'user'
    stop()
    stream = await media({ video: { facingMode: side } }, 'da câmera')
    if (!dialog.open) return stop()
    video.srcObject = stream
  }
  const { dialog } = sheet('Câmera', video, h('div', { class: 'acoes' }, button('Trocar de câmera', turn, { icon: 'restore' })))
  dialog.addEventListener('close', stop)
}

export function vibration({ toast }) {
  toast(navigator.vibrate?.([200, 150, 200, 150, 200]) ? 'O celular deve vibrar três vezes.' : 'Este aparelho não vibra.')
}

export function motion({ sheet, h }) {
  const ball = h('div', { class: 'bolha' })
  const text = h('p', { class: 'mt-3', role: 'status' }, 'Incline o celular. A bolinha deve acompanhar.')
  let felt = false
  const move = ({ beta, gamma }) => {
    if (beta === null || gamma === null) return
    felt = true
    const limit = (value) => Math.max(-90, Math.min(90, value * 2))
    ball.style.transform = `translate(${limit(gamma)}px, ${limit(beta)}px)`
  }
  const timer = setTimeout(() => { if (!felt) text.textContent = 'Nenhum movimento chegou. Este aparelho pode não ter o sensor.' }, 3000)
  addEventListener('deviceorientation', move)
  const { dialog } = sheet('Movimento', h('div', { class: 'nivel' }, ball), text)
  dialog.addEventListener('close', () => { clearTimeout(timer); removeEventListener('deviceorientation', move) })
}
