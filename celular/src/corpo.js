// A avaliação do corpo, igual à de taskfy/core/services/body_service.py: mude nos dois.
// Os dados são pessoais e ficam nos aparelhos da pessoa. O agente lê e anota porque ela pediu.
import { fold } from './adicionar.js'
import { numberText } from './conquistas.js'
import * as dados from './dados.js'
import { dayKey } from './tempo.js'

const [KIND, NOTE] = ['body_measure', 'body_note']
export const MAX_NOTE = 2000
// Chave, nome, unidade, menor e maior valor aceitos. Tudo é opcional, e uma chave nunca muda.
export const PARTS = [
  ['Geral', [
    ['height', 'Altura', 'cm', 50, 260],
    ['weight', 'Peso', 'kg', 20, 400],
  ]],
  ['Composição e bioimpedância', [
    ['fat', 'Gordura corporal', '%', 1, 75],
    ['fat_mass', 'Massa de gordura', 'kg', 1, 300],
    ['lean_mass', 'Massa magra', 'kg', 10, 250],
    ['muscle_mass', 'Massa muscular', 'kg', 5, 200],
    ['muscle', 'Músculo esquelético', '%', 5, 80],
    ['water', 'Água corporal', '%', 10, 90],
    ['water_mass', 'Água total', 'L', 5, 150],
    ['bone_mass', 'Massa óssea', 'kg', 1, 20],
    ['protein', 'Proteína', '%', 1, 50],
    ['visceral', 'Gordura visceral', 'nível', 1, 60],
    ['basal', 'Metabolismo basal', 'kcal', 500, 6000],
    ['body_age', 'Idade metabólica', 'anos', 5, 120],
    ['phase', 'Ângulo de fase', '°', 1, 20],
  ]],
  ['Bioimpedância por segmento', [
    ['lean_right_arm', 'Massa magra no braço direito', 'kg', 0, 100],
    ['lean_left_arm', 'Massa magra no braço esquerdo', 'kg', 0, 100],
    ['lean_trunk', 'Massa magra no tronco', 'kg', 0, 100],
    ['lean_right_leg', 'Massa magra na perna direita', 'kg', 0, 100],
    ['lean_left_leg', 'Massa magra na perna esquerda', 'kg', 0, 100],
    ['fat_right_arm', 'Gordura no braço direito', 'kg', 0, 100],
    ['fat_left_arm', 'Gordura no braço esquerdo', 'kg', 0, 100],
    ['fat_trunk', 'Gordura no tronco', 'kg', 0, 100],
    ['fat_right_leg', 'Gordura na perna direita', 'kg', 0, 100],
    ['fat_left_leg', 'Gordura na perna esquerda', 'kg', 0, 100],
  ]],
  ['Medidas', [
    ['neck', 'Pescoço', 'cm', 15, 100],
    ['shoulders', 'Ombros', 'cm', 40, 250],
    ['chest', 'Peito', 'cm', 40, 250],
    ['waist', 'Cintura', 'cm', 30, 250],
    ['belly', 'Abdômen', 'cm', 30, 250],
    ['hips', 'Quadril', 'cm', 30, 250],
    ['right_arm', 'Braço direito', 'cm', 10, 100],
    ['left_arm', 'Braço esquerdo', 'cm', 10, 100],
    ['right_flexed', 'Braço direito contraído', 'cm', 10, 100],
    ['left_flexed', 'Braço esquerdo contraído', 'cm', 10, 100],
    ['right_forearm', 'Antebraço direito', 'cm', 10, 80],
    ['left_forearm', 'Antebraço esquerdo', 'cm', 10, 80],
    ['wrist', 'Punho', 'cm', 8, 40],
    ['right_thigh', 'Coxa direita', 'cm', 20, 150],
    ['left_thigh', 'Coxa esquerda', 'cm', 20, 150],
    ['right_calf', 'Panturrilha direita', 'cm', 10, 100],
    ['left_calf', 'Panturrilha esquerda', 'cm', 10, 100],
    ['ankle', 'Tornozelo', 'cm', 10, 60],
  ]],
  ['Dobras cutâneas', [
    ['fold_triceps', 'Dobra do tríceps', 'mm', 1, 120],
    ['fold_biceps', 'Dobra do bíceps', 'mm', 1, 120],
    ['fold_subscapular', 'Dobra subescapular', 'mm', 1, 120],
    ['fold_chest', 'Dobra peitoral', 'mm', 1, 120],
    ['fold_axilla', 'Dobra axilar média', 'mm', 1, 120],
    ['fold_iliac', 'Dobra suprailíaca', 'mm', 1, 120],
    ['fold_belly', 'Dobra abdominal', 'mm', 1, 120],
    ['fold_thigh', 'Dobra da coxa', 'mm', 1, 120],
    ['fold_calf', 'Dobra da panturrilha', 'mm', 1, 120],
  ]],
  ['Saúde', [
    ['pulse', 'Frequência cardíaca em repouso', 'bpm', 20, 250],
    ['systolic', 'Pressão máxima', 'mmHg', 50, 300],
    ['diastolic', 'Pressão mínima', 'mmHg', 20, 200],
    ['oxygen', 'Saturação de oxigênio', '%', 50, 100],
  ]],
  ['Testes físicos', [
    ['vo2', 'VO₂ máximo', 'ml/kg/min', 5, 100],
    ['pushups', 'Flexões sem parar', 'rep.', 1, 1000],
    ['situps', 'Abdominais em 1 minuto', 'rep.', 1, 300],
    ['plank', 'Prancha', 's', 1, 36000],
    ['reach', 'Sentar e alcançar', 'cm', 0, 100],
    ['right_grip', 'Força da mão direita', 'kg', 1, 150],
    ['left_grip', 'Força da mão esquerda', 'kg', 1, 150],
  ]],
].map(([title, sizes]) => [title, sizes.map(([key, name, unit, least, most]) => ({ key, title: name, unit, least, most }))])
export const SIZES = PARTS.flatMap(([, sizes]) => sizes)
export const sizeOf = (key) => SIZES.find((item) => item.key === key)
export const dayText = (day) => day.split('-').reverse().join('/')

/** Os valores de cada medida que tem algum, do mais antigo para o mais novo. */
export function history() {
  const found = {}
  for (const item of dados.list(KIND).sort((a, b) => a.day.localeCompare(b.day))) {
    if (sizeOf(item.measure)) (found[item.measure] ??= []).push({ uid: item.uid, day: item.day, value: item.value })
  }
  return found
}

export const notes = () => Object.fromEntries(dados.list(NOTE).filter((item) => item.note).map((item) => [item.day, item.note]))

/** Os dias com avaliação, mesmo de uma medida só, do mais novo para o mais antigo. */
export const days = () => [...new Set([...Object.values(history()).flat().map((item) => item.day), ...Object.keys(notes())])].sort().reverse()

/** O que foi medido em um dia, na ordem da tela. */
export function sheetOf(day) {
  const all = history()
  return Object.fromEntries(SIZES.map(({ key }) => [key, all[key]?.find((item) => item.day === day)?.value]).filter(([, value]) => value !== undefined))
}

/** O último valor de cada medida antes de um dia. */
export const before = (day) => Object.fromEntries(Object.entries(history()).map(([key, values]) => [key, values.findLast((item) => item.day < day)]).filter(([, item]) => item))

/** Tudo ou nada. Um segundo valor no mesmo dia fica no lugar do primeiro, e um nulo tira o que havia. */
export async function save(values, day = dayKey(new Date()), note = null) {
  if (!/^\d{4}-\d\d-\d\d$/.test(day) || day > dayKey(new Date())) throw new Error('Escolha hoje ou um dia que já passou.')
  const entries = Object.entries(values)
  if (!entries.length && note === null) throw new Error('Preencha pelo menos um campo.')
  for (const [key, value] of entries) {
    const { title, unit, least, most } = sizeOf(key)
    if (value !== null && !(value >= least && value <= most)) throw new Error(`${title}: use um valor de ${numberText(least)} a ${numberText(most)}${unit && ` ${unit}`}.`)
  }
  if (note !== null && note.trim().length > MAX_NOTE) throw new Error(`As observações vão até ${numberText(MAX_NOTE)} letras.`)
  await dados.saveAll(await Promise.all(entries.filter(([, value]) => value !== null).map(async ([measure, value]) => {
    const mark = `${measure}|${day}`
    return [await dados.uidOf(KIND, '', mark), KIND, { mark, measure, day, value: Math.round(value * 100) / 100 }]
  })))
  for (const [key, value] of entries) if (value === null) await erase(key, day)
  if (note !== null) await saveNote(day, note.trim())
}
async function erase(key, day) {
  const found = history()[key]?.find((item) => item.day === day)
  if (found) await dados.erase(found.uid)
}
async function saveNote(day, note) {
  if (note) return dados.save(await dados.uidOf(NOTE, '', day), NOTE, { day, note })
  const found = dados.list(NOTE).find((item) => item.day === day)
  if (found) await dados.erase(found.uid)
}

export const remove = (uid) => dados.erase(uid)
export async function removeDay(day) {
  for (const key of Object.keys(sheetOf(day))) await erase(key, day)
  await saveNote(day, '')
}

const near = (value, digits) => Math.floor(value * 10 ** digits + 0.5) / 10 ** digits

/** O que sai dos valores do mesmo dia. Só a altura pode ser de antes. */
export function calculated(day) {
  const sheet = sheetOf(day)
  const { weight, fat, waist, hips } = sheet
  const height = sheet.height || before(day).height?.value
  const folds = Object.entries(sheet).filter(([key]) => key.startsWith('fold_')).map(([, value]) => value)
  return [
    weight && height && ['IMC', numberText(near(weight / (height / 100) ** 2, 1))],
    weight && fat && !('fat_mass' in sheet) && ['Massa de gordura', `${numberText(near((weight * fat) / 100, 1))} kg`],
    weight && fat && !('lean_mass' in sheet) && ['Massa magra', `${numberText(near((weight * (100 - fat)) / 100, 1))} kg`],
    waist && hips && ['Cintura dividida pelo quadril', numberText(near(waist / hips, 2))],
    waist && height && ['Cintura dividida pela altura', numberText(near(waist / height, 2))],
    folds.length > 1 && [`Soma de ${folds.length} dobras`, `${numberText(near(folds.reduce((sum, value) => sum + value, 0), 1))} mm`],
  ].filter(Boolean)
}

/** Uma mudança. Sem dizer se é boa ou ruim: isso depende do que a pessoa quer. */
export function change(size, first, last) {
  const value = sizeText(size.key, last.value)
  const gain = first ? gainText(size.key, first, last.value) : ''
  return { size, first, last, value, gain, text: `${size.title}: ${value}${gain && ` (${gain})`}` }
}
export function gainText(key, { day, value: earlier }, now) {
  if (now === earlier) return `igual a ${dayText(day)}`
  return `${now > earlier ? '+' : '−'}${sizeText(key, Math.abs(now - earlier))} desde ${dayText(day)}`
}

/** Cada medida tirada em um período, ao lado da última de antes dele ou da primeira dele. */
export function changes(start, end) {
  const [earlier, all] = [before(start), history()]
  return SIZES.flatMap((size) => {
    const inside = (all[size.key] ?? []).filter((item) => item.day >= start && item.day <= end)
    return inside.length ? [change(size, earlier[size.key] ?? (inside.length > 1 ? inside[0] : null), inside.at(-1))] : []
  })
}

// Em texto, para o agente.

export function dayLines(day) {
  const [sheet, note] = [sheetOf(day), notes()[day]]
  if (!Object.keys(sheet).length && !note) return [`Nenhuma avaliação em ${dayText(day)}.`]
  return [`Avaliação de ${dayText(day)}`, ...changes(day, day).map((item) => item.text),
    ...calculated(day).map(([title, value]) => `${title}, calculado: ${value}`), ...(note ? [`Observações: ${note}`] : [])]
}

/** O valor mais novo de tudo e os dias das avaliações. */
export function latestLines() {
  const [all, dates] = [history(), days()]
  if (!dates.length) return ['Nenhum dado do corpo ainda.']
  const index = massIndex(all)
  return [...SIZES.filter(({ key }) => all[key]).map((size) => {
    const values = all[size.key]
    return `${change(size, values.length > 1 ? values[0] : null, values.at(-1)).text}, em ${dayText(values.at(-1).day)}`
  }), ...(index ? [`IMC, calculado: ${numberText(index)}`] : []), `Dias com avaliação (${dates.length}): ${dates.slice(0, 30).map(dayText).join('; ')}`]
}

/** Todos os valores de uma medida. */
export function measureLines(name) {
  const size = sizeByName(name)
  const values = history()[size.key]
  return values ? [size.title, ...values.map((item) => `${dayText(item.day)}: ${sizeText(size.key, item.value)}`)] : [`${size.title}: nada anotado ainda.`]
}

export function sizeByName(name) {
  const found = SIZES.find((size) => fold(size.title) === fold(name.trim()))
  if (!found) throw new Error(`Não existe a medida “${name}”. As que existem são estas. ${PARTS.map(([title, sizes]) => `${title}: ${sizes.map((size) => size.title).join(', ')}`).join('. ')}.`)
  return found
}

/** O IMC, com a altura e o peso mais recentes. */
export const massIndex = ({ height, weight }) => (height && weight ? near(weight.at(-1).value / (height.at(-1).value / 100) ** 2, 1) : null)

export function sizeText(key, value) {
  const { unit } = sizeOf(key)
  return unit === 'nível' ? `nível ${numberText(value)}` : numberText(value) + ('%°'.includes(unit) ? unit : ` ${unit}`)
}
