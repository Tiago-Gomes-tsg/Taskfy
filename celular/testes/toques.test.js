import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createTouches, fit, joinEvents, typed } from '../src/toques.js'

/** Uma imagem de 400 por 200 pixels, com a seta no meio. */
function hand(mode = 'touch', zoomed = false) {
  const done = []
  let arrow = { x: 0.5, y: 0.5 }
  const touches = createTouches({
    area: () => ({ left: 0, top: 100, width: 400, height: 200 }),
    send: (events) => done.push(...events.map(({ do: what, x, y, button }) => [what, x, y, ...(button ? [button] : [])])),
    zoom: (times) => done.push(['zoom', Math.round(times * 100) / 100]),
    pan: (x, y) => done.push(['pan', x, y]),
    zoomed: () => zoomed, mode: () => mode, held: () => done.push(['held']),
    cursor: { get: () => arrow, set: (point) => { arrow = point } },
  })
  return { ...touches, done }
}

test('um toque clica no lugar, e segurar clica com o botão direito', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { down, up, done } = hand()
  down(1, 100, 150, 0)
  up(1, 80)
  assert.deepEqual(done.splice(0), [['click', 0.25, 0.25, 'left']])
  down(1, 100, 150, 0)
  t.mock.timers.tick(500)
  up(1, 600)
  assert.deepEqual(done, [['held'], ['click', 0.25, 0.25, 'right']])
})

test('segurar e arrastar move com o botão apertado, e soltar larga', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { down, move, up, cancel, done } = hand()
  down(1, 100, 150, 0)
  t.mock.timers.tick(500)
  move(1, 200, 200)
  up(1, 900)
  assert.deepEqual(done.splice(0), [['held'], ['down', 0.25, 0.25], ['move', 0.5, 0.5], ['up', 0.5, 0.5]])
  down(1, 100, 150, 0)
  t.mock.timers.tick(500)
  move(1, 200, 200)
  cancel()
  assert.deepEqual(done.at(-1), ['up', 0.5, 0.5])
})

test('um dedo rola a página, ou anda pela imagem ampliada', () => {
  const page = hand()
  page.down(1, 200, 200, 0)
  page.move(1, 200, 205) // Um tremor não é um movimento.
  assert.deepEqual(page.done, [])
  page.move(1, 200, 158)
  page.up(1, 100)
  assert.deepEqual(page.done.map((item) => item[0]), ['move', 'wheel'])
  assert.deepEqual(page.done[1], ['wheel', -0, 1])
  const image = hand('touch', true)
  image.down(1, 200, 200, 0)
  image.move(1, 230, 200)
  image.up(1, 100)
  assert.deepEqual(image.done, [['pan', 30, 0]])
})

test('no modo mouse o dedo empurra a seta e o toque clica onde ela está', () => {
  const { down, move, up, done } = hand('mouse')
  down(1, 10, 110, 0)
  move(1, 50, 110)
  up(1, 100)
  assert.deepEqual(done.splice(0), [['move', 0.65, 0.5]])
  down(1, 300, 280, 200)
  up(1, 250)
  assert.deepEqual(done, [['click', 0.65, 0.5, 'left']])
})

test('dois dedos fazem zoom, rolam ou clicam com o direito, e nada sobra depois', () => {
  const { down, move, up, busy, done } = hand()
  down(1, 100, 200, 0)
  down(2, 200, 200, 0)
  move(2, 300, 200)
  assert.deepEqual(done.splice(0), [['zoom', 2], ['pan', 50, 0]])
  up(1, 500)
  move(2, 350, 200) // O dedo que ficou não faz nada.
  up(2, 600)
  assert.deepEqual([done, busy()], [[], false])
  down(1, 100, 200, 0)
  down(2, 200, 200, 0)
  move(1, 100, 180)
  move(2, 200, 180)
  up(1, 500)
  up(2, 500)
  assert.ok(done.splice(0).every(([what]) => what === 'wheel'))
  down(1, 100, 200, 0)
  down(2, 200, 200, 0)
  up(1, 100)
  up(2, 120)
  assert.deepEqual(done, [['click', 0.25, 0.5, 'right']])
})

test('o que mudou no campo vira letras apagadas e texto', () => {
  assert.deepEqual(typed('', 'olá'), { erase: 0, text: 'olá' })
  assert.deepEqual(typed('voce', 'você '), { erase: 1, text: 'ê ' })
  assert.deepEqual(typed('oi 👍', 'oi '), { erase: 1, text: '' })
})

test('movimentos seguidos viram um, e a ordem com os cliques fica', () => {
  const joined = joinEvents([{ do: 'move', x: 1 }, { do: 'move', x: 2 }, { do: 'click' }, { do: 'move', x: 3 }, { do: 'wheel', x: 0, y: 1 }, { do: 'wheel', x: 0, y: 0.5 }])
  assert.deepEqual(joined, [{ do: 'move', x: 2 }, { do: 'click' }, { do: 'move', x: 3 }, { do: 'wheel', x: 0, y: 1.5 }])
})

test('a imagem fica inteira no meio e, ampliada, não deixa vazio', () => {
  const [box, image] = [{ width: 400, height: 800 }, { width: 1600, height: 900 }]
  assert.deepEqual(fit(box, image, { zoom: 1, left: 0, top: 0 }), { left: 0, top: 287.5, width: 400, height: 225 })
  const near = fit(box, image, { zoom: 2, left: 90, top: 0 })
  assert.deepEqual([near.left, near.width], [0, 800])
  assert.equal(fit(box, image, { zoom: 2, left: -900, top: 0 }).left, -400)
})
