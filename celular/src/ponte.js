// O que o navegador não faz sozinho: conexões conferidas pelo certificado e arquivos no aparelho.
import { Capacitor, registerPlugin, SystemBars } from '@capacitor/core'

const native = Capacitor.isNativePlatform() ? registerPlugin('TaskfyLink') : null
const account = native && registerPlugin('TaskfyGoogle')
const ofGoogle = (method) => async (options = {}) => {
  if (!account) throw new Error('A conta do Google só conecta no aplicativo do celular.')
  return account[method](options)
}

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
  // Um endereço que leva bytes direto à página. O caminho vai em `p`.
  directUrl: async (options) => (await call('directUrl', options)).url,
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
  // O acesso à conta do Google, pedido ao Android: `access` devolve { token, scopes }, e `identity`, { name, sha1 }.
  google: { access: ofGoogle('access'), forget: ofGoogle('forget'), identity: ofGoogle('identity') },
  onProgress: (listener) => native?.addListener('progress', listener),
  health: () => call('health'),
  // O cofre do Android. Veja src/internet.js.
  seal: async (text) => (await call('seal', { text })).text,
  unseal: async (text) => (await call('unseal', { text })).text,
  // A ligação com o aplicativo fechado. `ask`: pede antes para mostrar o aviso fixo. Veja src/ligacao.js.
  linkSet: (choices, ask) => call('linkSet', { choices, ask }),
  linkState: () => call('linkState'),
  // Os avisos de prazo. `ask`: pede antes para mostrar notificações. Veja src/avisos.js.
  remindersSet: (list, ask) => call('remindersSet', { list, ask }),
  remindersState: () => call('remindersState'),
  remindersTest: () => call('remindersTest'),
  // O descanso da academia, só no aplicativo. Nulo para de contar. Veja src/descanso.js.
  restSet: (rest) => call('restSet', { rest }),
  // O cronômetro do cardio, só no aplicativo. Nulo para de contar. Veja src/cardio.js.
  cardioSet: (timer) => call('cardioSet', { timer }),
  // Os widgets da tela inicial. `kind`: dia ou foguinho. Veja src/widgets.js.
  widgetsSet: (list) => call('widgetsSet', { list }),
  widgetsState: () => call('widgetsState'),
  widgetsAdd: async (kind) => (await call('widgetsAdd', { kind })).done,
  onOpen: (listener) => native?.addListener('open', listener),
  // A música continua com a tela apagada, com os botões do sistema. No navegador não há o que fazer.
  playing: (state) => native?.playing(state).catch(() => {}),
  stopped: () => native?.stopped(),
  onMedia: (listener) => native?.addListener('media', listener),
  // Só no aplicativo: o navegador mandaria a voz para a internet.
  voice: Boolean(native),
  hear: async () => (await call('hear')).text,
  stopHearing: (forget = false) => call('stopHearing', { forget }),
  onVoice: (listener) => native?.addListener('voice', listener),
  // Chamar por voz com o aplicativo fora da tela. Veja src/chamada.js.
  wakeSet: (on) => call('wakeSet', { on }),
  wakeState: () => call('wakeState'),
  wakeWhen: (when) => call('wakeWhen', { when }),
  wakeSpent: () => call('wakeSpent'),
  wakeHold: (on) => native?.wakeHold({ on }).catch(() => {}),
  onWake: (listener) => native?.addListener('wake', listener),
  // A tela do celular não apaga enquanto a pessoa usa a do computador.
  awake: (on) => native?.awake({ on }).catch(() => {}),
  // Esconde as barras de cima e de baixo do Android.
  fullscreen: (on) => native?.fullscreen({ on }).catch(() => {}),
  // Se a internet de agora é cobrada por uso, como os dados móveis.
  metered: async () => Boolean(native && (await native.metered().catch(() => null))?.on),
  // Mostra a tela deste celular em um computador. O Android pergunta antes, toda vez.
  showScreen: (options) => call('showScreen', options),
  hideScreen: () => call('hideScreen'),
  screenState: () => call('screenState'),
  onScreen: (listener) => native?.addListener('screen', listener),
  bars: (light) => native && SystemBars.setStyle({ style: light ? 'LIGHT' : 'DARK' }).catch(() => {}),
}
