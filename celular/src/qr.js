// Lê um QR code com a câmera. Nada é gravado, e o leitor só é carregado quando a pessoa usa.
import { h, sheet } from './tela.js'

export async function scan() {
  const { default: jsQR } = await import('jsqr')
  let stream
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 } } })
  } catch (error) {
    throw new Error(error.name === 'NotAllowedError' ? 'Permita o uso da câmera ou digite o código.' : 'Não consegui abrir a câmera. Digite o código.', { cause: error })
  }
  const video = h('video', { autoplay: true, playsinline: true })
  video.muted = true
  video.srcObject = stream
  const canvas = document.createElement('canvas')
  const context = canvas.getContext('2d', { willReadFrequently: true })
  return new Promise((resolve) => {
    let text = null
    const { dialog } = sheet('Ler o QR code', h('div', { class: 'leitor-qr' }, video), h('p', { class: 'dica mt-2' }, 'Aponte para o QR code que aparece no computador, em Aparelhos.'))
    const timer = setInterval(() => {
      if (!video.videoWidth) return
      const scale = Math.min(1, 800 / Math.max(video.videoWidth, video.videoHeight))
      canvas.width = Math.round(video.videoWidth * scale)
      canvas.height = Math.round(video.videoHeight * scale)
      context.drawImage(video, 0, 0, canvas.width, canvas.height)
      const { data, width, height } = context.getImageData(0, 0, canvas.width, canvas.height)
      const found = jsQR(data, width, height)?.data
      if (!found?.startsWith('taskfy://')) return
      text = found
      dialog.close()
    }, 200)
    dialog.addEventListener('close', () => {
      clearInterval(timer)
      stream.getTracks().forEach((track) => track.stop())
      resolve(text)
    })
  })
}
