// O jogo de música na tela: as notas saem do olho e descem até os dedos. No PC é taskfy/ui/threat/music_show.py.
import * as banda from './banda.js'
import { AHEAD, ENERGY, LANES, LEAD_IN, MusicGame, SONGS, stepOf } from './musica.js'
import * as som from './som.js'

const [BLOOD, FIRE, BONE, CYAN] = ['#FF2020', '#FF8A3C', '#FFE3D6', '#7CF2FF']
const COLORS = [CYAN, FIRE, '#FF5A6E', BONE]
export const KEYS = { d: 0, f: 1, j: 2, k: 3, ArrowLeft: 0, ArrowDown: 1, ArrowUp: 2, ArrowRight: 3 }
const NOTE = [' .#####. ', '(#######)', " `#####' "]
const PAD = [' ._____. ', '|       |', " `-----' "]
const FAR = 0.3 // O tamanho do que está longe.
const BACK = 1.5 // Quanto a música volta depois de uma pausa.
const WORDS = { perfect: ['PERFEITO', BONE], good: ['BOM', CYAN], miss: ['PASSOU', BLOOD], stray: ['ERROU', BLOOD], 'let go': ['SOLTOU', FIRE], kept: ['PERFEITO', BONE] }
const { abs, ceil, floor, max, min } = Math
const shuffled = (list) => list.map((one) => [Math.random(), one]).sort((one, other) => one[0] - other[0]).map(([, one]) => one)
const bar = (part) => `[${'#'.repeat(ceil(max(0, min(1, part)) * 6)).padEnd(6, '.')}]`

/** `view` diz o tamanho da tela e desenha as letras; `clock` é o tempo da tela, em segundos. */
export function stage(view) {
  const songs = shuffled(SONGS)
  const pressed = new Map() // Quem aperta (um dedo ou uma tecla) e a coluna.
  let game = null
  let ready = false
  let [moment, mark] = [-LEAD_IN, 0]
  let bursts = []
  let word = ['', BONE, -9]
  let ache = 0
  let running = false
  const seconds = () => performance.now() / 1000

  const now = () => (ready && running ? moment + seconds() - mark : moment)
  function playFrom(at) {
    ;[moment, mark, running] = [at, seconds(), true]
    banda.start(game.song, at)
  }
  async function load() {
    ready = false
    const song = songs[0]
    await banda.prepare(song)
    if (song !== songs[0]) return
    ready = true
    if (game?.song === song && !game.over && !view.paused()) playFrom(moment)
  }
  load()

  const place = () => ({ ...view.size(), board: min(view.size().width * 0.94, view.size().height * 0.86) })
  /** Onde fica uma nota, `ahead` segundos antes da hora, e o tamanho dela. As colunas vão de 0 a 4. */
  function spot(column, ahead) {
    const { width, height, board } = place()
    const part = max(0, 1 - ahead / AHEAD) ** 1.35
    const size = FAR + (1 - FAR) * part
    return [width / 2 + (column / LANES - 0.5) * board * size, height * (0.25 + 0.55 * part), size]
  }

  function react() {
    for (const name of game.said) {
      if (WORDS[name]) word = [...WORDS[name], view.clock()]
      if (name === 'miss' || name === 'stray') {
        som.play('clang')
        view.shake()
      }
      if (name === 'miss' || name === 'let go') banda.melody(false)
      else if (name === 'perfect' || name === 'good') {
        banda.melody(true)
        ache = 1
      }
    }
    game.said.length = 0
  }

  function hold() {
    moment = now()
    running = false
    pressed.clear()
    if (game) for (const lane of [...game.held.keys()]) game.release(lane, moment)
    banda.stop()
  }

  return {
    get game() { return game },
    now,
    ache: () => ache,
    begin() {
      if (game) {
        songs.push(songs.shift())
        load()
      }
      game = new MusicGame(songs[0])
      ;[bursts, word] = [[], ['', BONE, -9]]
      pressed.clear()
      ;[moment, running] = [-LEAD_IN, false]
      som.stop() // O som grave do começo não se mistura com a música.
      if (ready) playFrom(moment)
    },
    play(passed) {
      const heard = banda.heard()
      if (heard !== null && running) {
        // O som manda no tempo. Diferenças pequenas são corrigidas devagar, para as notas não pularem.
        const late = heard - now()
        moment += abs(late) > 0.25 ? late : late * 0.06
      }
      game.advance(now())
      ache = max(0, ache - passed * 4)
      react()
      if (game.over) hold()
    },
    pause: hold,
    resume() { if (ready && game && !game.over) playFrom(max(-LEAD_IN, moment - BACK)) },
    stop: banda.stop,
    laneAt(x) {
      const { width, board } = place()
      return max(0, min(LANES - 1, floor(((x - width / 2) / board) * LANES + LANES / 2)))
    },
    press(who, lane) {
      if (!running || pressed.has(who)) return
      pressed.set(who, lane)
      if (game.press(lane, now())) bursts.push([lane, view.clock(), COLORS[lane]])
      else navigator.vibrate?.(30)
      react()
    },
    release(who) {
      const lane = pressed.get(who)
      if (lane === undefined) return
      pressed.delete(who)
      if (![...pressed.values()].includes(lane)) game.release(lane, now())
      react()
    },
    /** Para onde o olho olha: a próxima nota. */
    gaze() {
      const next = game.notes.find((note) => !note.state)
      return [next ? (next.lane - 1.5) * 0.3 : 0, 0.25]
    },
    lid: () => 1 - 0.5 * game.progress(), // Ela se enfraquece com a música.
    score: () => `você ${bar(game.energy / ENERGY)} ela ${bar(1 - game.progress())}\n${game.score} pontos${game.times() > 1 ? ` x${game.times()}` : ''}`,
    paint(pen) {
      const time = now()
      const { board, height } = place()
      const cell = board / LANES / 10
      const area = (points, color) => {
        pen.fillStyle = color
        pen.beginPath()
        for (const [x, y] of points) pen.lineTo(x, y)
        pen.fill()
      }
      const line = (from, to, color) => {
        pen.strokeStyle = color
        pen.beginPath()
        pen.moveTo(from[0], from[1])
        pen.lineTo(to[0], to[1])
        pen.stroke()
      }
      const put = (rows, color, column, ahead, grow = 1) => {
        const [x, y, size] = spot(column, ahead)
        view.letters(rows, color, cell, x, y, size * grow)
      }
      const shade = pen.createLinearGradient(0, spot(0, AHEAD)[1], 0, height)
      shade.addColorStop(0, 'rgb(10 0 3 / 0)')
      shade.addColorStop(0.35, 'rgb(10 0 3 / .75)')
      shade.addColorStop(1, 'rgb(10 0 3 / .88)')
      area([spot(0, AHEAD), spot(4, AHEAD), spot(4, -0.5), spot(0, -0.5)], shade)
      pen.lineWidth = 1.3
      const beat = 4 * stepOf(game.song)
      for (let number = ceil(time / beat); number * beat - time < AHEAD; number += 1) {
        const ahead = number * beat - time
        line(spot(0, ahead), spot(4, ahead), `rgb(255 60 40 / ${(1 - ahead / AHEAD) * (number % 4 ? 0.27 : 0.6)})`)
      }
      for (let column = 0; column <= LANES; column += 1) line(spot(column, AHEAD), spot(column, -0.5), 'rgb(255 40 30 / .43)')
      const down = new Set(pressed.values())
      for (let lane = 0; lane < LANES; lane += 1) {
        if (down.has(lane)) {
          pen.globalAlpha = 0.18
          area([spot(lane, 1), spot(lane + 1, 1), spot(lane + 1, 0), spot(lane, 0)], COLORS[lane])
        }
        pen.globalAlpha = down.has(lane) ? 1 : 0.6
        put(PAD, COLORS[lane], lane + 0.5, 0)
        pen.globalAlpha = 1
      }
      for (const note of [...game.notes].reverse()) {
        const ahead = note.time - time
        const end = ahead + note.long
        if (ahead > AHEAD || end < -0.3 || note.state === 'hit') continue
        const lost = note.state === 'missed' || note.state === 'let go'
        const held = note.state === 'held'
        const [from, to] = [held ? 0 : ahead, min(end, AHEAD)]
        if (note.long && to > from) {
          pen.globalAlpha = lost ? 0.15 : held ? 0.8 : 0.47
          area([[0.36, from], [0.64, from], [0.64, to], [0.36, to]].map(([side, when]) => spot(note.lane + side, when)), COLORS[note.lane])
        }
        pen.globalAlpha = lost ? 0.3 : 1
        if (!lost || ahead > -0.3) put(NOTE, COLORS[note.lane], note.lane + 0.5, held ? 0 : ahead)
      }
      bursts = bursts.filter(([, when]) => view.clock() - when < 0.35)
      for (const [lane, when, color] of bursts) {
        const age = (view.clock() - when) / 0.35
        pen.globalAlpha = (1 - age) * 0.8
        put(NOTE, color, lane + 0.5, 0, 1 + 0.5 * age)
      }
      pen.globalAlpha = 1
    },
    words(write) {
      const { height } = place()
      const time = now()
      if (time < 0.6) {
        const strength = min(1, (0.6 - time) * 2)
        write(game.song.name.toUpperCase(), height * 0.5, 40, BONE, strength)
        write('toque na coluna quando a nota chegar embaixo', height * 0.56, 16, BONE, strength)
        write('se a música chegar ao fim, ela perde', height * 0.6, 16, FIRE, strength)
        return
      }
      const age = view.clock() - word[2]
      if (age < 0.6) write(word[0], height * 0.89, 24, word[1], min(1, (0.6 - age) * 4))
      if (game.combo >= 5) write(`${game.combo} seguidas`, height * 0.94, 16, BONE)
    },
  }
}
