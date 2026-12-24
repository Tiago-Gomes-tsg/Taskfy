// As regras do jogo de música, sem desenho nem som. São as do PC (taskfy/ui/threat/music.py), e um teste compara as duas.
// As notas do jogo são a melodia da música. Quando a música chega ao fim, o olho é derrotado.
import BOOK from './musicas.json' with { type: 'json' }

export const { songs: SONGS, beats: BEATS, instruments: INSTRUMENTS } = BOOK
export const LANES = 4
export const [PERFECT, GOOD] = [0.06, 0.14] // Até quanto a nota ainda vale, em segundos.
export const LEAD_IN = 2.2 // Silêncio antes da música.
export const AHEAD = 1.7 // Quanto uma nota leva para descer.
export const ENERGY = 100
const HOLD = 6 // A partir de tantas semicolcheias, a nota é segurada.
const [MISSED, STRAY] = [7, 3]
const { abs, floor, max, min } = Math

/** Segundos de uma semicolcheia. */
export const stepOf = (song) => 15 / song.bpm

/** Cada compasso: a parte e o lugar nela. */
export const bars = (song) => [...song.order].flatMap((name) => song.parts[name].chords.map((_, place) => ({ part: song.parts[name], place })))

/** Os sons de uma linha: onde começa, o grau e quantas semicolcheias dura. */
export function tones(line = '') {
  return [...line.matchAll(/([^.-])(-*)/g)].map((found) => ({ start: found.index, degree: parseInt(found[1], 36), long: found[0].length }))
}

export const lengthOf = (song) => bars(song).length * 16 * stepOf(song)

/** O mais agudo fica à direita, e um som diferente fica sempre em outra coluna. */
export function chart(song) {
  const step = stepOf(song)
  const lines = bars(song).map(({ part, place }) => tones(part.lead?.[place]))
  const degrees = lines.flat().map(({ degree }) => degree)
  const low = min(...degrees)
  const wide = max(...degrees) - low
  let [before, lane] = [-1, 0]
  return lines.flatMap((line, number) => line.map(({ start, degree, long }) => {
    if (degree !== before) {
      let wanted = floor((2 * (degree - low) * (LANES - 1) + wide) / (2 * wide))
      if (before >= 0 && wanted === lane) {
        wanted += degree > before ? 1 : -1
        if (wanted < 0) wanted = 1
        else if (wanted >= LANES) wanted = LANES - 2
      }
      ;[before, lane] = [degree, wanted]
    }
    return { time: (number * 16 + start) * step, lane, long: long >= HOLD ? (long - 1) * step : 0, state: '' }
  }))
}

export class MusicGame {
  constructor(song) {
    this.song = song
    this.notes = chart(song)
    this.length = lengthOf(song)
    this.now = -LEAD_IN
    this.energy = ENERGY * 0.7
    this.score = this.combo = this.longest = this.right = 0
    this.over = '' // won ou lost
    this.said = [] // O que aconteceu, para quem mostra o jogo, que esvazia a lista.
    this.held = new Map()
  }

  progress() { return max(0, min(1, this.now / this.length)) }
  /** Quanto valem os pontos depois de muitos acertos. */
  times() { return min(4, 1 + floor(this.combo / 10)) }

  advance(now) {
    if (this.over) return
    this.now = now
    for (const [lane, note] of this.held) if (now >= note.time + note.long) this.finish(lane, note)
    for (const note of this.notes) {
      if (note.time > now) break
      if (note.state || now - note.time <= GOOD) continue
      note.state = 'missed'
      this.error('miss', MISSED)
      if (this.over) return
    }
    if (now >= this.length) {
      this.over = 'won'
      this.score += 1000
      this.said.push('won')
    }
  }

  press(lane, now) {
    if (this.over) return null
    const note = this.notes.find((one) => one.lane === lane && !one.state && abs(one.time - now) <= GOOD)
    if (!note) {
      if (now >= 0) this.error('stray', STRAY)
      return null
    }
    const perfect = abs(note.time - now) <= PERFECT
    this.combo += 1
    this.right += 1
    this.longest = max(this.longest, this.combo)
    this.score += (perfect ? 100 : 60) * this.times()
    this.energy = min(ENERGY, this.energy + (perfect ? 3 : 1.5))
    note.state = note.long ? 'held' : 'hit'
    if (note.long) this.held.set(lane, note)
    this.said.push(perfect ? 'perfect' : 'good')
    return note
  }

  release(lane, now) {
    const note = this.held.get(lane)
    if (!note || this.over) return
    if (now >= note.time + note.long - 2 * GOOD) return this.finish(lane, note)
    // Só o resto da nota se perde.
    this.held.delete(lane)
    note.state = 'let go'
    this.said.push('let go')
  }

  finish(lane, note) {
    this.held.delete(lane)
    note.state = 'hit'
    this.score += 50 * this.times()
    this.said.push('kept')
  }

  error(name, cost) {
    this.combo = 0
    this.energy -= cost
    this.said.push(name)
    if (this.energy > 0) return
    this.energy = 0
    this.over = 'lost'
    this.said.push('lost')
  }
}
