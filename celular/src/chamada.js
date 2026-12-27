// Chamar a IA por voz com o aplicativo fora da tela. Quem ouve a frase é EscutaService.java, dentro do aparelho.
import { listenNext } from './fala.js'
import * as estado from './olho/estado.js'
import { ponte } from './ponte.js'
import { computer } from './telas/agente.js'

export const FACTS = [
  'Quem espera a frase é um detector dentro do celular, sem internet. Nada é gravado, e o seu pacote de dados só é usado depois da chamada, quando a IA responde.',
  'O microfone fica ligado e gasta bateria. Enquanto outro aplicativo grava ou você está em uma ligação, ela pode não ouvir.',
  'Com a tela bloqueada, ela mostra um aviso para você tocar. Depois de reiniciar o celular, abra o Taskfy uma vez.',
]

/** Abre uma conversa nova, que já começa ouvindo. */
export function answer(open = (address) => {
  if (location.hash === address) window.dispatchEvent(new HashChangeEvent('hashchange'))
  else location.hash = address
}) {
  listenNext()
  open(`#/conversa/${computer().id}/nova`)
}

export function start() {
  // Um microfone por vez, e ela não atende à própria voz.
  let held = false
  estado.watch(() => {
    const busy = ['listening', 'speaking'].includes(estado.now.state)
    if (busy !== held) ponte.wakeHold(held = busy)
  })
  ponte.onWake(() => answer())
}
