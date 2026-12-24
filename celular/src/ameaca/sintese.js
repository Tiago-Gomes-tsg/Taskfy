// Transforma uma receita em som, só com números. Não depende da tela, e por isso também roda fora dela.
export const RATE = 22050
const { cos, floor, max, min, PI, round, sin, tanh } = Math

/** Tira o que está acima de uma frequência, com suavidade. */
function low(sound, hertz) {
  const wide = Math.tan((PI * min(hertz, RATE * 0.45)) / RATE)
  const all = 1 / (1 + Math.SQRT2 * wide + wide * wide)
  const [a, b, c] = [wide * wide * all, 2 * (wide * wide - 1) * all, (1 - Math.SQRT2 * wide + wide * wide) * all]
  let x1 = 0
  let x2 = 0
  let y1 = 0
  let y2 = 0
  const out = new Float32Array(sound.length)
  for (let at = 0; at < sound.length; at += 1) {
    const x = sound[at]
    const y = a * (x + 2 * x1 + x2) - b * y1 - c * y2
    x2 = x1
    x1 = x
    y2 = y1
    y1 = y
    out[at] = y
  }
  return out
}

/** Um som, de -1 a 1. */
export function render(recipe) {
  const seam = recipe.loop ? 0.6 : 0
  let total = new Float32Array(round((recipe.long + seam) * RATE))
  for (const layer of recipe.layers) {
    const start = round((layer.at ?? 0) * RATE)
    const count = min(total.length - start, round(((layer.long ?? recipe.long) + seam) * RATE))
    let turns = 0
    let sound = new Float32Array(count)
    const [first, last] = layer.hz ?? [1, 1]
    const { wave, metal } = layer
    const slide = (last / first) ** (1 / count)
    let step = first / RATE
    for (let at = 0; at < count; at += 1) {
      if (wave === 'noise') {
        sound[at] = Math.random() * 2 - 1
        continue
      }
      const part = at / count
      turns += step
      step *= slide
      const bent = metal ? turns + (metal[1] * (1 - part) * sin(2 * PI * turns * metal[0])) / (2 * PI) : turns
      sound[at] = wave === 'sine' ? sin(2 * PI * bent) : 2 * (bent - floor(bent)) - 1
    }
    if (layer.below) sound = low(sound, layer.below)
    if (layer.above) {
      const deep = low(sound, layer.above)
      sound = sound.map((value, at) => value - deep[at])
    }
    for (let at = 0; at < count; at += 1) {
      const time = at / RATE
      let gain = layer.gain
      if (layer.tremble) gain *= 1 - layer.tremble[1] * (0.5 + 0.5 * cos(2 * PI * layer.tremble[0] * time))
      if (layer.grow) gain *= min(1, time / layer.grow) ** 2
      if (layer.fall) gain *= (1 - at / count) ** layer.fall
      if (!seam) gain *= min(1, min(time, (count - 1 - at) / RATE) / 0.004)
      total[start + at] += sound[at] * gain
    }
  }
  if (seam) {
    // O fim se mistura com o começo, para repetir sem estalo.
    const edge = round(seam * RATE)
    const tail = total.length - edge
    for (let at = 0; at < edge; at += 1) total[at] = (total[at] * at) / edge + total[tail + at] * (1 - at / edge)
    total = total.slice(0, tail)
  }
  if (recipe.drive) total = total.map((value) => tanh(value * recipe.drive))
  const peak = total.reduce((most, value) => max(most, Math.abs(value)), 1e-6)
  return total.map((value) => (value / peak) * recipe.loud)
}
