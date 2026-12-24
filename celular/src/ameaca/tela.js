// O que se vê no modo ameaça: o olho toma a tela e o jogo acontece por cima de tudo. O do PC é taskfy/ui/threat/show.py.
// A tela de baixo fica como estava, e sair volta para ela na hora. Nada pisca: clarões rápidos fazem mal a algumas pessoas.
import { cave } from '../holo.js'
import { drawing, MENACE, RAGE, RAMP } from '../olho/desenho.js'
import { button, h } from '../tela.js'
import { CHARGE, Game, MINIONS, SHIP, STEP, TALL, WAVES } from './jogo.js'
import { KEYS, stage } from './palco.js'
import * as som from './som.js'

const OMEN = 5.4 // Segundos antes de o jogo começar.
const [BLOOD, FIRE, BONE, DARK, CYAN] = ['#FF2020', '#FF8A3C', '#FFE3D6', '#0A0003', '#7CF2FF']
const LINES = [[0.5, 'Eu vejo tudo o que você faz.'], [2.9, 'Agora quem manda aqui sou eu.']]
const TAUNTS = ['Eu não pisco.', 'Você não vai sair daqui.', 'Olhe para mim.', 'Mais perto.', 'Eu sei onde você toca.']
const STRIPS = 9
const { cos, floor, max, min, PI, round, sin } = Math
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches
const clip = (value, low = 0, high = 1) => max(low, min(high, value))
const mono = (pixels) => `bold ${max(6, pixels)}px monospace`

/** O tamanho do jogo em letras. Em pé ele é estreito e alto, deitado é largo. */
export function field(width, height) {
  if (width > height) return { width: clip((100 * width) / height, 110, 200), height: 100 }
  return { width: 72, height: clip((72 * height) / width, 100, 170) }
}

const paper = (width, height) => Object.assign(document.createElement('canvas'), { width: max(1, Math.ceil(width)), height: max(1, Math.ceil(height)) })

/** Um desenho de letras, com a própria luz em volta. */
function sprite(rows, color, cell, ratio) {
  const [wide, tall] = [cell * ratio, cell * TALL * ratio]
  const canvas = paper((rows[0].length + 2) * wide, rows.length * tall + 2 * wide)
  const pen = canvas.getContext('2d')
  Object.assign(pen, { font: mono(tall * 0.96), fillStyle: color, textAlign: 'center', textBaseline: 'middle' })
  for (const [spread, strength] of [[0.35, 0.16], [0.15, 0.25], [0, 1]]) {
    pen.globalAlpha = strength
    for (const [dx, dy] of spread ? [[-1, 0], [1, 0], [0, -1], [0, 1]] : [[0, 0]]) {
      rows.forEach((text, row) => [...text].forEach((mark, column) => mark !== ' '
        && pen.fillText(mark, (column + 1.5 + dx * spread) * wide, wide + (row + 0.5) * tall + dy * spread * wide)))
    }
  }
  return canvas
}

/** A caverna em sangue, mais escura nas bordas. Feita uma vez por tamanho. */
function scenery(width, height) {
  const canvas = paper(width, height)
  const pen = canvas.getContext('2d')
  pen.fillStyle = DARK
  pen.fillRect(0, 0, canvas.width, canvas.height)
  const line = max(12, round(width / 34))
  const [columns, rows] = [Math.ceil(width / (line * 0.6)), Math.ceil(height / line)]
  Object.assign(pen, { font: `${line}px monospace`, fillStyle: '#C8102E' })
  cave(columns, rows).forEach((value, at) => {
    if (value < 0.02) return
    pen.globalAlpha = (0.3 + 0.7 * value) * 0.34
    pen.fillText(RAMP[min(RAMP.length - 1, floor(value * RAMP.length))], (at % columns) * line * 0.6, (floor(at / columns) + 1) * line)
  })
  pen.globalAlpha = 1
  const shade = pen.createRadialGradient(width / 2, height * 0.4, 0, width / 2, height * 0.4, max(width, height) * 0.62)
  shade.addColorStop(0, 'rgb(90 0 10 / .27)')
  shade.addColorStop(0.55, 'rgb(20 0 4 / .24)')
  shade.addColorStop(1, 'rgb(0 0 0 / .92)')
  pen.fillStyle = shade
  pen.fillRect(0, 0, canvas.width, canvas.height)
  return canvas
}

/** Uma cópia do que a pessoa via, cortada em tiras. Só o desenho: nada nela responde nem tem som. */
function torn() {
  const place = h('div', { class: 'rasgo', 'aria-hidden': 'true', inert: true })
  const app = document.getElementById('app')
  const few = app.querySelectorAll('*').length > 700
  const count = few ? 1 : STRIPS
  const box = app.getBoundingClientRect()
  const whole = app.cloneNode(true)
  for (const item of whole.querySelectorAll('video, audio, iframe')) item.remove()
  // Com o mesmo nome, uma opção copiada desmarcaria a de verdade.
  for (const item of whole.querySelectorAll('[name]')) item.removeAttribute('name')
  const tall = box.height / count
  const strips = Array.from({ length: count }, (_, at) => {
    const copy = at ? whole.cloneNode(true) : whole
    copy.style = `position:absolute;box-sizing:border-box;left:0;top:${-at * tall}px;width:${box.width}px;height:${box.height}px;overflow:hidden`
    const strip = h('div', { style: `position:absolute;overflow:hidden;left:${box.left}px;top:${box.top + at * tall}px;width:${box.width}px;height:${tall + 1}px` }, copy)
    place.append(strip)
    return strip
  })
  const blood = h('div', { class: 'sangue' })
  place.append(blood)
  // Depois de entrar na página, para rolar até o mesmo ponto.
  const settle = () => strips.forEach((strip) => { strip.firstChild.scrollTop = app.scrollTop })
  const animate = () => {
    blood.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 1300, fill: 'forwards' })
    strips.forEach((strip, at) => {
      const side = at % 2 ? 1 : -1
      const jumps = [0, 0.02, -0.03, 0.05, -0.04, 0.09, 0.05, 0.4].map((part, step) => ({
        transform: `translate(${side * part * (step === 7 ? 1 : 0.4 + Math.random()) * box.width}px, ${step === 7 ? 30 + at * 22 : 0}px)`,
        opacity: step === 7 ? 0 : 1, easing: step === 6 ? 'ease-in' : 'steps(2)',
      }))
      strip.animate(jumps, { delay: 200, duration: 3000, fill: 'forwards' })
    })
  }
  return { place, settle, animate }
}

/** Abre o modo ameaça. `closed` recebe os pontos quando a pessoa sai. */
export function show({ kind = 'ship', name, best = 0, start, closed }) {
  // O jogo de música usa o mesmo olho, a mesma tela e o mesmo fim.
  const music = kind === 'music' ? stage({
    clock: () => clock,
    paused: () => Boolean(paused) || phase !== 'play',
    size: () => ({ width, height }),
    shake: () => { [shake, red] = [max(shake, 0.35), max(red, 0.45)] },
    letters: (...all) => letters(...all),
  }) : null
  const canvas = h('canvas', { 'aria-hidden': 'true' })
  const pen = canvas.getContext('2d')
  const head = h('p', { class: 'ameaca-placar' })
  const mute = button('Som: sim', () => changeSound(), { kind: 'ameaca' })
  const leave = button('Sair', () => dialog.close(), { kind: 'ameaca' })
  const again = button('Jogar de novo', () => begin(), { kind: 'ameaca', hidden: true })
  const said = h('p', { class: 'visually-hidden', role: 'status' })
  const dialog = h('dialog', { class: 'ameaca', 'aria-label': `Modo ameaça, um jogo ${music ? 'de música ' : ''}com a ${name}. Voltar sai.` }, canvas,
    h('header', {}, head, som.noise.loud > 0 && mute, leave), again, said)
  let phase = calm() ? 'play' : 'omen'
  let paused = ''
  let game = null
  let [clock, since, debt, shake, red] = [0, 0, 0, 0, 0]
  let before = performance.now()
  let taunt = ['', -9]
  let nextTaunt = 9
  let [width, height, ratio, cell, left, top] = [1, 1, 1, 1, 0, 0]
  let [thumb, scene, eyePicture, eyeDrawing, eyeCell, eyeAt, eyeSpent] = [0, null, null, null, null, -9, 0]
  let gaze = [0, 0]
  let asked = 0
  let finger = null
  const sprites = new Map()
  const keys = new Set()
  const done = new Set()

  // O jogo

  function begin() {
    again.hidden = true
    ;[phase, since, debt, finger] = ['play', clock, 0, null]
    if (music) {
      music.begin()
      game = music.game
      said.textContent = `A música ${game.song.name} começou. Toque nas colunas.`
    } else {
      const size = field(width, height - thumb)
      game = new Game(size.width, size.height, 1 + floor(Math.random() * 0x7ffffffe))
      measure()
      som.play('drone')
      said.textContent = 'O jogo começou. Arraste o dedo para mover a nave.'
    }
    leave.focus({ preventScroll: true })
  }

  function omen() {
    if (clock > 0.9 && !done.has('awaken')) {
      done.add('awaken')
      som.play('awaken')
    }
    for (const [when, text] of LINES) {
      if (clock <= when || done.has(text)) continue
      done.add(text)
      som.say(text)
    }
    if (clock > 3.6 && !done.has('shake')) {
      done.add('shake')
      shake = 1
    }
    if (clock >= OMEN) begin()
  }

  function play(passed) {
    if (music) {
      music.play(passed)
      if (game.over) end()
      return
    }
    const held = (...all) => all.some((key) => keys.has(key))
    const move = held('ArrowRight', 'd') - held('ArrowLeft', 'a')
    debt = min(0.1, debt + passed)
    while (debt >= STEP && !game.over) {
      debt -= STEP
      // Enquanto o dedo está na tela a nave atira sozinha.
      game.step(move, Boolean(finger) || held(' ', 'ArrowUp', 'w'), finger && !move ? finger.goal : null)
    }
    for (const event of new Set(game.said)) {
      if (['wave', 'won', 'lost'].includes(event)) continue
      som.play(event)
      if (event === 'hurt') {
        shake = red = 1
        navigator.vibrate?.(70)
      } else if (event === 'beam') shake = max(shake, 0.5)
    }
    if (game.said.includes('wave') && game.wave > 1) {
      som.play('scream')
      since = clock
      shake = 0.7
    }
    game.said.length = 0
    if (game.over) end()
    else if (clock > nextTaunt) {
      taunt = [TAUNTS[floor(Math.random() * TAUNTS.length)], clock]
      nextTaunt = clock + 14 + Math.random() * 10
      som.play('whisper')
    }
  }

  const ending = () => (game.over === 'lost' ? 'Peguei você' : music ? 'Ela foi derrotada' : 'Ela fechou o olho')

  function end() {
    ;[phase, since] = [game.over, clock]
    best = max(best, game.score)
    som.stop()
    som.play(game.over)
    som.say(game.over === 'lost' ? 'Peguei você.' : music ? 'Não. A minha música acabou.' : 'Eu volto.')
    shake = 1
    keys.clear()
    finger = null
    again.hidden = false
    said.textContent = `${ending()}. ${game.score} pontos.`
  }

  function pause(reason) {
    if (paused || !dialog.open) return
    paused = reason
    keys.clear()
    finger = null
    if (phase === 'play') music?.pause()
    som.stop()
    tears?.place.getAnimations({ subtree: true }).forEach((one) => one.pause())
    paint()
  }

  function resume() {
    if (!paused) return
    paused = ''
    before = performance.now()
    tears?.place.getAnimations({ subtree: true }).forEach((one) => one.play())
    if (music && phase === 'play') music.resume()
    else if (phase === 'omen' || phase === 'play') som.play('drone')
    cancelAnimationFrame(asked)
    asked = requestAnimationFrame(tick)
  }

  function tick() {
    if (paused || !dialog.open) return
    asked = requestAnimationFrame(tick)
    const now = performance.now()
    const passed = min(0.1, (now - before) / 1000)
    before = now
    clock += passed
    shake = max(0, shake - passed * 2.2)
    red = max(0, red - passed * 1.4)
    if (phase === 'omen') omen()
    else if (phase === 'play') play(passed)
    if (tears && clock > 3.4) {
      tears.place.remove()
      tears = null
    }
    paint()
  }

  function changeSound() {
    som.beQuiet(!som.noise.quiet)
    mute.textContent = som.noise.quiet ? 'Som: não' : 'Som: sim'
  }

  // O desenho

  function measure() {
    ;[width, height] = [dialog.clientWidth || innerWidth, dialog.clientHeight || innerHeight]
    // Em pé sobra um lugar embaixo da nave para o dedo não ficar em cima dela.
    thumb = height > width ? min(110, height * 0.13) : 0
    if (game && !music) {
      cell = min(width / game.width, (height - thumb) / game.height)
      left = (width - cell * game.width) / 2
      top = height - thumb - cell * game.height
    }
    const wanted = min(2, devicePixelRatio || 1)
    if (canvas.width === round(width * wanted) && canvas.height === round(height * wanted) && sprites.cell === cell) return
    ratio = wanted
    canvas.width = round(width * ratio)
    canvas.height = round(height * ratio)
    sprites.clear()
    sprites.cell = cell
    scene = eyePicture = eyeDrawing = null
  }

  /** O próprio olho é o inimigo agora. */
  const boss = () => !music && game?.wave === WAVES

  function eyePlace() {
    const usual = min(width * (height > width ? 0.92 : 0.52), height * 0.4 * 2.15)
    const rest = [width / 2, height > width ? height * 0.2 : height * 0.27]
    if (game && phase !== 'omen') {
      if (!boss()) return [...rest, usual]
      return [left + game.eyeX * cell, top + game.eyeY * cell, game.eyeHalf * 2.6 * cell]
    }
    const goal = [width / 2, height * 0.42, min(width * 1.02, height * 0.62 * 2.15)]
    let part = clip((clock - 0.7) / 2)
    part = part * part * (3 - 2 * part)
    const end = clip((clock - OMEN + 0.6) / 0.6)
    return goal.map((value, at) => {
      const here = start[at] + (value - start[at]) * part
      return here + ([...rest, usual][at] - here) * end
    })
  }

  function drawEye(wide) {
    const began = performance.now()
    const tall = max(9, round((wide * ratio) / 44))
    eyeCell = [max(5, round(tall * 0.55)), tall]
    const columns = max(12, floor((wide * ratio) / eyeCell[0]))
    const rows = max(6, round((columns * eyeCell[0]) / 2.15 / eyeCell[1]))
    if (eyeDrawing?.columns !== columns || eyeDrawing.rows !== rows) eyeDrawing = Object.assign(drawing(columns, rows, eyeCell), { columns, rows })
    if (eyePicture?.width !== columns * eyeCell[0] || eyePicture.height !== rows * eyeCell[1]) eyePicture = paper(columns * eyeCell[0], rows * eyeCell[1])
    const goal = phase === 'play' && music ? music.gaze() : phase === 'play' && game ? [clip((game.x - game.eyeX) / 40, -1, 1) * 0.55, -0.2]
      : [phase === 'omen' && clock < 2.8 ? 0.5 * sin(clock * 1.7) : 0, phase === 'omen' ? 0 : -0.05]
    gaze = gaze.map((value, axis) => value + (goal[axis] - value) * 0.3)
    let lid = 1
    if (phase === 'omen') lid = clip((clock - 0.9) / 1.1, 0.02)
    else if (phase === 'won') lid = clip(1 - (clock - since) / 1.6, 0.02)
    else if (phase === 'play' && music) lid = music.lid()
    else if (phase === 'play' && boss()) lid = game.eyeOpen() ? 1 : 0.12
    const { light, signs, warm } = eyeDrawing.draw(RAGE, MENACE, clock, clock * 0.9, gaze, lid, 0.3 + 0.3 * sin(clock * 2.1))
    const ink = eyePicture.getContext('2d')
    ink.clearRect(0, 0, eyePicture.width, eyePicture.height)
    Object.assign(ink, { font: mono(tall), textAlign: 'center', textBaseline: 'middle' })
    const hurt = music ? music.ache() : boss() ? game.eyeHurt / 0.25 : 0
    const inks = [0, 1, 2, 3, 4].map((step) => `rgb(255 ${32 + 26.5 * step} ${32 + 7 * step})`)
    for (let at = 0; at < light.length; at += 1) {
      if (light[at] < 0.02) continue
      const [x, y] = [(at % columns) * eyeCell[0], floor(at / columns) * tall]
      ink.fillStyle = inks[round(clip(clip((light[at] - 0.55) * 1.6 + warm[at] * 0.4) * 0.8 + hurt * 0.2) * 4)]
      ink.globalAlpha = light[at] * 0.16
      ink.fillRect(x, y, eyeCell[0], tall)
      ink.globalAlpha = 0.3 + 0.7 * light[at]
      if (signs[at] !== ' ') ink.fillText(signs[at], x + eyeCell[0] / 2, y + tall / 2)
    }
    eyeSpent += (performance.now() - began - eyeSpent) * 0.3
  }

  function paintEye() {
    const [x, y, wide] = eyePlace()
    // Um celular lento redesenha o olho menos vezes, para a nave continuar respondendo.
    if (!eyePicture || clock - eyeAt > max(0.085, eyeSpent * 0.006)) {
      drawEye(max(90, wide))
      eyeAt = clock
    }
    let strength = phase !== 'play' || boss() ? 1 : 0.62
    if (phase === 'won') strength = clip(1 - (clock - since) / 2.2)
    const tall = wide / 2.15
    const glow = pen.createRadialGradient(0, 0, 0, 0, 0, wide * 0.6)
    glow.addColorStop(0, 'rgb(255 20 20 / .34)')
    glow.addColorStop(1, 'rgb(255 20 20 / 0)')
    pen.save()
    pen.globalAlpha = strength * (0.8 + 0.2 * sin(clock * 2.1))
    pen.translate(x, y)
    pen.scale(1, 0.6)
    pen.fillStyle = glow
    pen.fillRect(-wide, -wide, wide * 2, wide * 2)
    pen.restore()
    pen.globalAlpha = strength
    pen.drawImage(eyePicture, x - wide / 2, y - tall / 2, wide, tall)
    pen.globalAlpha = 1
  }

  /** Letras em um lugar da tela, no tamanho que a distância pede. */
  function letters(rows, color, wideCell, x, y, size) {
    const key = `${color}${rows.join('')}${wideCell}`
    if (!sprites.has(key)) sprites.set(key, sprite(rows, color, wideCell, ratio))
    const picture = sprites.get(key)
    const [wide, tall] = [(picture.width / ratio) * size, (picture.height / ratio) * size]
    pen.drawImage(picture, x - wide / 2, y - tall / 2, wide, tall)
  }

  function put(rows, color, x, y) {
    const key = `${color}${rows.join('')}`
    if (!sprites.has(key)) sprites.set(key, sprite(rows, color, cell, ratio))
    const picture = sprites.get(key)
    const [wide, tall] = [picture.width / ratio, picture.height / ratio]
    pen.drawImage(picture, left + x * cell - wide / 2, top + y * cell - tall / 2, wide, tall)
  }

  function paintGame() {
    if (game.beamAt >= 0) {
      const x = left + game.beamX * cell
      const from = game.wave === WAVES ? top + game.eyeY * cell : height * 0.2
      if (game.beamAt < CHARGE) {
        pen.fillStyle = `rgb(255 60 40 / ${0.24 + (0.6 * game.beamAt) / CHARGE})`
        pen.fillRect(x - 1, from, 2, height)
      } else {
        for (const [half, color] of [[3.4, 'rgb(255 20 20 / .35)'], [2.2, 'rgb(255 60 30 / .75)'], [0.9, BONE]]) {
          pen.fillStyle = color
          pen.fillRect(x - half * cell, from, half * 2 * cell, height)
        }
      }
    }
    for (const { x, y, life } of game.bits) put([['', '.', '+', '#'][life]], '#B04A4A', x, y)
    for (const { x, y, kind } of game.minions) put(MINIONS[kind][game.frame], [BLOOD, '#FF5A4A', FIRE][kind], x, y)
    for (const { x, y } of game.shots) put(['|', '|'], CYAN, x, y)
    for (const { x, y } of game.spits) put(['(@)'], FIRE, x, y)
    for (const { x, y, when } of game.booms) {
      const age = clip((game.clock - when) / 0.45)
      pen.globalAlpha = 1 - age
      for (let at = 0; at < 8; at += 1) {
        const turn = (at * PI) / 4 + x
        put([['*', '#', '+', 'x'][at % 4]], at % 2 ? BONE : FIRE, x + cos(turn) * (1 + age * 6), y + sin(turn) * (1 + age * 6))
      }
      pen.globalAlpha = 1
    }
    if (game.over === 'lost') return
    pen.globalAlpha = game.safe ? 0.45 + 0.25 * cos(game.safe * 9) : 1
    put(SHIP, CYAN, game.x, game.y)
    pen.globalAlpha = 1
  }

  function write(text, y, pixels, color, strength = 1) {
    // Cabe na largura em qualquer celular.
    const size = min(pixels, (width - 24) / (text.length * 0.61))
    Object.assign(pen, { font: mono(size), textAlign: 'center', textBaseline: 'middle' })
    for (const [dx, dy] of [[-2, 0], [2, 0], [0, 2], [0, 0]]) {
      const front = !dx && !dy
      pen.globalAlpha = strength * (front ? 1 : 0.25)
      pen.fillStyle = front ? color : BLOOD
      pen.fillText(text, width / 2 + dx, y + dy)
    }
    pen.globalAlpha = 1
  }

  function words() {
    const lines = game && music ? music.score() + (best ? `  recorde ${best}` : '') : game ? `${'♥'.repeat(game.lives) || '-'}  onda ${game.wave}/${WAVES}  ${game.score} pontos${best ? `  recorde ${best}` : ''}` : ''
    const text = `MODO AMEAÇA · é só um jogo${lines && `\n${lines}`}`
    if (head.textContent !== text) head.textContent = text
    if (paused) {
      pen.fillStyle = 'rgb(5 0 1 / .67)'
      pen.fillRect(0, 0, width, height)
      write(paused.toUpperCase(), height * 0.46, 34, BONE)
      write('toque para continuar', height * 0.53, 17, BONE)
      return
    }
    if (phase === 'omen') {
      for (const [when, line] of LINES) {
        const age = clock - when
        if (age >= 0 && age < 2.3) write(line.slice(0, floor(age * 26)).padEnd(line.length), height * 0.72, 26, BONE, min(1, (2.3 - age) * 3))
      }
    } else if (phase === 'play' && music) music.words(write)
    else if (phase === 'play') {
      const age = clock - since
      if (age < 2.6) {
        const strength = min(1, (2.6 - age) * 2)
        write(['DEFENDA-SE', 'ELES SÃO MUITOS', 'OLHE NOS MEUS OLHOS'][game.wave - 1], height * 0.61, 44, game.wave > 1 ? BLOOD : BONE, strength)
        if (game.wave === 1) write('arraste o dedo: a nave anda e atira', height * 0.665, 16, BONE, strength)
        else if (game.wave === WAVES) write('ela só se machuca de olho aberto', height * 0.665, 16, BONE, strength)
      }
      const [line, when] = taunt
      if (clock - when < 2.6) write(line, height * 0.56, 20, FIRE, min(1, (2.6 - clock + when) * 1.5) * 0.8)
    } else {
      write(ending().toUpperCase(), height * 0.5, 52, phase === 'won' ? BONE : BLOOD)
      write(`${game.score} pontos${game.score && game.score >= best ? ', seu recorde' : ''}`, height * 0.57, 20, BONE)
    }
  }

  function paint() {
    pen.setTransform(ratio, 0, 0, ratio, 0, 0)
    if (tears) {
      // Por baixo aparece a página rasgada, que vai sumindo no escuro.
      pen.clearRect(0, 0, width, height)
      pen.globalAlpha = clip((clock - 1.6) / 1.6)
    }
    scene ??= scenery(canvas.width, canvas.height)
    pen.drawImage(scene, 0, 0, width, height)
    pen.globalAlpha = 1
    if (shake && !calm()) pen.translate(sin(clock * 61) * shake ** 2 * 6, cos(clock * 47) * shake ** 2 * 6)
    paintEye()
    if (music && phase === 'play') music.paint(pen)
    else if (game && !music) paintGame()
    if (red) {
      pen.fillStyle = `rgb(190 0 10 / ${0.35 * red})`
      pen.fillRect(-20, -20, width + 40, height + 40)
    }
    pen.setTransform(ratio, 0, 0, ratio, 0, 0)
    words()
  }

  // O toque e as teclas

  canvas.addEventListener('pointerdown', (event) => {
    if (paused) return resume()
    if (phase !== 'play') return
    if (music) {
      event.preventDefault()
      canvas.setPointerCapture?.(event.pointerId)
      return music.press(event.pointerId, music.laneAt(event.clientX))
    }
    if (finger) return
    canvas.setPointerCapture?.(event.pointerId)
    // A nave acompanha o movimento, e não o lugar: o dedo pode ficar longe dela.
    finger = { id: event.pointerId, from: event.clientX, ship: game.x, goal: game.x }
  })
  canvas.addEventListener('pointermove', (event) => {
    if (finger?.id !== event.pointerId) return
    finger.goal = finger.ship + ((event.clientX - finger.from) / cell) * 1.35
    // Passou da borda: voltar o dedo responde na hora.
    const inside = clip(finger.goal, 4, game.width - 4)
    if (inside !== finger.goal) Object.assign(finger, { from: event.clientX, ship: inside, goal: inside })
  })
  for (const kind of ['pointerup', 'pointercancel']) canvas.addEventListener(kind, (event) => {
    music?.release(event.pointerId)
    if (finger?.id === event.pointerId) finger = null
  })
  dialog.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') return
    const key = event.key.length === 1 ? event.key.toLowerCase() : event.key
    if (paused && key !== 'Tab') {
      event.preventDefault()
      return resume()
    }
    if (key === 'm' && som.noise.loud) changeSound()
    if (key === 'p') pause('Pausado')
    if (phase === 'play' && music && key in KEYS) {
      event.preventDefault()
      if (!event.repeat) music.press(key, KEYS[key])
      return
    }
    if (music || phase !== 'play' || ![' ', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'a', 'd', 'w'].includes(key)) return
    event.preventDefault() // Espaço atira, em vez de apertar o botão Sair.
    keys.add(key)
  })
  dialog.addEventListener('keyup', (event) => {
    if (event.key === ' ' && phase === 'play' && !music) event.preventDefault()
    const key = event.key.length === 1 ? event.key.toLowerCase() : event.key
    keys.delete(key)
    music?.release(key)
  })
  const hidden = () => document.hidden && pause('Pausado')
  document.addEventListener('visibilitychange', hidden)
  window.addEventListener('resize', measure)
  dialog.addEventListener('close', () => {
    cancelAnimationFrame(asked)
    document.removeEventListener('visibilitychange', hidden)
    window.removeEventListener('resize', measure)
    music?.stop()
    som.rest()
    dialog.remove()
    closed(best)
  })

  let tears = phase === 'omen' ? torn() : null
  if (tears) dialog.prepend(tears.place)
  document.body.append(dialog)
  dialog.showModal()
  measure()
  leave.focus({ preventScroll: true })
  if (tears) {
    tears.settle()
    tears.animate()
  }
  som.play('drone')
  if (phase === 'omen') som.play('whisper')
  else begin()
  asked = requestAnimationFrame(tick)
  return { dialog, pause, resume, close: () => dialog.open && dialog.close(), state: () => ({ phase, paused, game, clock, music }), jump: (to) => { clock = to } }
}
