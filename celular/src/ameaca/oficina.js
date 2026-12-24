// Faz a música fora da tela, para o olho e os botões não pararem enquanto ela é feita.
import { compose } from './compor.js'

self.onmessage = ({ data }) => {
  const parts = compose(data)
  self.postMessage(parts, parts.map((part) => part.buffer))
}
