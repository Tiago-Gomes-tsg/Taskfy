import assert from 'node:assert/strict'
import { test } from 'node:test'
import { register } from 'node:module'

// As telas usam o import.meta.glob do Vite, que o Node não tem.
register(`data:text/javascript,${encodeURIComponent(`
export async function load(url, context, next) {
  const result = await next(url, context)
  if (url.endsWith('/src/tela.js')) result.source = String(result.source).replace(/import\\.meta\\.glob\\([^)]*\\)/, '{}')
  return result
}`)}`)
const { best, CONTROL } = await import('../src/companhia.js')

const page = (columns, rows, fill) => ({ columns, rows, grid: Float64Array.from({ length: columns * rows }, (_, at) => fill(at % columns, Math.floor(at / columns))) })
const size = { width: 112, height: 56 }

test('em uma tela vazia o olho fica em casa', () => {
  const found = best(page(30, 60, () => 0), size, [248, 664])
  assert.ok(Math.hypot(found.x - 248, found.y - 664) < 12)
  assert.equal(found.cost, 0)
})
test('ele vai para o único lugar sem botões', () => {
  const found = best(page(30, 60, (x, y) => (y < 5 && x >= 18 ? 0 : CONTROL)), size, [248, 664])
  assert.equal(found.cost, 0)
  assert.ok(found.x >= 18 * 12 && found.y + size.height <= 60)
})
test('sem lugar livre, o custo diz que ele precisa deixar o toque passar', () => {
  assert.ok(best(page(30, 60, () => CONTROL), size, [0, 0]).cost >= CONTROL)
})
