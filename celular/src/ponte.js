// O que o navegador não faz sozinho: conexões conferidas pelo certificado e arquivos no aparelho.
import { Capacitor, registerPlugin, SystemBars } from '@capacitor/core'

const native = Capacitor.isNativePlatform() ? registerPlugin('TaskfyLink') : null

async function call(method, options = {}) {
  if (native) return native[method](options)
  const response = await fetch(`/__ponte/${method}`, { method: 'POST', body: JSON.stringify(options) })
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || 'O outro aparelho não respondeu.')
  return result
}

export const ponte = {
  native: Boolean(native),
  see: (options) => call('see', options),
  request: (options) => call('request', options),
  find: async () => (await call('find')).devices,
  streamUrl: async (options) => (await call('streamUrl', options)).url,
  download: (options) => call('download', options),
  downloads: async () => (await call('downloads')).files,
  localUrl: async (sha256) => (await call('localUrl', { sha256 })).url,
  remove: (sha256) => call('remove', { sha256 }),
  store: (options) => call('store', options),
  send: (options) => call('send', options),
  // `to`: gallery, share ou view. Devolve se deu para fazer.
  deliver: async (sha256, to) => (await call('deliver', { sha256, to })).done,
  protection: () => call('protection'),
  settings: (page) => call('settings', { page }),
  // Sites e servidores que a pessoa adicionou. `login` só vai ao servidor dele.
  web: (options) => call('web', options),
  webUrl: async (options) => (await call('webUrl', options)).url,
  webDownload: async (options) => (await call('webDownload', options)).sha256,
  // Abre o site para a pessoa entrar e espera a volta. `{port}` no endereço vira a porta aberta.
  signIn: (options) => call('signIn', options),
  cancelSignIn: () => call('cancelSignIn'),
  onProgress: (listener) => native?.addListener('progress', listener),
  health: () => call('health'),
  // A música continua com a tela apagada, com os botões do sistema. No navegador não há o que fazer.
  playing: (state) => native?.playing(state).catch(() => {}),
  stopped: () => native?.stopped(),
  onMedia: (listener) => native?.addListener('media', listener),
  // Só no aplicativo: o navegador mandaria a voz para a internet.
  voice: Boolean(native),
  hear: async () => (await call('hear')).text,
  stopHearing: (forget = false) => call('stopHearing', { forget }),
  // `tone` muda o tom, a velocidade e o volume, de 0 a 1 ou mais. Só o modo ameaça usa.
  say: (text, voice = '', tone = {}) => call('say', { text, voice, ...tone }),
  // As vozes em português que funcionam sem internet: [{ name, female }].
  voices: async () => (await call('voices')).voices,
  hush: () => call('hush'),
  onVoice: (listener) => native?.addListener('voice', listener),
  bars: (light) => native && SystemBars.setStyle({ style: light ? 'LIGHT' : 'DARK' }).catch(() => {}),
}
