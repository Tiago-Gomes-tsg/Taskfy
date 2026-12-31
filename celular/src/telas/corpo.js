// A parte Corpo da Academia: as avaliações, com altura, peso, medidas e o que mais a pessoa quiser anotar.
import * as corpo from '../corpo.js'
import { button, card, confirm, empty, field, h, icon, input, row, sheet, textarea, toast } from '../tela.js'
import { dayKey } from '../tempo.js'

const ABOUT = 'Estes dados ficam nos seus aparelhos. A IA só lê quando você pede, e o que ela lê vai para o serviço de IA que você usa.'
const { dayText } = corpo
let draft = null // O que foi escrito e ainda não foi salvo, se o painel fechar sem querer.

/** Uma linha com os valores. Ela não começa no zero, para que um ganho pequeno apareça. */
export function line(values) {
  const [low, high] = [Math.min(...values), Math.max(...values)]
  const points = values.map((value, index) => `${(index * 300) / (values.length - 1)},${high > low ? 92 - ((value - low) * 84) / (high - low) : 50}`)
  const place = h('div', { style: 'color:var(--primary);height:120px;padding:4px', 'aria-hidden': 'true' })
  place.innerHTML = `<svg viewBox="0 0 300 100" width="100%" height="100%" preserveAspectRatio="none" style="overflow:visible"><polyline points="${points.join(' ')}" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`
  return place
}

/** Desde a primeira vez em que foi anotada. */
const change = (key, values) => (values.length === 1 ? `Em ${dayText(values[0].day)}` : corpo.gainText(key, values[0], values.at(-1).value).replace(/^i/, 'I'))
const count = (day) => {
  const total = Object.keys(corpo.sheetOf(day)).length
  return [total && `${total} ${total === 1 ? 'medida' : 'medidas'}`, corpo.notes()[day] && 'observações'].filter(Boolean).join(' e ')
}

export function body(draw) {
  const all = corpo.history()
  const days = corpo.days()
  const add = (title) => button(title, () => edit(draw), { kind: 'primary', icon: 'plus', class: 'btn btn-primary w-100 mb-3' })
  if (!days.length) return [empty('profile', 'Sua avaliação corporal', `Anote peso, medidas, dobras, bioimpedância ou só o que você tiver, e veja como tudo muda. ${ABOUT}`, button('Nova avaliação', () => edit(draw), { kind: 'primary', icon: 'plus' }))]
  const index = corpo.massIndex(all)
  const main = ['height', 'weight', 'fat', 'muscle_mass'].filter((key) => all[key]).map((key) => [corpo.sizeText(key, all[key].at(-1).value), corpo.sizeOf(key).title.toLowerCase()])
  if (index) main.push([String(index).replace('.', ','), 'IMC'])
  return [
    main.length > 0 && card(h('div', { class: 'numeros recordes' }, main.map(([value, text]) => h('div', {}, h('strong', {}, value), h('span', {}, text))))),
    add('Nova avaliação'),
    h('h2', { class: 'secao' }, 'Avaliações'),
    h('div', { class: 'lista' }, days.slice(0, 5).map((day) => row({ title: dayText(day), detail: count(day), end: icon('right', 20), onclick: () => seeDay(day, draw) }))),
    days.length > 5 && button(`Ver as ${days.length}`, () => seeDays(days, draw), { class: 'btn btn-secondary w-100 mt-2' }),
    ...corpo.PARTS.filter(([, sizes]) => sizes.some(({ key }) => all[key])).flatMap(([title, sizes]) => [
      h('h2', { class: 'secao' }, title),
      h('div', { class: 'lista' }, sizes.filter(({ key }) => all[key]).map(({ key, title: name }) => row({
        title: `${name}: ${corpo.sizeText(key, all[key].at(-1).value)}`, detail: change(key, all[key]), end: icon('reports', 20), onclick: () => see(key, draw),
      }))),
    ]),
    h('p', { class: 'text-secondary mt-3' }, `${ABOUT}${index ? ' O IMC não separa músculo de gordura.' : ''}`),
  ]
}

function seeDays(days, draw) {
  const panel = sheet('Avaliações', h('div', { class: 'lista' }, days.map((day) => row({ title: dayText(day), detail: count(day), onclick: () => { panel.close(); seeDay(day, draw) } }))))
}

function seeDay(day, draw) {
  const made = corpo.calculated(day)
  const note = corpo.notes()[day]
  const remove = async () => {
    if (!(await confirm('Excluir esta avaliação?', `Tudo o que foi anotado em ${dayText(day)} sai de todos os seus aparelhos.`, 'Excluir'))) return
    await corpo.removeDay(day)
    panel.close()
    draw()
  }
  const panel = sheet(`Avaliação de ${dayText(day)}`,
    h('div', { class: 'lista' }, corpo.changes(day, day).map((item) => row({ title: `${item.size.title}: ${item.value}`, detail: item.gain || 'Primeira vez' }))),
    made.length > 0 && h('h3', { class: 'secao' }, 'Calculado com esses valores'),
    made.length > 0 && h('div', { class: 'lista' }, made.map(([title, value]) => row({ title: `${title}: ${value}` }))),
    note && h('h3', { class: 'secao' }, 'Observações'), note && h('p', { class: 'texto-livre' }, note),
    h('div', { class: 'acoes acoes-fixas' }, button('Excluir', remove, { icon: 'delete' }), button('Editar', () => { panel.close(); edit(draw, day) }, { kind: 'primary', icon: 'edit' })))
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

const written = (value) => (value === undefined ? '' : String(value).replace('.', ','))

function edit(draw, start = draft?.day ?? dayKey(new Date())) {
  const kept = draft?.day === start ? draft : null
  const day = input({ type: 'date', value: start, max: dayKey(new Date()), required: true })
  const fields = new Map(corpo.SIZES.map(({ key }) => [key, input({ type: 'text', inputmode: 'decimal' })]))
  const note = textarea({ maxlength: corpo.MAX_NOTE, placeholder: 'Quem avaliou, o aparelho usado, como você estava' })
  let [known, about] = [{}, '']
  /** O que já havia no dia aparece. O que a pessoa escreveu fica, mesmo trocando a data. */
  const load = () => {
    const [sheetNow, noteNow] = [corpo.sheetOf(day.value), corpo.notes()[day.value] ?? '']
    for (const [key, control] of fields) if (control.value.trim() === written(known[key])) control.value = written(sheetNow[key])
    if (note.value.trim() === about) note.value = noteNow
    ;[known, about] = [sheetNow, noteNow]
  }
  load()
  if (kept) {
    for (const [key, value] of Object.entries(kept.typed)) fields.get(key).value = value
    note.value = kept.note
    toast('Continuando o que você não salvou')
  }
  day.addEventListener('change', () => day.value && load())
  const typed = () => Object.fromEntries([...fields].filter(([key, control]) => control.value.trim() !== written(known[key])).map(([key, control]) => [key, control.value.trim()]))
  let saved = false
  const save = async () => {
    const values = Object.fromEntries(Object.entries(typed()).map(([key, value]) => [key, value ? Number(value.replace(',', '.')) : null]))
    await corpo.save(values, day.value, note.value.trim() === about ? null : note.value)
    saved = true
    panel.close()
    draw()
  }
  const panel = sheet('Avaliação corporal', h('form', { onsubmit: (event) => event.preventDefault() },
    h('p', { class: 'text-secondary' }, 'Tudo é opcional: preencha só o que você tem. Apagar um valor tira ele desse dia.'), field('Dia', day),
    corpo.PARTS.map(([title, sizes], index) => h('details', { class: 'parte', open: index === 0 || sizes.some(({ key }) => fields.get(key).value) }, h('summary', {}, title),
      h('div', { class: 'medidas' }, sizes.map(({ key, title: name, unit }) => field(`${name} (${unit})`, fields.get(key)))))),
    field('Observações', note),
    h('div', { class: 'acoes acoes-fixas' }, button('Salvar', save, { kind: 'primary', type: 'submit' }))))
  panel.dialog.addEventListener('close', () => {
    const left = typed()
    draft = !saved && (Object.keys(left).length || note.value.trim() !== about) ? { day: day.value, typed: left, note: note.value } : null
  })
}
