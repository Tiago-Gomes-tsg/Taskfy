// Transforma uma música em som. No PC é `compose`, em taskfy/ui/threat/band.py.
import { bars, BEATS, INSTRUMENTS, lengthOf, stepOf, tones } from './musica.js'
import { RATE, render } from './sintese.js'

const { exp, round, tanh } = Math

function hertz({ scale }, base, degree) {
  const octave = Math.floor(degree / scale.length)
  return 440 * 2 ** ((base + 12 * octave + scale[degree - octave * scale.length] - 69) / 12)
}

/** A banda e a melodia de uma música inteira, que juntas ficam entre -1 e 1. */
export function compose(song) {
  const step = stepOf(song)
  const size = round((lengthOf(song) + 1.5) * RATE)
  const [drums, band, lead] = [0, 0, 0].map(() => new Float32Array(size))
  const known = new Map()
  const put = (line, name, at, pitch = 0, long = 0) => {
    const key = `${name} ${pitch.toFixed(2)} ${long.toFixed(3)}`
    if (!known.has(key)) {
      const recipe = INSTRUMENTS[name]
      known.set(key, render(pitch ? { ...recipe, long, layers: recipe.layers.map((layer) => ({ ...layer, hz: [pitch * layer.times, pitch * layer.times] })) } : recipe))
    }
    const sound = known.get(key)
    const start = round(at * step * RATE)
    for (let index = 0; index < sound.length && start + index < size; index += 1) line[start + index] += sound[index]
  }
  for (const [number, { part, place }] of bars(song).entries()) {
    const [at, chord, beat] = [number * 16, part.chords[place], BEATS[part.beat]]
    for (const name of ['kick', 'snare', 'hat']) [...beat[name] ?? ''].forEach((mark, start) => mark === 'x' && put(drums, name, at + start))
    for (const { start, degree, long } of tones(beat.bass)) put(band, 'bass', at + start, hertz(song, song.bass, chord + degree), (long + 0.6) * step)
    if (beat.pad) for (const degree of [0, 2, 4]) put(band, 'pad', at, hertz(song, song.bass + 24, (chord + degree) % 7), 16 * step)
    for (const { start, degree } of tones(beat.arp)) put(band, 'arp', at + start, hertz(song, song.bass + 24, chord + degree), 2 * step)
    for (const { start, degree, long } of tones(part.lead?.[place])) put(lead, 'lead', at + start, hertz(song, song.lead, degree), (long + 0.8) * step)
  }
  // A banda abre espaço para cada batida.
  const every = 4 * step
  for (let index = 0; index < size; index += 1) {
    const beat = (index / RATE) % every
    band[index] = tanh((drums[index] * 0.8 + band[index] * (1 - 0.5 * exp(-beat / 0.09))) * 0.9) * 0.66
    lead[index] = tanh(lead[index]) * 0.33
  }
  return [band, lead]
}
