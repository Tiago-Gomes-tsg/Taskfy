// Como um texto em português do Brasil soa. As regras são as de taskfy/integrations/speech/letters.py, na mesma ordem.
import DATA from './robo.json' with { type: 'json' }

const VOWELS = 'aeiouáéíóúâêôãõũàü'
const PLAIN = Object.fromEntries([...'áéíóúâêôãõũàü'].map((letter, index) => [letter, 'aeiouaeoaouau'[index]]))
const STRONG = 'áéíóúâêô'
const WEAK = new Set(DATA.weak)
const STOPS = new Set('pbtdkg')
const VOICED = new Set(['b', 'd', 'g', 'v', 'z', 'Z', 'm', 'n', 'l', 'r', 'R', 'J', 'L', 'dZ'])

// Números

const UNITS = 'zero um dois três quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove'.split(' ')
const TENS = 'vinte trinta quarenta cinquenta sessenta setenta oitenta noventa'.split(' ')
const HUNDREDS = 'cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos'.split(' ')
const SCALES = [['', ''], ['mil', 'mil'], ['milhão', 'milhões'], ['bilhão', 'bilhões'], ['trilhão', 'trilhões']]
const MONTHS = 'janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro'.split(' ')
const ORDINALS = 'primeiro segundo terceiro quarto quinto sexto sétimo oitavo nono décimo'.split(' ')
const SIGNS = [['%', ' por cento'], ['°c', ' graus'], ['º', ''], ['ª', ''], ['°', ' graus'], ['&', ' e '], ['+', ' mais '], ['=', ' igual a '], ['@', ' arroba '], ['#', ' '], ['/', ' '], ['$', ' ']]
const UNIT_NAMES = {
  'km/h': 'quilômetros por hora', km: 'quilômetros', kg: 'quilos', cm: 'centímetros', mm: 'milímetros', m: 'metros', g: 'gramas', min: 'minutos',
  gb: 'gigabáites', mb: 'megabáites', kb: 'quilobáites', tb: 'terabáites', h: 'horas', s: 'segundos', ms: 'milissegundos', x: 'vezes',
}
const SPELLED = Object.fromEntries('á bê cê dê é éfi gê agá í jóta cá éli êmi êni ó pê quê érri éssi tê u vê dábliu xis ípsilon zê'.split(' ')
  .map((name, index) => ['abcdefghijklmnopqrstuvwxyz'[index], name]))

function hundreds(number, she) {
  if (number === 100) return 'cem'
  const parts = []
  if (number >= 100) {
    const word = HUNDREDS[Math.trunc(number / 100) - 1]
    parts.push(she && number >= 200 ? word.replace('os', 'as') : word)
    number %= 100
  }
  if (number >= 20) {
    parts.push(TENS[Math.trunc(number / 10) - 2])
    number %= 10
  }
  if (number || !parts.length) parts.push(she && number === 1 ? 'uma' : she && number === 2 ? 'duas' : UNITS[number])
  return parts.join(' e ')
}

/** Um número inteiro em palavras. Um muito longo, ou que começa com zero, é lido algarismo por algarismo. */
export function number(digits, she = false) {
  if (digits.length > 15 || (digits.length > 1 && digits[0] === '0')) return [...digits].map((digit) => UNITS[Number(digit)]).join(' ')
  const value = Number(digits)
  if (value < 1000) return hundreds(value, she)
  const parts = []
  for (let scale = 4; scale >= 0; scale -= 1) {
    const part = Math.trunc(value / 1000 ** scale) % 1000
    if (!part) continue
    const name = SCALES[scale][part > 1 ? 1 : 0]
    parts.push([scale === 1 && part === 1 ? name : `${hundreds(part, she && scale < 2)} ${name}`.trim(), part])
  }
  let text = parts[0][0]
  for (const [words, part] of parts.slice(1)) {
    text += (words === parts.at(-1)[0] && (part < 101 || part % 100 === 0) ? ' e ' : ' ') + words
  }
  return text
}

/** Se o que se conta é feminino: duas tarefas, dois dias. */
function isShe(rest) {
  const word = /^\s+([a-zà-ü]+)/.exec(rest)?.[1]
  return Boolean(word) && /(a|as|ções|ção|dades|vezes)$/.test(word) && !/^(dias?|mapas?|temas?|programas?|sistemas?|problemas?|para|da|na|a|as)$/.test(word)
}

function amount(whole, part, short, after) {
  const digits = whole.replaceAll('.', '')
  let unit = UNIT_NAMES[short] ?? ''
  let text = number(digits, isShe(unit ? ` ${unit}` : after))
  if (part) text += ` vírgula ${number(part)}`
  if (digits === '1' && !part) unit = unit === 'vezes' ? 'vez' : unit.replaceAll('s por', ' por').replace(/s$/, '')
  return ` ${text} ${unit} `
}

function money(whole, cents) {
  const digits = whole.replaceAll('.', '')
  const text = `${number(digits)} ${digits === '1' ? 'real' : 'reais'}`
  return Number(cents) ? ` ${text} e ${number(cents.replace(/^0+/, ''))} centavos ` : ` ${text} `
}

function hour(hours, minutes) {
  const text = `${number(String(Number(hours)), true)} ${Number(hours) === 1 ? 'hora' : 'horas'}`
  return Number(minutes) ? ` ${text} e ${number(String(Number(minutes)))} ` : ` ${text} `
}

function date(days, months, year) {
  const [day, month] = [Number(days), Number(months)]
  if (!(day >= 1 && day <= 31 && month >= 1 && month <= 12)) return ` ${number(String(day))} ${number(String(month))} `
  return ` ${day === 1 ? 'primeiro' : number(String(day))} de ${MONTHS[month - 1]}${year ? ` de ${number(year)}` : ''} `
}

function ordinal(digits, mark) {
  const value = Number(digits)
  const word = value >= 1 && value <= 10 ? ORDINALS[value - 1] : number(digits)
  return mark === 'ª' && value <= 10 ? word.replace(/o$/, 'a') : word
}

/** PC, IA e GPT são lidos letra por letra. TASKFY em maiúsculas é uma palavra. */
function capitals(text) {
  const word = text.toLowerCase()
  if (Object.hasOwn(DATA.said_as, word) || WEAK.has(word) || Object.hasOwn(UNIT_NAMES, word)) return text
  return word.length <= 2 || !/[aeiou]/.test(word) ? [...word].map((letter) => SPELLED[letter]).join('-') : text
}

// O \b do JavaScript não conhece letras com acento.
const FROM = '(?<![\\p{L}\\p{N}_])'
const TO = '(?![\\p{L}\\p{N}_])'
const rule = (source) => new RegExp(source, 'gu')
const CAPITALS = rule(`${FROM}[A-Z]{2,5}${TO}`)
const DATE = rule(`${FROM}(\\d{1,2})/(\\d{1,2})(?:/(\\d{4}))?${TO}`)
const HOUR = rule(`${FROM}(\\d{1,2})(?::(\\d{2})(?::\\d{2})?|h(\\d{2})?)${TO}`)
const ORDINAL = rule(`${FROM}(\\d{1,4})([ºª])`)
const AMOUNT = rule(`(\\d+(?:\\.\\d{3})*)(?:[,.](\\d+))?(?:\\s?(${Object.keys(UNIT_NAMES).sort((a, b) => b.length - a.length).join('|')})${TO})?`)

/** Só sobram letras e pausas. */
export function inWords(text) {
  text = text.normalize('NFC')
  if (text !== text.toUpperCase()) text = text.replace(CAPITALS, capitals)
  text = text.toLowerCase().replaceAll('wi-fi', 'wifi').replaceAll('e-mail', 'email')
  text = text.replace(/r\$\s*(\d+(?:\.\d{3})*)(?:,(\d{1,2}))?/g, (_, whole, cents) => money(whole, cents ?? ''))
  text = text.replace(DATE, (_, day, month, year) => date(day, month, year))
  text = text.replace(HOUR, (_, hours, one, other) => hour(hours, one ?? other ?? ''))
  text = text.replace(ORDINAL, (_, digits, mark) => ordinal(digits, mark))
  text = text.replace(/(?<![\p{L}\p{N}_])-(?=\d)/gu, ' menos ')
  text = text.replace(AMOUNT, (all, whole, part, unit, at, from) => amount(whole, part, unit, from.slice(at + all.length)))
  for (const [sign, words] of SIGNS) text = text.replaceAll(sign, words)
  text = text.replace(/\s[-–—]\s|[():–—\n]/g, ', ').replaceAll('…', '.')
  return text.replace(/[^a-zà-üç.,;!?]+/g, ' ')
}

// Palavras

const isLetterVowel = (letter) => Boolean(letter) && VOWELS.includes(letter)

/** Onde cada sílaba tem a vogal, e quantas letras ela ocupa com a semivogal depois. */
function nuclei(word) {
  const found = []
  let at = 0
  while (at < word.length) {
    const [letter, following, rest] = [word[at], word[at + 1] ?? '', word.slice(at + 2)]
    if (!isLetterVowel(letter) || (letter === 'u' && at && 'qg'.includes(word[at - 1]) && isLetterVowel(following))) {
      at += 1
      continue
    }
    let size = 1
    if (['ão', 'ãe', 'õe'].includes(letter + following) || (letter + following === 'ao' && ['', 's'].includes(rest))) size = 2
    else if (following && 'iu'.includes(following) && !'íú'.includes(letter) && (PLAIN[letter] ?? letter) !== following) {
      const apart = rest.startsWith('nh') || /^[mnrlz]($|[^aeiouáéíóúâêôãõh])/.test(rest) || ['u', 'us', 'ram'].includes(rest)
        || (letter === 'i' && following === 'u' && !['', 's'].includes(rest))
      size = apart ? 1 : 2
    }
    found.push([at, size])
    at += size
  }
  return found
}

function strongOf(word, all) {
  const marked = all.findIndex(([at]) => STRONG.includes(word[at]))
  if (marked >= 0) return marked
  const last = all.length - 1
  if ('ãõ'.includes(word[all[last][0]])) return last
  return last && all[last][1] !== 2 && /([aeo]s?|am|em|ens)$/.test(word) ? last - 1 : last
}

/** Se um "e" ou "o" forte sem acento é aberto. A escrita não conta, então valem as terminações mais comuns. */
function quality(word, at) {
  if (Object.hasOwn(DATA.quality, word)) return DATA.quality[word]
  return DATA.open[word[at]].includes(word.slice(at)) ? word[at].toUpperCase() : word[at]
}

const known = new Map()
export function wordSounds(word) {
  if (!known.has(word)) {
    if (known.size > 4000) known.clear()
    known.set(word, spell(word))
  }
  return known.get(word)
}

function spell(word) {
  if (Object.hasOwn(DATA.said_as, word)) word = DATA.said_as[word]
  const all = nuclei(word)
  if (!all.length) return [...word].filter((letter) => SPELLED[letter]).flatMap((letter) => wordSounds(SPELLED[letter]))
  const strong = WEAK.has(word) ? -1 : strongOf(word, all)
  const starts = new Map(all.map(([at, size], index) => [at, [index, size]]))
  const out = []
  const soft = (letter) => Boolean(letter) && 'eiéíê'.includes(letter)
  let at = 0
  while (at < word.length) {
    const [letter, following, third] = [word[at], word[at + 1] ?? '', word[at + 2] ?? '']
    if (starts.has(at)) {
      const [index, size] = starts.get(at)
      at += vowel(word, at, size, index === strong, index === all.length - 1, out)
      continue
    }
    let step = 1
    if (letter === following && !'rs'.includes(letter) && !(letter === 'c' && soft(third))) {
      at += 1
      continue
    }
    if (letter === 'u') {
      if (('gq'.includes(word[at - 1]) && 'aoáóâôã'.includes(following)) || DATA.loud_u.some((part) => word.includes(part))) out.push('w')
    } else if (letter === 'c') {
      if (following === 'h') {
        out.push('S')
        step = 2
      } else if (soft(following) || following === 'y') out.push('s')
      else if (following !== 'k') out.push('k')
    } else if (letter === 'ç') out.push('s')
    else if (letter === 'g') out.push(soft(following) || following === 'y' ? 'Z' : 'g')
    else if (letter === 'j') out.push('Z')
    else if (letter === 'q' || letter === 'k') out.push('k')
    else if ('nl'.includes(letter) && following === 'h') {
      out.push(letter === 'n' ? 'J' : 'L')
      step = 2
    } else if (letter === 'l') out.push(isLetterVowel(following) || following === 'y' ? 'l' : 'w')
    else if (letter === 'r') {
      if (following === 'r') step = 2
      out.push(following === 'r' || at === 0 || 'nls'.includes(word[at - 1]) ? 'R' : 'r')
    } else if (letter === 's') {
      if (following === 'h') {
        out.push('S')
        step = 2
      } else if (following === 's' || (following === 'c' && soft(third)) || following === 'ç') {
        out.push('s')
        step = 2
      } else out.push(at && isLetterVowel(word[at - 1]) && isLetterVowel(following) ? 'z' : 's')
    } else if (letter === 'z') out.push(at === word.length - 1 ? 's' : 'z')
    else if (letter === 'x') {
      if (at === word.length - 1) out.push('k', 's')
      else if (following === 'c' && soft(third)) {
        out.push('s')
        step = 2
      } else if (!isLetterVowel(following)) out.push('s')
      else out.push(/^(in|co)?e$/.test(word.slice(0, at)) ? 'z' : 'S')
    } else if (letter === 'p' && following === 'h') {
      out.push('f')
      step = 2
    } else if (letter === 't' && following === 'h') {
      out.push('t')
      step = 2
    } else if (letter === 'w') out.push('w')
    else if (letter === 'y') out.push(isLetterVowel(following) ? 'j' : 'i')
    else if ('bdfmnptv'.includes(letter)) out.push(letter)
    at += step
  }
  return settle(out)
}

/** Junta uma vogal, com a semivogal e o nariz do "m" ou "n" depois dela. Devolve quantas letras ela levou. */
function vowel(word, at, size, strong, last, out) {
  const [letter, rest] = [word[at], word.slice(at + size)]
  const plain = PLAIN[letter] ?? letter
  const mark = strong ? "'" : ''
  if (size === 2) {
    const glide = 'uo'.includes(word[at + 1]) ? 'w' : 'j'
    if ('ãõũ'.includes(letter)) out.push(`${mark}${plain}~`, `${glide}~`)
    else out.push(mark + ('éó'.includes(letter) ? plain.toUpperCase() : plain), glide)
    return size
  }
  const closed = /^[mn]($|[^aeiouáéíóúâêôãõũàhmn])/.test(rest)
  if ('ãõ'.includes(letter) || closed) {
    out.push(`${mark}${plain}~`)
    if (!closed) return 1
    const ending = rest.slice(1)
    if (['', 's'].includes(ending) && plain === 'e') out.push('j~')
    else if (ending === '' && plain === 'a' && !strong) out.push('w~')
    else if (ending && 'pbtdkgcq'.includes(ending[0]) && !(ending[0] === 'c' && ending[1] && 'eiéíê'.includes(ending[1]))) {
      out.push('pb'.includes(ending[0]) ? 'm' : 'td'.includes(ending[0]) ? 'n' : 'N')
    }
    return 2
  }
  const final = last && ['', 's'].includes(rest)
  const nose = Boolean(rest) && 'mn'.includes(rest[0])
  let sound = plain
  if ('éó'.includes(letter)) sound = plain.toUpperCase()
  else if ('êôíúü'.includes(letter)) sound = plain
  else if (plain === 'a') sound = letter === 'â' || (!strong && final) || (strong && nose && letter === 'a') ? 'A' : 'a'
  else if (strong && 'eo'.includes(letter)) sound = nose && !Object.hasOwn(DATA.quality, word) ? letter : quality(word, at)
  else if (!strong && final && 'eo'.includes(letter)) sound = letter === 'e' ? 'i' : 'u'
  else if (!strong && at === 0 && letter === 'e' && /^(s|x)[^aeiouáéíóúâêôãõ]/.test(rest)) sound = 'i'
  out.push(mark + sound)
  return 1
}

const bare = (sound) => sound.replace(/^'/, '')

/** O que os vizinhos mudam: um "i" curto onde falta vogal, "t" e "d" antes de "i", e o "s" que ganha voz. */
function settle(sounds) {
  const out = []
  if (sounds.length > 1 && sounds[0] === 's' && (STOPS.has(sounds[1]) || 'mnfl'.includes(sounds[1]))) out.push('I')
  sounds.forEach((sound, index) => {
    const after = sounds[index + 1] ?? ''
    if (sound === 's' && VOICED.has(after)) sound = 'z'
    if (sound === 'i' && out.at(-1) === 'i') return
    out.push(sound)
    if ((STOPS.has(sound) || sound === 'f' || sound === 'v') && !(bare(after) in DATA.vowels) && after !== 'l' && after !== 'r') out.push('I')
  })
  return out.map((sound, index) => {
    const before = index + 1 < out.length && ['i', 'I', 'i~', 'j'].includes(bare(out[index + 1]))
    return before && sound === 't' ? 'tS' : before && sound === 'd' ? 'dZ' : sound
  })
}

/** O texto todo. Um espaço separa as palavras, e cada pausa é a própria pontuação. */
export function sounds(text) {
  const out = []
  const pause = (mark) => mark in DATA.pauses
  for (const piece of inWords(text).match(/[a-zà-üç]+|[.,;!?]/g) ?? []) {
    if (pause(piece)) {
      if (out.length && !pause(out.at(-1))) out.push(piece)
      continue
    }
    const found = wordSounds(piece)
    if (!found.length) continue
    if (out.length && !pause(out.at(-1))) out.push(' ')
    out.push(...found)
  }
  if (out.length && !pause(out.at(-1))) out.push('.')
  return out
}
