// O desenho do olho, em números. É o de taskfy/ui/holo/eye.py: uma mudança lá precisa ser repetida aqui.
export const RAMP = ' .:-=+*oO#%@'
const { abs, atan2, cos, floor, hypot, max, min, PI, sign, sin, sqrt } = Math

// iris, pupila, cor do tema e quanto a cor vai para o violeta.
export const VARIATIONS = {
  claude: ['rays', 'round', 'primary', 0], hermes: ['feathers', 'slit', 'secondary', 0],
  codex: ['hexagon', 'hexagon', 'accent', 0], grok: ['blades', 'square', 'primary', 0.75],
}
export const MENACE = ['feathers', 'slit', 'danger', 0] // O modo ameaça.
export const variationFor = (agent) => VARIATIONS[agent] ?? VARIATIONS.claude

const pose = (changes) => ({ open: 0.8, pupil: 0.21, spin: 0.12, pulse: 0, gather: 0, scan: 0, alarm: 0, rage: 0, ...changes })
export const POSES = {
  idle: pose({}),
  listening: pose({ open: 1, pupil: 0.29, spin: 0.35, gather: 1 }),
  thinking: pose({ open: 0.62, pupil: 0.17, spin: 1.9, scan: 1 }),
  speaking: pose({ open: 0.86, pupil: 0.22, spin: 0.5, pulse: 1 }),
  waiting: pose({ open: 1, pupil: 0.25, spin: 0 }),
  error: pose({ open: 0.42, pupil: 0.12, spin: 0, alarm: 1 }),
}
export const RAGE = pose({ open: 1, pupil: 0.24, spin: 0.9, rage: 1 })
export const toward = (here, there, part) => Object.fromEntries(Object.entries(here).map(([key, value]) => [key, value + (there[key] - value) * part]))

const clip = (value) => max(0, min(1, value))
const line = (distance, width) => clip(1 - abs(distance) / width)
const turnOf = (value) => value - floor(value)
/** Quanto o lado de um polígono fica mais perto do centro, em cada direção. */
const corners = (angle, sides) => {
  const part = (2 * PI) / sides
  return cos(angle - part * floor(angle / part) - part / 2) / cos(part / 2)
}
const WIDTH = 1.62
const IRIS = 0.6
const FEW = 18
const FROWN = 0.55

function inside(kind, far, angle, turned) {
  if (kind === 'rays') return (0.5 + 0.5 * cos(angle * 12 + turned * 0.6)) ** 2 * clip(far * 1.4)
  if (kind === 'feathers') return 0.5 + 0.5 * cos(abs(sin(angle)) * 7 + far * 11 - turned * 0.8)
  if (kind === 'hexagon') return 0.5 + 0.5 * cos(far * corners(angle + turned * 0.3, 6) * 17)
  return turnOf(((angle - far * 1.5 + turned * 0.5) / PI) * 4 + 40) > 0.5 ? 0.45 + 0.4 * far : 0
}

/** Distância do centro, em que a borda da pupila é 1. */
function pupilAt(kind, x, y, far, size) {
  if (kind === 'slit') return hypot(x / (size * 0.5), y / (size * 1.9))
  if (kind === 'hexagon') return (far * corners(atan2(y, x) + PI / 6, 6)) / size
  if (kind === 'square') return (abs(x) + abs(y)) / (size * 1.25)
  return far / size
}

/** Um tamanho do olho. `cell` é a largura e a altura de uma letra. */
export function drawing(columns, rows, [wide, tall]) {
  const plain = rows < FEW
  const half = ((rows * tall) / 2) * (plain ? 1.16 : 1)
  const thick = tall / half
  const total = rows * columns
  const light = new Float32Array(total)
  const warm = new Float32Array(total)
  const signs = new Array(total)
  // Os pontos do branco do olho não mudam de lugar.
  const grain = Float32Array.from({ length: total }, (_, index) => turnOf(sin(index * 12.9898 + 4.1) * 43758.5453))

  function draw(now, [kind, pupil], clock, turned, [lookX, lookY], lid, level) {
    const opened = max(0, now.open * lid)
    const flat = opened < 0.15 ? '=' : '-'
    const narrow = sqrt(max(0.4, 1 - (lookX * 0.55) ** 2))
    const size = now.pupil * (plain ? 1.25 : 1) + 0.07 * level * (now.gather + now.pulse)
    for (let row = 0; row < rows; row += 1) {
      const y0 = ((rows / 2 - row - 0.5) * tall) / half
      for (let column = 0; column < columns; column += 1) {
        const at = row * columns + column
        const x0 = ((column + 0.5) * wide - (columns * wide) / 2) / half
        const within = abs(x0) < WIDTH
        const arch = clip(1 - (x0 / WIDTH) ** 2) ** 0.85
        const upper = 0.86 * opened * arch * (now.rage > 0.02 ? 1 - FROWN * now.rage * clip(1 - abs(x0) / 1.1) : 1)
        const lower = -0.7 * opened * arch
        const around = hypot(x0, y0)
        let value = 0
        let mark = ''
        warm[at] = clip((around - 0.85) * 4) * 0.55
        if (within && upper > y0 && y0 > lower) {
          const x = (x0 - lookX) / narrow
          const y = y0 - lookY
          const far = hypot(x, y)
          const angle = atan2(y, x)
          const edge = kind === 'hexagon' ? far * corners(angle + turned * 0.3, 6) * 0.95 : far
          value = 0.03 + (!plain && grain[at] > 0.72 ? 0.1 : 0)
          if (now.rage > 0.02 && abs(sin(angle * 5 + 1.7 * sin(far * 7))) < 0.16) value += 0.38 * now.rage
          if (edge < IRIS) {
            const body = inside(kind, far / IRIS, angle, turned)
            value = plain ? 0.42 + body * 0.16 : 0.12 + body * (0.3 + (0.28 * far) / IRIS) + clip(1 - far / IRIS) * 0.25
          }
          value = max(value, line(edge - IRIS, thick))
          if (edge < IRIS && now.pulse > 0.02) value += (0.5 + 0.5 * cos((far / IRIS - clock * 1.5) * PI * 4)) ** 2 * now.pulse * (0.12 + 0.55 * level)
          if (edge < IRIS && now.scan > 0.02) value += line(y - sin(clock * 2.3) * IRIS, thick * 1.1) * 0.75 * now.scan
          const dark = pupilAt(pupil, x, y, far, size)
          if (dark < 1) value = 0
          if (!plain) value = max(value, line((dark - 1) * size, thick * 0.8) * 0.85)
          // O reflexo fica onde a luz está, e a bola parece girar embaixo dele.
          value = max(value, line(hypot(x + 0.19 - lookX * 0.2, y - 0.22), thick * 1.3) * 1.3)
        } else {
          if (!plain) {
            const turn = (atan2(y0, x0) - turned) / (2 * PI)
            value = max(line(around - 0.93, thick * 0.6) * (turnOf(turn * 3 + 60) < 0.55 ? 0.8 : 0),
              line(around - 1.1, thick * 0.6) * (turnOf(-turn * 24 + 480) < 0.35 ? 0.5 : 0))
          }
          if (now.gather > 0.02) {
            const reach = abs(x0) - WIDTH - 0.08
            const wave = (0.1 + 0.75 * level) * (0.35 + 0.65 * abs(sin(x0 * 9 - sign(x0) * clock * 6)))
            if (reach > 0 && abs(y0) < wave) value = max(value, 0.65 * now.gather)
            if (!plain) {
              const angle = atan2(y0, x0)
              value = max(value, line(around - 1.1, thick) * abs(sin(angle * 9 + clock * 3)) * abs(sin(angle * 5 - clock * 2)) * now.gather * 0.8)
            }
          }
        }
        // As pálpebras são letras que seguem a curva.
        for (const [curve, bend] of [[upper, 0.86], [lower, -0.7]]) {
          if (!within || abs(y0 - curve) > thick * 0.5) continue
          let slope = ((-sign(x0) * abs(x0)) / WIDTH ** 2) * 1.7 * bend * opened
          if (now.rage > 0.02 && bend > 0 && abs(x0) < 1.1) slope += sign(x0) * 0.72 * opened * now.rage
          value = 1
          mark = slope > 0.28 ? '/' : slope < -0.28 ? '\\' : flat
        }
        if (!plain && within && arch > 0.3) value = max(value, line(y0 - 0.86 * opened * arch - 0.17, thick * 0.55) * 0.42)
        if (now.rage > 0.02 && within) {
          // Espinhos em cima do olho e gotas que caem dele.
          const thorn = abs(turnOf(x0 * 2.6 + 0.5) - 0.5) * 2
          const above = y0 - upper
          if (above > thick * 0.5 && above < 0.42 * now.rage * arch * (1 - thorn)) {
            value = 0.75 * (1 - above) + 0.1
            mark = '|'
            warm[at] = 0
          }
          const lane = floor(x0 * 7)
          const chance = turnOf(abs(sin(lane * 12.9898) * 43758.5453))
          const fallen = turnOf(clock * (0.12 + 0.2 * chance) + chance * 5)
          const below = lower - y0
          if (chance > 0.45 && abs(x0 * 7 - lane - 0.5) < max(0.2, thick * 2.2) && below > thick * 0.5 && below < 0.75 * fallen * now.rage) {
            value = min(1, max(0.15, 0.9 - below)) * (1 - fallen ** 3)
            warm[at] = 0
          }
        }
        light[at] = clip(value)
        signs[at] = mark || RAMP[min(RAMP.length - 1, floor(clip(value) * RAMP.length))]
      }
    }
    if (now.alarm > 0.3) broken(floor(clock * 6), now.alarm)
    return { light, signs, warm }
  }

  /** Algumas linhas pulam para o lado, como em um sinal que falha. */
  function broken(moment, alarm) {
    for (let index = 0; index < max(1, floor(rows / 5)); index += 1) {
      const row = floor(turnOf(sin((moment + 1) * 78.233 + index * 37.7) * 43758.5453) * rows)
      const step = floor((turnOf(sin((moment + 1) * 12.9898 + index * 7.3) * 24634.6345) * 9 - 4) * alarm)
      const from = row * columns
      const lights = light.slice(from, from + columns)
      const marks = signs.slice(from, from + columns)
      for (let column = 0; column < columns; column += 1) {
        const source = (column - step + columns) % columns
        light[from + column] = lights[source]
        signs[from + column] = marks[source]
      }
    }
  }
  return { draw, plain, columns, rows }
}
