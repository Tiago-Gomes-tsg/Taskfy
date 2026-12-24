// O que a proteção deste celular quer dizer. O Android conta os fatos, em Protecao.java, e nada é mudado aqui.
// As conclusões seguem o formato de taskfy/core/cyber/protection.py.
import { readText } from './internet.js'

const ORDER = ['bad', 'warn', 'ok', 'unknown']
const DAY = 86_400_000
// Aplicativos do próprio Android e dos fabricantes usam estes acessos para funcionar.
const SYSTEM = /^(android|com\.(google|android|samsung|sec|miui|xiaomi|motorola|oneplus|oppo|coloros|realme|asus|sonymobile|lge|huawei|hihonor|transsion))(\.|$)/

const some = (names) => names.slice(0, 3).join(', ') + (names.length > 3 ? ` e mais ${names.length - 3}` : '')

function access(key, title, names, why, advice) {
  if (!Array.isArray(names)) return { key, title, state: 'unknown', value: 'não foi possível verificar', why }
  const others = names.filter((name) => !SYSTEM.test(name))
  if (others.length) return { key, title, state: 'warn', value: some(others), why, advice }
  return { key, title, state: 'ok', value: names.length ? 'só aplicativos do Android ou do fabricante' : 'nenhum', why }
}

export function evaluate(facts, now = new Date()) {
  const checks = []
  const add = (key, title, state, value, why, advice = '') => checks.push({ key, title, state, value, why, advice: state === 'ok' ? '' : advice })
  add('security', 'Bloqueio de tela', facts.lock ? 'ok' : 'bad', facts.lock ? 'com senha, PIN ou padrão' : 'sem senha',
    'É a primeira barreira se o celular for perdido ou roubado. A criptografia dos dados também depende dela.', 'Crie um PIN de 6 números ou uma senha.')
  const days = Math.floor((now - Date.parse(`${facts.patch}T00:00:00Z`)) / DAY)
  add('update', 'Correções de segurança', Number.isNaN(days) ? 'unknown' : days > 270 ? 'bad' : days > 120 ? 'warn' : 'ok',
    Number.isNaN(days) ? 'não foi possível verificar' : `de ${facts.patch.split('-').reverse().join('/')}`,
    'O Google publica correções todo mês, e cada fabricante demora um tempo para entregar. Falhas já corrigidas são as mais usadas em ataques.',
    'Procure uma atualização. Se não houver mais, evite usar este celular para banco.')
  const encrypted = { 0: 'unknown', 1: 'bad', 3: 'ok', 4: 'ok', 5: 'ok' }[facts.encryption] ?? 'unknown'
  add('encryption', 'Criptografia', encrypted, { ok: 'ligada', bad: 'desligada', unknown: 'não foi possível verificar' }[encrypted],
    'Sem criptografia, quem abrir o aparelho lê a memória sem saber a sua senha.', 'Ligue em Segurança, Criptografia.')
  add('developer', 'Depuração USB', facts.debugging ? 'warn' : 'ok', facts.debugging ? 'ligada' : 'desligada',
    'Deixa um computador ligado pelo cabo instalar aplicativos e copiar dados, depois que você autoriza. Só serve para programar.',
    'Desligue nas Opções do desenvolvedor quando não estiver usando.')
  checks.push(access('accessibility', 'Quem controla a tela', facts.accessibility,
    'Um aplicativo com acesso de acessibilidade lê a tela e toca nos botões por você. É o acesso que os vírus de banco no Android mais pedem.',
    'Confira se você conhece cada um e desligue os outros.'))
  checks.push(access('notifications', 'Quem lê as notificações', facts.listeners,
    'Quem lê as notificações vê também os códigos de confirmação de banco e de contas.', 'Deixe só os que você reconhece, como o de um relógio.'))
  if (facts.wifi !== undefined) {
    const name = { 0: 'rede aberta, sem senha', 1: 'WEP, já quebrado', 2: 'WPA2', 3: 'WPA2 de empresa', 4: 'WPA3', 5: 'WPA3 de empresa', 6: 'rede aberta com criptografia', 9: 'WPA3 de empresa' }[facts.wifi]
    add('wifi', 'Proteção do Wi-Fi', !name ? 'unknown' : facts.wifi < 2 ? 'bad' : 'ok', name ?? 'não foi possível verificar',
      'Numa rede aberta, quem está por perto capta tudo o que passar sem criptografia.', 'Evite entrar em contas nesta rede ou use os dados móveis.')
  }
  return checks.sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state))
}

/** O que nenhum aplicativo consegue conferir por você. */
export const TIPS = [
  ['sources', 'Instalar de fora da loja', 'Para instalar o Taskfy, você deixou o navegador ou o gerenciador de arquivos instalar aplicativos. Desligue essa permissão depois.'],
  ['apps', 'Permissões dos aplicativos', 'Tire câmera, microfone, localização e SMS de quem não precisa. Remova o que você não usa.'],
  [null, 'Play Protect', 'Na Play Store, toque na sua foto e em Play Protect. Ele procura aplicativos maliciosos, até os instalados de fora da loja.'],
  [null, 'Duas etapas nas contas', 'Ligue a confirmação em duas etapas no Google, no WhatsApp e no banco. Prefira um aplicativo de códigos ao SMS.'],
  [null, 'Chip e aparelho', 'Coloque um PIN no chip e ative o Localizador do Google. Anote o IMEI, que aparece ao ligar para *#06#.'],
  [null, 'Links e ligações', 'Banco não pede senha, código nem instalação de aplicativo por mensagem ou ligação. Desligue e ligue você para o número do cartão.'],
]

// Testar senha: as contas de taskfy/core/cyber/reading.py

const COMMON = new Set(['123456', '123456789', '12345678', 'senha', 'senha123', 'password', 'qwerty', 'brasil', 'flamengo', 'corinthians', 'admin', 'abc123', '111111', 'iloveyou', 'mudar123'])
const YEAR = 31_557_600

function span(seconds) {
  for (const [size, one, many] of [[YEAR * 1e9, '', 'bilhões de anos'], [YEAR, 'ano', 'anos'], [86_400, 'dia', 'dias'], [3600, 'hora', 'horas'], [60, 'minuto', 'minutos']]) {
    if (seconds < size) continue
    const amount = seconds / size
    if (!one && amount >= 1000) return 'mais tempo que a idade do universo'
    return amount < 1.5 && one ? `1 ${one}` : `${Math.round(amount).toLocaleString('pt-BR', { useGrouping: 'always' })} ${many}`
  }
  return 'menos de um minuto'
}

export function strength(text) {
  const letters = [...text]
  const alphabet = [[/[a-z]/, 26], [/[A-Z]/, 26], [/\d/, 10], [/[^a-zA-Z0-9]/, 33]].reduce((sum, [pattern, size]) => sum + (pattern.test(text) ? size : 0), 0)
  const bits = alphabet ? letters.length * Math.log2(alphabet) : 0
  const weak = COMMON.has(text.toLowerCase()) || new Set(letters).size <= 2
  return {
    state: weak || bits < 50 ? 'bad' : bits < 72 ? 'warn' : 'ok',
    value: weak ? 'está nas listas mais usadas' : `${Math.round(bits)} bits, até ${span(2 ** Math.min(bits, 1000) / 2 / 1e10)} se for sorteada`,
  }
}

/** Quantas vezes a senha apareceu em vazamentos. Só 5 letras do SHA-1 dela saem do celular. */
export async function timesLeaked(text) {
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-1', new TextEncoder().encode(text)))
  const hash = [...digest].map((byte) => byte.toString(16).padStart(2, '0')).join('').toUpperCase()
  const { text: lines } = await readText(`https://api.pwnedpasswords.com/range/${hash.slice(0, 5)}`)
  const found = lines.split(/\r?\n/).find((line) => line.startsWith(`${hash.slice(5)}:`))
  return found ? Number(found.split(':')[1]) : 0
}
