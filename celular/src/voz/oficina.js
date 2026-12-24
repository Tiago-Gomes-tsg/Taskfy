// Faz a voz fora da tela, para o olho e os botões não pararem enquanto ela é feita.
import { speak } from './robo.js'

self.onmessage = ({ data: { id, marks, how } }) => {
  const sound = speak(marks, how)
  self.postMessage({ id, sound }, [sound.buffer])
}
