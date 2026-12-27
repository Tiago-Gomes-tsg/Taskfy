// Chamar a IA por voz com o aplicativo fora da tela. Quem ouve a frase é EscutaService.java, dentro do aparelho.
import { listenNext } from './fala.js'
import * as estado from './olho/estado.js'
import { ponte } from './ponte.js'
import { computer } from './telas/agente.js'

export const FACTS = [
  'Quem espera a frase é um detector dentro do celular, sem internet. Nada é gravado, e o seu pacote de dados só é usado depois da chamada, quando a IA responde.',
  'O Android mostra a marca do microfone enquanto ele está ligado. O “Ok Google” não mostra porque usa um circuito próprio do aparelho, que o Android só libera para aplicativos que já vêm com o sistema.',
  'Com a bateria em 15% ou menos o microfone descansa, a não ser na tomada. Enquanto outro aplicativo grava ou você está em uma ligação, ela pode não ouvir.',
  'Com a tela bloqueada, ela mostra um aviso para você tocar. Depois de reiniciar o celular, abra o Taskfy uma vez.',
]

export const WHEN = [['tela', 'Com a tela acesa ou carregando'], ['tomada', 'Só carregando'], ['sempre', 'Sempre (gasta mais)']]

/** O que ela gastou desde que foi ligada, em palavras. */
export function spentText({ since, open, work }) {
  if (!since) return 'Ainda não há o que contar.'
  const long = (minutes) => (minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`)
  return `Em ${long(since)}, o microfone ficou ligado ${long(open)} e o processador trabalhou ${work < 60 ? `${work} s` : long(Math.round(work / 60))}.`
}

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
