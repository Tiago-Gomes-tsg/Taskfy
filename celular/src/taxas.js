// Selic, CDI, IPCA e poupança, das séries públicas do Banco Central. As regras são as de taskfy/core/services/rates_service.py.
// O endereço só leva o número da série e duas datas: nada da pessoa vai junto.
import ready from '../../taskfy/resources/financas.json' with { type: 'json' }
import * as dados from './dados.js'
import { today } from './financas.js'

const KEPT = 'taxas'
const FRESH = 6 * 3600_000
const WINDOW = 75 // Dias. A inflação de um mês sai no meio do seguinte.
const NOT_UNDERSTOOD = 'O Banco Central respondeu de um jeito que o Taskfy não entende.'

export function address(series, last) {
  const first = new Date(Date.parse(`${last}T00:00Z`) - WINDOW * 86400_000).toISOString().slice(0, 10)
  const text = (day) => day.split('-').reverse().join('/')
  return `https://api.bcb.gov.br/dados/serie/bcdata.sgs.${series}/dados?formato=json&dataInicial=${text(first)}&dataFinal=${text(last)}`
}

/** O valor mais novo até hoje. A meta da Selic vem com dias à frente. */
export function read(answer, last) {
  const found = (Array.isArray(answer) ? answer : [])
    .map((item) => [String(item?.data).split('/').reverse().join('-'), Number(item?.valor || NaN)])
    .filter(([day, value]) => /^\d{4}-\d\d-\d\d$/.test(day) && Number.isFinite(value) && day <= last)
    .sort((a, b) => (a[0] < b[0] ? 1 : -1))
  if (!found.length) throw new Error(NOT_UNDERSTOOD)
  return [found[0][1], found[0][0]]
}

/** As últimas que chegaram, e quando. Elas também aparecem sem internet. */
export function kept() {
  const { at = 0, values = {} } = dados.get(KEPT) ?? {}
  return { at, rates: ready.rates.filter((item) => values[item.key]).map((item) => ({ ...item, value: values[item.key][0], day: values[item.key][1] })) }
}

export const stale = () => !(Date.now() - kept().at < FRESH && Date.now() >= kept().at)

/** Pergunta de novo. A taxa que falhar fica com o último valor, e o motivo aparece no fim. */
export async function update(ask = fetch) {
  const last = today()
  const answers = await Promise.allSettled(ready.rates.map(async (item) => {
    let reply
    try {
      reply = await ask(address(item.series, last), { credentials: 'omit', referrerPolicy: 'no-referrer', cache: 'no-store', signal: AbortSignal.timeout(15000) })
    } catch { throw new Error('Sem internet para ver as taxas.') }
    if (!reply.ok) throw new Error('O Banco Central não respondeu agora.')
    return read(await reply.json().catch(() => null), last)
  }))
  const { at = 0, values = {} } = dados.get(KEPT) ?? {}
  const new_ = Object.fromEntries(answers.flatMap((item, index) => (item.status === 'fulfilled' ? [[ready.rates[index].key, item.value]] : [])))
  const failed = answers.find((item) => item.status === 'rejected')
  if (Object.keys(new_).length) await dados.set(KEPT, { at: failed ? at : Date.now(), values: { ...values, ...new_ } })
  if (failed) throw failed.reason
}

export const rateText = ({ value, unit }) => `${value.toFixed(2).replace('.', ',')}%${unit ? ` ${unit}` : ''}`
export const whenText = ({ day, monthly }) => (monthly ? `${day.slice(5, 7)}/${day.slice(0, 4)}` : day.split('-').reverse().join('/'))
