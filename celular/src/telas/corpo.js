// A parte Corpo da Academia: altura, peso e medidas.
import * as corpo from '../corpo.js'
import { button, card, confirm, empty, field, h, icon, input, row, sheet } from '../tela.js'
import { dayKey } from '../tempo.js'

const ABOUT = 'Estes dados ficam só nos seus aparelhos. A IA não tem acesso a eles.'
const dayText = (day) => day.split('-').reverse().join('/')

/** Uma linha com os valores. Ela não começa no zero, para que um ganho pequeno apareça. */
export function line(values) {
  const [low, high] = [Math.min(...values), Math.max(...values)]
  const points = values.map((value, index) => `${(index * 300) / (values.length - 1)},${high > low ? 92 - ((value - low) * 84) / (high - low) : 50}`)
  const place = h('div', { style: 'color:var(--primary);height:120px;padding:4px', 'aria-hidden': 'true' })
  place.innerHTML = `<svg viewBox="0 0 300 100" width="100%" height="100%" preserveAspectRatio="none" style="overflow:visible"><polyline points="${points.join(' ')}" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`
  return place
}

/** Desde a primeira vez em que foi anotada. */
function change(key, values) {
  const [first, last] = [values[0], values.at(-1)]
  if (values.length === 1) return `Em ${dayText(last.day)}`
  const gain = last.value - first.value
  return gain ? `${gain > 0 ? '+' : '−'}${corpo.sizeText(key, Math.abs(gain))} desde ${dayText(first.day)}` : `Igual a ${dayText(first.day)}`
}

export function body(draw) {
  const all = corpo.history()
  const keys = corpo.SIZES.map((item) => item.key).filter((key) => all[key])
  if (!keys.length) return [empty('profile', 'Seus dados físicos', `Anote altura, peso e as medidas que quiser, e veja como elas mudam. ${ABOUT}`, button('Anotar medidas', () => edit(all, draw), { kind: 'primary', icon: 'plus' }))]
  const index = corpo.massIndex(all)
  const main = keys.filter((key) => ['height', 'weight', 'fat'].includes(key)).map((key) => [corpo.sizeText(key, all[key].at(-1).value), corpo.sizeOf(key).title.toLowerCase()])
  if (index) main.push([String(index).replace('.', ','), 'IMC'])
  return [
    main.length > 0 && card(h('div', { class: 'numeros recordes' }, main.map(([value, text]) => h('div', {}, h('strong', {}, value), h('span', {}, text))))),
    button('Atualizar medidas', () => edit(all, draw), { kind: 'primary', icon: 'edit', class: 'btn btn-primary w-100 mb-3' }),
    h('div', { class: 'lista' }, keys.map((key) => row({
      title: `${corpo.sizeOf(key).title}: ${corpo.sizeText(key, all[key].at(-1).value)}`, detail: change(key, all[key]), end: icon('reports', 20), onclick: () => see(key, draw),
    }))),
    h('p', { class: 'text-secondary mt-3' }, `${ABOUT}${index ? ' O IMC não separa músculo de gordura.' : ''}`),
  ]
}

function see(key, draw) {
  const values = corpo.history()[key]
  const recent = values.slice(-40)
  const panel = sheet(corpo.sizeOf(key).title,
    recent.length > 1 && line(recent.map((item) => item.value)),
    h('p', { class: 'text-secondary' }, change(key, values)),
    h('div', { class: 'lista' }, values.slice(-20).reverse().map(({ uid, day, value }) => row({
      title: corpo.sizeText(key, value), detail: dayText(day), end: icon('delete', 20),
      onclick: async () => {
        if (!(await confirm(`Excluir ${corpo.sizeText(key, value)}?`, `${corpo.sizeOf(key).title} de ${dayText(day)}.`, 'Excluir'))) return
        await corpo.remove(uid)
        panel.close()
        draw()
      },
    }))))
}

function edit(all, draw) {
  const height = all.height?.at(-1).value
  const day = input({ type: 'date', value: dayKey(new Date()), max: dayKey(new Date()), required: true })
  const fields = corpo.SIZES.map((size) => [size, input({ type: 'text', inputmode: 'decimal', value: size.key === 'height' && height ? String(height).replace('.', ',') : '' })])
  const save = async () => {
    const values = Object.fromEntries(fields.filter(([, control]) => control.value.trim()).map(([{ key }, control]) => [key, Number(control.value.trim().replace(',', '.'))]))
    if (Object.keys(values).length > 1 && values.height === height) delete values.height // Só estava à vista.
    await corpo.save(values, day.value)
    panel.close()
    draw()
  }
  const panel = sheet('Atualizar medidas', h('form', { onsubmit: (event) => event.preventDefault() },
    h('p', { class: 'text-secondary' }, 'Preencha só o que você mediu. O que ficar vazio não muda.'), field('Dia', day),
    h('div', { class: 'medidas' }, fields.map(([{ title, unit }, control]) => field(`${title} (${unit})`, control))),
    h('div', { class: 'acoes acoes-fixas' }, button('Salvar', save, { kind: 'primary', type: 'submit' }))))
}
