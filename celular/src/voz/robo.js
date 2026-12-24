// O sintetizador da voz dela, igual ao do PC (taskfy/integrations/speech/robot.py): nenhuma gravação e nenhuma voz do Android.
// Cada pulso da garganta passa pelas ressonâncias de uma boca, e o chiado de "s" ou "f" é ruído com a cor de cada som.
import { sounds } from './letras.js'
import DATA from './robo.json' with { type: 'json' }

export const RATE = DATA.rate
const { vowels: VOWELS, consonants: CONSONANTS, lengths: LENGTHS, pauses: PAUSES } = DATA
const WINDOW = 1024
const HISS = 256
const RUB = 0.33
const TILT = 800
const HIGHS = [[4150, 240], [5200, 320], [6600, 450], [7900, 550], [9300, 650]]
const LOUD = 26
const REST = [500, 1500, 2700]
const MIDDLE = 228
const { abs, cos, exp, floor, max, min, PI, sin, sqrt, tanh, trunc } = Math
const between = (low, value, high) => max(low, min(high, value))
const whole = (value) => trunc(value + 0.5)

/** Velocidade de 50 a 200 por cento, tom de 0 a 100, nível de robô de 0 a 100, e se ela está em modo ameaça. */
export function tone({ speed = 100, pitch = 50, robot = 100, threat = false } = {}) {
  const level = between(0, robot, 100) / 100
  const note = MIDDLE * 2 ** ((between(0, pitch, 100) - 50) / 70)
  const rate = between(50, speed, 200) / 100
  return { threat, metal: threat ? 0.6 : level, hertz: threat ? note * 0.45 : note, pace: threat ? rate * 0.88 : rate, mouth: threat ? 0.84 : 1.04 }
}

/** Os sons, cortados nas pausas maiores: a primeira frase toca enquanto as outras são feitas. */
export function pieces(text) {
  const out = [[]]
  for (const sound of sounds(text)) {
    out.at(-1).push(sound)
    if ('.!?;'.includes(sound) || (sound === ',' && out.at(-1).length > 60)) out.push([])
  }
  return out.filter((piece) => piece.length)
}

// O que a boca faz, uma linha por milésimo de segundo

function trackOf(marks, how) {
  const parts = []
  const hiss = []
  let clock = 0
  const add = (long, at, voice, { breath = 0, nose = 0, note = 0, noise = null } = {}) => {
    const size = max(4, whole(long))
    if (noise) hiss.push([clock, clock + size, noise])
    parts.push({ long: size, at, voice, breath, nose, note })
    clock += size
  }
  const pace = 1 / how.pace
  const { metal } = how
  const strong = (mark) => mark[0] === "'"
  const plain = (mark) => (strong(mark) ? mark.slice(1) : mark)
  const ending = marks.at(-1) in PAUSES ? marks.at(-1) : '.'
  const last = marks.findLastIndex(strong)
  const near = (index, step) => {
    for (let where = index + step; where >= 0 && where < marks.length && !(marks[where] in PAUSES); where += step) {
      if (VOWELS[plain(marks[where])]) return VOWELS[plain(marks[where])]
    }
    return null
  }
  const before = () => parts.at(-1)?.at ?? REST

  marks.forEach((mark, index) => {
    const name = plain(mark)
    const ends = index + 1 >= marks.length || marks[index + 1] in PAUSES
    // Uma pessoa desce ao longo da frase e se apoia nas vogais fortes. Um robô fica na mesma nota, e só o fim se mexe.
    let note = (1 - metal) * (2.5 - (4.5 * index) / marks.length + (strong(mark) ? 1.8 : 0))
    if (last >= 0 && index >= last) note += ({ '?': 4, ',': 1, '!': 1 }[ending] ?? -2) - (how.threat ? 2 : 0)
    if (mark in PAUSES) add(PAUSES[mark] * pace, before(), 0, { note })
    else if (mark === ' ') {
      if (metal > 0.15) add(20 * metal * pace, before(), 0, { note })
    } else if (VOWELS[name]) {
      const own = LENGTHS[name]
      let long = own ?? LENGTHS[strong(mark) ? 'stressed' : 'vowel']
      if (ends) long += 35
      const nose = name.endsWith('~') ? 1 : 0
      if (nose && !own) long += LENGTHS.nasal
      if (metal > 0.15 && !own) long += (100 - long) * 0.35 * metal
      const faint = !strong(mark) && !own && (ends || marks[index + 1] === ' ')
      add(long * pace, VOWELS[name], name === 'I' ? 0.6 : faint ? 0.72 : 1, { breath: 0.035, nose, note })
    } else {
      const shape = CONSONANTS[name]
      const beside = near(index, 1) ?? near(index, -1) ?? REST
      const place = name === 'R' ? beside[1] : beside[1] < 1200 ? 1150 : min(beside[1] + 250, 2650)
      const at = shape.at.map((value) => value || place)
      const long = shape.long * pace
      if (shape.way === 'stop') {
        add(long, at, (shape.hum ?? 0) * 0.5, { note })
        const slow = shape.puff > 40
        add(shape.puff * (slow ? pace : 1), at, shape.hum ? 0.25 : 0, { breath: slow ? 0 : 0.12, note, noise: shape.burst.map(([center, wide, loud]) => [center || place, wide, loud]) })
      } else if (shape.way === 'rub') add(long, at, shape.voice, { breath: shape.breath ?? 0, note, noise: shape.noise })
      else add(long, at, shape.voice, { nose: shape.way === 'hum' ? 2 : 0, note })
    }
  })
  add(30, before(), 0)
  const line = (of) => {
    const out = new Float64Array(clock)
    let from = 0
    for (const part of parts) {
      out.fill(of(part), from, from + part.long)
      from += part.long
    }
    return out
  }
  return { clock, hiss, line }
}

/** A média de `wide` milésimos em volta de cada um. */
function smooth(line, wide) {
  if (wide < 2) return line
  const half = trunc(wide / 2)
  const size = line.length
  const total = new Float64Array(size + wide + 1)
  for (let at = 0; at < size + wide; at += 1) total[at + 1] = total[at] + line[between(0, at - half - 1, size - 1)]
  const out = new Float64Array(size)
  // A primeira soma do PC já conta o primeiro valor, então a janela começa um depois.
  for (let at = 0; at < size; at += 1) out[at] = (total[at + wide + 1] - total[at + 1]) / wide
  return out
}

/** A transformada de Fourier, no lugar. `way` é 1 para voltar ao som. */
function fourier(re, im, way) {
  const size = re.length
  for (let at = 1, other = 0; at < size; at += 1) {
    let bit = size >> 1
    for (; other & bit; bit >>= 1) other ^= bit
    other ^= bit
    if (at < other) {
      [re[at], re[other]] = [re[other], re[at]];
      [im[at], im[other]] = [im[other], im[at]]
    }
  }
  const { cosines, sines } = circle(size)
  for (let half = 1; half < size; half *= 2) {
    const step = size / half / 2
    for (let from = 0; from < size; from += half * 2) {
      for (let k = 0; k < half; k += 1) {
        const c = cosines[k * step]
        const s = way * sines[k * step]
        const a = from + k
        const b = a + half
        const x = re[b] * c - im[b] * s
        const y = re[b] * s + im[b] * c
        re[b] = re[a] - x
        im[b] = im[a] - y
        re[a] += x
        im[a] += y
      }
    }
  }
}

const circles = new Map()
function circle(size) {
  if (!circles.has(size)) {
    const turn = (of) => Float64Array.from({ length: size / 2 }, (_, k) => of((2 * PI * k) / size))
    circles.set(size, { cosines: turn(cos), sines: turn(sin) })
  }
  return circles.get(size)
}

/** Multiplica o espectro por uma ressonância, ou divide. */
function resonate(re, im, center, band, divide = false) {
  const strong = (PI * band) ** 2 + (2 * PI * center) ** 2
  const line = (2 * PI * RATE) / WINDOW
  for (let bin = 0; bin < re.length; bin += 1) {
    const w = bin * line
    let x = (strong - w * w) / strong
    let y = (2 * PI * band * w) / strong
    if (!divide) {
      const size = x * x + y * y
      x /= size
      y /= -size
    }
    const was = re[bin]
    re[bin] = was * x - im[bin] * y
    im[bin] = was * y + im[bin] * x
  }
}

function throat(track, how) {
  const size = whole((track.clock / 1000) * RATE)
  const out = new Float64Array(size)
  const wide = whole(46 / max(0.7, how.pace))
  const at = [0, 1, 2].map((index) => smooth(track.line((part) => part.at[index]), wide).map((value) => value * how.mouth))
  const voice = smooth(track.line((part) => part.voice), 11)
  const breath = smooth(track.line((part) => part.breath), 11)
  const nose = smooth(track.line((part) => part.nose), 25)
  const note = smooth(track.line((part) => part.note), 60)
  const bins = WINDOW / 2 + 1
  const tight = 1 - 0.35 * how.metal
  // O que é igual em todos os pulsos: o estalo da garganta, as ressonâncias que não se mexem e a do nariz.
  const alwaysRe = new Float64Array(bins)
  const alwaysIm = new Float64Array(bins)
  for (let bin = 0; bin < bins; bin += 1) {
    const w = (2 * PI * bin * RATE) / WINDOW
    const [a, b] = [w / (2 * PI * 180), w / (2 * PI * (TILT + 1800 * how.metal))]
    const [x, y] = [1 - a * b, a + b]
    const gain = ((w / 600) * (1 + (w / (2 * PI * 6000 * how.mouth)) ** 2)) / (x * x + y * y)
    alwaysRe[bin] = gain * y
    alwaysIm[bin] = gain * x
  }
  for (const [center, band] of HIGHS) resonate(alwaysRe, alwaysIm, center * how.mouth, band)
  resonate(alwaysRe, alwaysIm, 270, 110)

  const re = new Float64Array(WINDOW)
  const im = new Float64Array(WINDOW)
  const some = [re.subarray(0, bins), im.subarray(0, bins)]
  let turns = 0
  let next = 1
  const hertzOf = (clock) => (how.hertz * 2 ** (note[clock] / 12)) / 1000
  let end = 0
  for (let clock = 0; clock < track.clock; clock += 1) end += hertzOf(clock)
  for (let clock = 0; clock < track.clock; clock += 1) {
    const step = hertzOf(clock)
    for (; next < trunc(end) && next <= turns + step; next += 1) {
      const when = clock + (next - turns) / step
      const line = min(trunc(when), track.clock - 1)
      if (voice[line] + breath[line] <= 0.004) continue
      const nasal = min(nose[line], 1)
      const closed = between(0, nose[line] - 1, 1)
      some[0].set(alwaysRe)
      some[1].set(alwaysIm)
      resonate(...some, at[0][line], 75 * tight + 90 * nasal)
      resonate(...some, at[1][line], 95 * tight + 60 * nasal + 50 * closed)
      resonate(...some, at[2][line], 140 * tight + 60 * nasal + 50 * closed)
      resonate(...some, 270 + 70 * nasal + 90 * closed, 110 + 30 * nasal, true)
      const moment = (when * RATE) / 1000
      const place = trunc(moment)
      const late = (-2 * PI * (moment - place)) / WINDOW
      // Um giro a mais em cada linha do espectro atrasa o pulso uma fração de amostra.
      const turnRe = cos(late)
      const turnIm = sin(late)
      let c = 1
      let s = 0
      for (let bin = 0; bin < bins; bin += 1) {
        const was = re[bin]
        re[bin] = was * c - im[bin] * s
        im[bin] = was * s + im[bin] * c
        const old = c
        c = old * turnRe - s * turnIm
        s = old * turnIm + s * turnRe
      }
      backToSound(re, im)
      let power = 0
      for (let one = 0; one < 256; one += 1) power += (re[one] * RATE / 1000) ** 2
      const loud = voice[line] * sqrt(MIDDLE / how.hertz) * ((LOUD * 0.13) / sqrt(power / 256)) ** 0.6 * (RATE / 1000)
      const until = min(WINDOW, size - place)
      for (let one = 0; one < until; one += 1) out[place + one] += re[one] * loud
    }
    turns += step
  }
  for (let one = 0; one < size; one += 1) out[one] /= LOUD
  if (breath.some((value) => value > 0.01)) {
    addHiss(out, 0, size, 5, (clock, colors) => {
      if (breath[clock] <= 1e-4) return false
      const centers = at.map((line) => line[clock])
      for (let bin = 0; bin < colors.length; bin += 1) {
        const hertz = (bin * RATE) / (HISS * 2)
        colors[bin] = (0.5 * bell(hertz, centers[0], 260) + bell(hertz, centers[1], 260) + 0.6 * bell(hertz, centers[2], 260)) * breath[clock] * 0.55
      }
      return true
    })
  }
  return out
}

const bell = (hertz, center, wide) => exp(-(((hertz - center) / wide) ** 2) / 2)

/** De metade do espectro para o som, que fica em `re`. */
function backToSound(re, im) {
  const size = re.length
  im[0] = 0
  im[size / 2] = 0
  for (let bin = 1; bin < size / 2; bin += 1) {
    re[size - bin] = re[bin]
    im[size - bin] = -im[bin]
  }
  fourier(re, im, 1)
  for (let at = 0; at < size; at += 1) re[at] /= size
}

/** O mesmo ruído todas as vezes, igual ao do PC. */
function noiseAt(at) {
  const value = sin(at * 12.9898 + 78.233) * 43758.5453
  return 2 * (value - floor(value)) - 1
}

/** Soma em `out` um ruído cuja cor muda: janelas que se cobrem pela metade, cada uma com a sua. */
function addHiss(out, start, size, seed, color, shape = () => 1) {
  const step = HISS / 2
  const colors = new Float64Array(HISS + 1)
  const some = new Float64Array(size)
  const re = new Float64Array(HISS * 2)
  const im = new Float64Array(HISS * 2)
  for (let index = 0; index <= trunc(size / step); index += 1) {
    const place = index * step
    const clock = min(trunc(((place + step) * 1000) / RATE), trunc(((size - 1) * 1000) / RATE))
    if (!color(clock, colors)) continue
    re.fill(0)
    im.fill(0)
    for (let at = 0; at < HISS; at += 1) re[at] = noiseAt(seed * 100_003 + place + at) * sin((PI * (at + 0.5)) / HISS) ** 2
    fourier(re, im, -1)
    for (let bin = 0; bin <= HISS; bin += 1) {
      re[bin] *= colors[bin]
      im[bin] *= colors[bin]
    }
    backToSound(re, im)
    const until = min(HISS * 2, size - place)
    for (let at = 0; at < until; at += 1) some[place + at] += re[at]
  }
  for (let at = 0; at < size; at += 1) out[start + at] += some[at] * shape(start + at)
}

/** O chiado das consoantes. As bordas são rápidas, porque é por elas que o ouvido separa "t" de "s". */
function rub(track, how, out) {
  const size = whole((track.clock / 1000) * RATE)
  track.hiss.forEach(([first, last, shape], index) => {
    const start = whole((first * RATE) / 1000)
    const end = min(size, whole((last * RATE) / 1000))
    const fixed = Float64Array.from({ length: HISS + 1 }, (_, bin) =>
      shape.reduce((sum, [center, wide, loud]) => sum + loud * bell((bin * RATE) / (HISS * 2), center * sqrt(how.mouth), wide), 0))
    const long = last - first
    const [grow, fall] = long > 40 ? [min(12, long / 4), min(16, long / 3)] : [0.5, long * 0.8]
    addHiss(out, start, end - start, index % 7, (_clock, colors) => {
      colors.set(fixed)
      return true
    }, (at) => {
      const here = (at * 1000) / RATE - first
      return between(0, here / grow, 1) * between(0, (long - here) / fall, 1) * RUB
    })
  })
}

// O que faz dela um robô

function metal(sound, how) {
  const level = how.metal
  let wet = sound.slice()
  // Cópias curtas dela mesma, como uma voz dentro de um tubo.
  for (const [delay, gain] of [[0.0043, 0.5], [0.0071, -0.35]]) {
    const late = whole(delay * RATE)
    for (let at = late; at < wet.length; at += 1) wet[at] += gain * level * sound[at - late]
  }
  const deep = how.threat ? 0.42 * level : 0.35 * level ** 2
  const beat = 2 * PI * (how.threat ? 31 : 52)
  for (let at = 0; at < wet.length; at += 1) {
    const time = at / RATE
    wet[at] *= 1 - deep + deep * sin(beat * time)
    if (how.threat) wet[at] *= 1 - 0.22 * (0.5 + 0.5 * sin(2 * PI * 5.5 * time))
  }
  const top = highest(wet) + 1e-9
  if (!how.threat) return wet.map((value) => tanh((value / top) * 0.9))
  const room = new Float64Array(wet.length + whole(0.5 * RATE))
  wet = wet.map((value) => tanh((value / top) * 3.2))
  room.set(wet)
  for (const [delay, gain] of [[0.09, 0.3], [0.19, 0.2], [0.31, 0.12]]) {
    const late = whole(delay * RATE)
    for (let at = 0; at < wet.length; at += 1) room[late + at] += gain * wet[at]
  }
  return room
}

const highest = (sound) => sound.reduce((most, value) => max(most, abs(value)), 0)

/** Um pedaço, de -1 a 1. */
export function speak(marks, how) {
  const track = trackOf(marks, how)
  const sound = throat(track, how)
  rub(track, how, sound)
  if (how.threat) {
    // Outra coisa fala junto com ela, uma oitava abaixo.
    const below = throat(track, { ...how, threat: false, mouth: how.mouth * 0.92, hertz: how.hertz * 0.505 })
    for (let at = 0; at < sound.length; at += 1) sound[at] += 0.7 * below[at]
  }
  const done = metal(sound, how)
  const peak = highest(done)
  return Float32Array.from(done, (value) => (peak > 1e-6 ? (value / peak) * 0.85 : value))
}
