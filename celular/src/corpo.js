// Altura, peso e medidas do corpo, iguais às de taskfy/core/services/body_service.py.
// São pessoais: ficam nos aparelhos da pessoa, e o agente não tem ferramenta para ler.
import { numberText } from './conquistas.js'
import * as dados from './dados.js'
import { dayKey } from './tempo.js'

const KIND = 'body_measure'
// Chave, nome, unidade, menor e maior valor aceitos.
export const SIZES = [
  ['height', 'Altura', 'cm', 50, 260],
  ['weight', 'Peso', 'kg', 20, 400],
  ['fat', 'Gordura corporal', '%', 1, 75],
  ['neck', 'Pescoço', 'cm', 15, 100],
  ['shoulders', 'Ombros', 'cm', 40, 250],
  ['chest', 'Peito', 'cm', 40, 250],
  ['waist', 'Cintura', 'cm', 30, 250],
  ['belly', 'Abdômen', 'cm', 30, 250],
  ['hips', 'Quadril', 'cm', 30, 250],
  ['right_arm', 'Braço direito', 'cm', 10, 100],
  ['left_arm', 'Braço esquerdo', 'cm', 10, 100],
  ['right_thigh', 'Coxa direita', 'cm', 20, 150],
  ['left_thigh', 'Coxa esquerda', 'cm', 20, 150],
  ['right_calf', 'Panturrilha direita', 'cm', 10, 100],
  ['left_calf', 'Panturrilha esquerda', 'cm', 10, 100],
].map(([key, title, unit, least, most]) => ({ key, title, unit, least, most }))
export const sizeOf = (key) => SIZES.find((item) => item.key === key)

/** Os valores de cada medida que tem algum, do mais antigo para o mais novo. */
export function history() {
  const found = {}
  for (const item of dados.list(KIND).sort((a, b) => a.day.localeCompare(b.day))) {
    if (sizeOf(item.measure)) (found[item.measure] ??= []).push({ uid: item.uid, day: item.day, value: item.value })
  }
  return found
}

/** Tudo ou nada. Um segundo valor no mesmo dia fica no lugar do primeiro. */
export async function save(values, day = dayKey(new Date())) {
  if (!/^\d{4}-\d\d-\d\d$/.test(day) || day > dayKey(new Date())) throw new Error('Escolha hoje ou um dia que já passou.')
  const entries = Object.entries(values)
  if (!entries.length) throw new Error('Preencha pelo menos uma medida.')
  for (const [key, value] of entries) {
    const { title, unit, least, most } = sizeOf(key)
    if (!(value >= least && value <= most)) throw new Error(`${title}: use um valor de ${numberText(least)} a ${numberText(most)} ${unit}.`)
  }
  await dados.saveAll(await Promise.all(entries.map(async ([measure, value]) => {
    const mark = `${measure}|${day}`
    return [await dados.uidOf(KIND, '', mark), KIND, { mark, measure, day, value: Math.round(value * 100) / 100 }]
  })))
}

export const remove = (uid) => dados.erase(uid)

/** O IMC, com a altura e o peso mais recentes. */
export function massIndex({ height, weight }) {
  return height && weight ? Math.round((weight.at(-1).value / (height.at(-1).value / 100) ** 2) * 10) / 10 : null
}

export const sizeText = (key, value) => numberText(value) + (sizeOf(key).unit === '%' ? '%' : ` ${sizeOf(key).unit}`)
