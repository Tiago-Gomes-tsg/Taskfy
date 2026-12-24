// As regras do jogo de nave do modo ameaça, sem nenhum desenho. São as de taskfy/ui/threat/game.py, e um teste compara.
// Uma unidade é a largura de uma letra. O mundo anda em passos de STEP segundos e a sorte vem de um número inicial.
export const STEP = 1 / 60
export const TALL = 1.8
export const LIVES = 3
export const WAVES = 3 // A última é o próprio olho.
export const SHIP = ['   ^   ', '  /#\\  ', ' /###\\ ', '<=#H#=>']
export const MINIONS = [
  [[' .---. ', '<( O )>', " `vvv' "], [' .---. ', '<( o )>', ' /v^v\\ ']],
  [[' .===. ', ' |x x| ', " `HHH' "], [' .===. ', ' |X X| ', " 'HHH` "]],
  [['/\\ _ /\\', '\\(@Y@)/', ' /VVV\\ '], ['\\/ _ \\/', '/(@Y@)\\', ' \\VVV/ ']],
]
const POINTS = [10, 20, 30]
const SHOT_EVERY = 0.27
const SAFE = 1.8
export const BOSS_LIFE = 28
export const [CHARGE, BEAM] = [1.15, 0.45] // Primeiro vem a linha de aviso, para dar tempo de sair.
const BEAM_HALF = 3
const { abs, floor, hypot, max, min } = Math

export class Game {
  constructor(width, height, seed = 1) {
    Object.assign(this, {
      width, height, seed: seed & 0x7fffffff, score: 0, lives: LIVES, wave: 0, over: '', x: width / 2, y: height - 7,
      safe: 0, clock: 0, said: [], shots: [], spits: [], booms: [], bits: [], minions: [], reload: 0,
    })
    this.nextWave()
  }

  luck() {
    this.seed = (Math.imul(this.seed, 1103515245) + 12345) & 0x7fffffff
    return this.seed / 0x80000000
  }

  nextWave() {
    this.wave += 1
    const { width, height, wave } = this
    Object.assign(this, {
      spits: [], minions: [], beamAt: -1, beamX: width / 2, beamWait: 7, eyeX: width / 2, eyeY: height * 0.25,
      eyeHalf: min(24, width * 0.33), eyeLife: wave === WAVES ? BOSS_LIFE : 0, eyeClock: 0, eyeHurt: 0,
      way: 1, march: 0.8, frame: 0, spit: 1.6,
    })
    if (wave < WAVES) {
      const columns = max(4, min(9, floor((width - 14) / 9.5)))
      const left = width / 2 - ((columns - 1) * 9.5) / 2
      for (let row = 0; row < 2 + wave; row += 1) {
        for (let column = 0; column < columns; column += 1) this.minions.push({ x: left + column * 9.5, y: height * 0.36 + row * 7, kind: [2, 1, 0, 0][row] })
      }
    }
    this.total = max(1, this.minions.length)
    this.buildWalls()
    this.said.push('wave')
  }

  buildWalls() {
    this.bits = []
    const count = this.width >= 110 ? 4 : 3
    for (let wall = 0; wall < count; wall += 1) {
      const middle = (this.width * (wall + 0.5)) / count
      ;[' ##### ', '#######', '##   ##'].forEach((text, row) => [...text].forEach((mark, column) => {
        if (mark === '#') this.bits.push({ x: middle - 3 + column, y: this.height - 21 + row * TALL, life: 3 })
      }))
    }
  }

  /** O olho da última onda só se machuca aberto. */
  eyeOpen() { return this.eyeClock % 4 < 2.8 }

  /** `move` vai de -1 a 1. `goal` é para onde o dedo quer levar a nave. */
  step(move, fire, goal = null) {
    if (this.over) return
    this.clock += STEP
    this.safe = max(0, this.safe - STEP)
    const speed = 62 * STEP
    if (goal !== null && !move) this.x += max(-speed * 1.6, min(speed * 1.6, goal - this.x))
    else this.x += max(-1, min(1, move)) * speed
    this.x = max(4, min(this.width - 4, this.x))
    this.reload -= STEP
    if (fire && this.reload <= 0) {
      this.reload = SHOT_EVERY
      this.shots.push({ x: this.x, y: this.y - 4, dx: 0, dy: -95 })
      this.said.push('shot')
    }
    for (const shot of [...this.shots, ...this.spits]) {
      shot.x += shot.dx * STEP
      shot.y += shot.dy * STEP
    }
    this.shots = this.shots.filter((shot) => shot.y > 4)
    this.spits = this.spits.filter((shot) => shot.y < this.height && shot.x > 0 && shot.x < this.width)
    this.booms = this.booms.filter((boom) => this.clock - boom.when < 0.45)
    this.moveBeam()
    if (this.wave < WAVES) this.moveMinions()
    else this.moveEye()
    if (!this.over) this.touch()
  }

  moveMinions() {
    this.march -= STEP
    if (this.march <= 0) {
      this.march = 0.09 + 0.55 * (this.minions.length / this.total)
      this.frame ^= 1
      this.said.push('beat')
      const edge = this.minions.length ? max(...this.minions.map((minion) => minion.x * this.way)) : 0
      if (edge + 1.7 > (this.way > 0 ? this.width - 5 : -5)) {
        this.way = -this.way
        for (const minion of this.minions) minion.y += 2.6
      } else for (const minion of this.minions) minion.x += 1.7 * this.way
    }
    this.spit -= STEP
    if (this.spit <= 0 && this.minions.length) {
      this.spit = 0.55 + 1.1 * this.luck()
      const who = this.minions[floor(this.luck() * this.minions.length)]
      this.aim(who.x, who.y + 3, 34, 0.35)
    }
    if (this.minions.some((minion) => minion.y > this.height - 23)) this.lose()
  }

  moveEye() {
    const angry = this.eyeLife <= BOSS_LIFE / 2
    this.eyeClock += STEP * (angry ? 1.35 : 1)
    this.eyeHurt = max(0, this.eyeHurt - STEP)
    const part = (this.eyeClock * 0.11 + 0.25) % 1
    this.eyeX = this.width / 2 + max(0, this.width / 2 - this.eyeHalf - 4) * (4 * abs(part - 0.5) - 1)
    this.spit -= STEP
    if (this.spit <= 0 && this.eyeOpen()) {
      this.spit = angry ? 0.75 : 1.1
      for (const lean of [-0.4, 0, 0.4]) this.aim(this.eyeX, this.eyeY + 8, 40, 1, lean)
    }
  }

  aim(x, y, speed, howMuch, lean = 0) {
    const [dx, dy] = [(this.x - x) * howMuch, max(1, this.y - y)]
    const far = hypot(dx, dy)
    this.spits.push({ x, y, dx: speed * (dx / far + lean), dy: (speed * dy) / far })
    this.said.push('spit')
  }

  moveBeam() {
    if (this.beamAt < 0) {
      this.beamWait -= STEP
      if (this.beamWait <= 0) {
        this.beamAt = 0
        this.beamX = this.x
        this.said.push('charge')
      }
      return
    }
    const before = this.beamAt
    this.beamAt += STEP
    if (before < CHARGE && CHARGE <= this.beamAt) {
      this.said.push('beam')
      this.bits = this.bits.filter((bit) => abs(bit.x - this.beamX) > BEAM_HALF)
    }
    if (this.beamAt > CHARGE + BEAM) {
      this.beamAt = -1
      this.beamWait = (this.wave === WAVES ? 4.5 : 7) + 3 * this.luck()
    }
  }

  touch() {
    this.shots = this.shots.filter((shot) => !(this.hitsWall(shot) || this.hitsEnemy(shot)))
    this.spits = this.spits.filter((shot) => {
      if (this.hitsWall(shot)) return false
      if (abs(shot.x - this.x) >= 3 || abs(shot.y - this.y) >= 3) return true
      this.hurt()
      return false
    })
    if (this.beamAt >= CHARGE && abs(this.x - this.beamX) < BEAM_HALF + 2.5) this.hurt()
    if (this.over) return
    if (this.wave < WAVES) {
      if (!this.minions.length) this.nextWave()
    } else if (this.eyeLife <= 0) {
      this.over = 'won'
      this.score += 500 + 100 * this.lives
      this.said.push('won')
    }
  }

  hitsWall(shot) {
    const at = this.bits.findIndex((bit) => abs(bit.x - shot.x) < 0.9 && abs(bit.y - shot.y) < 1.2)
    if (at < 0) return false
    this.bits[at].life -= 1
    if (this.bits[at].life <= 0) this.bits.splice(at, 1)
    return true
  }

  hitsEnemy(shot) {
    const at = this.minions.findIndex((minion) => abs(minion.x - shot.x) < 3.6 && abs(minion.y - shot.y) < 2.7)
    if (at >= 0) {
      const [{ x, y, kind }] = this.minions.splice(at, 1)
      this.score += POINTS[kind]
      this.booms.push({ x, y, when: this.clock })
      this.said.push('boom')
      return true
    }
    if (this.wave !== WAVES || hypot((shot.x - this.eyeX) / this.eyeHalf, (shot.y - this.eyeY) / (this.eyeHalf * 0.45)) >= 1) return false
    if (this.eyeOpen()) {
      this.eyeLife -= 1
      this.eyeHurt = 0.25
      this.score += 15
      this.booms.push({ x: shot.x, y: shot.y, when: this.clock })
      this.said.push('boom')
    } else this.said.push('clang')
    return true
  }

  hurt() {
    if (this.safe > 0 || this.over) return
    this.lives -= 1
    this.safe = SAFE
    this.booms.push({ x: this.x, y: this.y, when: this.clock })
    this.said.push('hurt')
    if (this.lives <= 0) this.lose()
  }

  lose() {
    this.over = 'lost'
    this.said.push('lost')
  }
}
