/** Um JPEG pequeno, que mostra bem e viaja rápido para o computador. O que a câmera anotou no arquivo, como o lugar, não vai. */
export async function small(file, side = 720, most = 400_000) {
  const picture = await createImageBitmap(file)
  const scale = Math.min(1, side / Math.max(picture.width, picture.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(picture.width * scale))
  canvas.height = Math.max(1, Math.round(picture.height * scale))
  const context = canvas.getContext('2d')
  context.fillStyle = '#fff' // Onde a imagem era transparente.
  context.fillRect(0, 0, canvas.width, canvas.height)
  context.drawImage(picture, 0, 0, canvas.width, canvas.height)
  picture.close()
  return [0.8, 0.6, 0.4].map((quality) => canvas.toDataURL('image/jpeg', quality)).find((text) => text.length < most) ?? null
}
