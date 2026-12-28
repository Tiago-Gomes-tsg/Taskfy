import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { register } from 'node:module'
import { before, test } from 'node:test'

register(`data:text/javascript,${encodeURIComponent(`export async function load(url, context, next) {
  return url.endsWith('.json') ? next(url, { ...context, importAttributes: { type: 'json' } }) : next(url, context)
}`)}`)
const dados = await import('../src/dados.js')
const cronograma = await import('../src/cronograma.js')
const { explain, levelOf, run } = await import('../src/agente/ferramentas.js')

before(() => dados.open('cronograma-agente'))
const today = cronograma.today()
const ahead = (days) => cronograma.shift(today, days)

test('a IA entrevista, guarda a rotina e monta a semana', async () => {
  assert.match(await run('ver_cronograma', {}), /Ainda falta perguntar: dormir, trabalho/)
  assert.match(await run('horarios_livres', {}), /ainda não contou/)
  const answer = await run('guardar_rotina', {
    compromissos: [
      { tipo: 'dormir', comeca: '23:00', termina: '07:00' },
      { tipo: 'trabalho', dias: ['segunda', 'terca'], comeca: '09:00', termina: '17:00', ida: 20 },
      { tipo: 'almoco', comeca: '12:00', termina: '13:00', revisar_cartoes: true },
    ],
    nao_tem: ['faculdade'],
  })
  assert.match(answer, /Ainda falta perguntar/)
  assert.doesNotMatch(answer, /trabalho|faculdade/)
  await run('guardar_materias', { materias: [{ nome: 'História', foco: 'foco' }, { nome: 'Física', dias: ['terca'] }] })
  assert.deepEqual(cronograma.subjects().map((item) => [item.name, item.focus]), [['História', 4], ['Física', 2]])
  const shown = await run('ver_cronograma', {})
  for (const part of ['20 min de ida', 'História', 'pode cair em terca', 'cartões de']) assert.ok(shown.includes(part), part)

  assert.ok(shown.includes('acorda em segunda'))
  assert.doesNotMatch(answer, /Sem tempo de ida/)
  assert.match(await run('guardar_rotina', { compromissos: [{ tipo: 'curso ou aula particular', nome: 'Aula de canto', dias: ['sabado'] }] }), /Sem tempo de ida e volta: Aula de canto/)
  const singing = cronograma.items().find((item) => item.title === 'Aula de canto')
  assert.deepEqual([singing.ready, singing.going, singing.coming], [0, 0, 0])
  await cronograma.removeItem(singing.uid)

  await assert.rejects(run('guardar_rotina', { compromissos: [{ tipo: 'jantar' }, { tipo: 'outra coisa', nome: 'Violão', comeca: '99:00' }] }))
  assert.equal(cronograma.items().length, 3, 'um valor errado deixa tudo como estava')
  await assert.rejects(run('guardar_materias', { materias: [{ nome: 'Física', caderno: 'Não existe' }] }))
  await assert.rejects(run('guardar_rotina', { compromissos: [{ tipo: 'inventado' }] }))
  await run('ajustar_estudo', { minutos_por_estudo: 30, dias_de_descanso: ['domingo'], melhor_hora: 'manha' })
  const { block_minutes: minutes, rest_days: rest, best_time: best } = cronograma.routine()
  assert.deepEqual([minutes, rest, best], [30, '6', 'morning'])
})

test('a IA muda um estudo, um dia e uma sequência', async () => {
  const day = [1, 2, 3].map(ahead).find((one) => cronograma.agenda(one).some((item) => item.kind === 'study'))
  const first = cronograma.agenda(day).find((item) => item.kind === 'study')
  assert.ok((await run('ver_cronograma', { dia: day })).includes(first.mark))
  const begin = first.start
  await run('remarcar_estudo', { id: first.mark, acao: 'atrasar', minutos: 15 })
  assert.ok(cronograma.find(first.mark).start >= begin + 15)
  await run('remarcar_estudo', { id: first.mark, acao: 'passar', dia: ahead(5), comeca: '20:00' })
  assert.deepEqual([cronograma.find(first.mark).day, cronograma.find(first.mark).start], [ahead(5), 20 * 60])
  await run('remarcar_estudo', { id: first.mark, acao: 'passar', dia: today, comeca: '08:00' })
  await run('remarcar_estudo', { id: first.mark, acao: 'feito' })
  assert.ok(cronograma.find(first.mark).done_at)

  const lunch = () => cronograma.dayItems(ahead(1)).find((part) => part.item.kind === 'lunch')
  await run('mudar_dia', { dia: ahead(1), compromisso: 'almoço', comeca: '14:00', termina: '15:00' })
  assert.equal(lunch().first, 14 * 60)
  await run('mudar_dia', { dia: ahead(1), compromisso: 'Almoço', voltar: true })
  assert.equal(lunch().first, 12 * 60)
  await run('mudar_dia', { dia: ahead(1), compromisso: 'Almoço', nao_tem: true })
  assert.equal(lunch(), undefined)
  await run('mudar_dia', { dia: ahead(1), compromisso: 'Dentista', comeca: '10:00', termina: '11:00' })
  assert.ok(cronograma.dayItems(ahead(1)).some((part) => part.title === 'Dentista'))

  await run('mudar_semana_de_estudo', { acao: 'por', materia: 'física', dia: 'sexta', comeca: '20:00', minutos: 40 })
  const mine = () => cronograma.blocks().find((block) => block.fixed && block.kind === 'study')
  assert.deepEqual([mine().weekday, mine().start, mine().minutes], [4, 20 * 60, 40])
  await run('mudar_semana_de_estudo', { acao: 'mudar', id: mine().uid.slice(0, 8), comeca: '20:30' })
  assert.equal(mine().start, 20 * 60 + 30)
  await run('mudar_semana_de_estudo', { acao: 'tirar', id: mine().uid.slice(0, 8) })
  assert.equal(mine(), undefined)
  await run('montar_cronograma', { refazer_tudo: true })

  assert.match(await run('registrar_estudo', { materia: 'Física', minutos: 25 }), /Física: 1 dias/)
  await run('registrar_estudo', { treino: true })
  await run('configurar_sequencia', { sequencia: 'Física', dias: ['terca', 'quinta'], perdoa: 2, minimo: 20 })
  const { rule } = cronograma.streaks().find((item) => item.title === 'Física')
  assert.deepEqual([rule.weekdays, rule.grace, rule.minutes], ['1,3', 2, 20])
  await run('guardar_rotina', { compromissos: [
    { tipo: 'jantar', comeca: '19:00', termina: '21:00', horario_varia: true }, { tipo: 'dormir', dias: ['domingo'], horario_varia: true },
    { tipo: 'academia', dias: ['segunda'], comeca: '18:00', termina: '19:00', folga_depois: 20 },
  ] })
  const listed = await run('ver_cronograma', {})
  for (const part of ['em algum momento desse horário', 'noite sem hora', '20 min de folga depois']) assert.ok(listed.includes(part), part)
  await run('configurar_sequencia', { sequencia: 'Academia', compensa: false })
  assert.equal(cronograma.streaks({ hidden: true }).find((item) => item.key === 'gym').rule.makeup, 0)
  assert.match(await run('ver_cronograma', {}), /cobre a falta: desligado/)
  assert.ok(listed.includes('noites de domingo'))
  assert.match(await run('configurar_sequencia', { sequencia: 'Academia', compensa: true }), /cobre a falta: ligado/)
  await run('guardar_rotina', { compromissos: [
    { tipo: 'esporte ou caminhada', dias: ['quarta', 'sabado'], um_so_dia: 'sabado', sem_estudo_depois: true },
    { tipo: 'outra coisa', folga: true, no_lugar_de: 'Trabalho', dias: ['quinta'], a_cada_semanas: 5, desde: ahead(7) },
  ] })
  const next = ahead(7 - cronograma.weekdayOf(today))
  const wednesday = cronograma.shift(next, 2)
  await run('mudar_dia', { dia: wednesday, compromisso: 'Esporte ou caminhada', e_neste_dia: true })
  assert.equal(cronograma.either(next)[0].chosen, wednesday)
  const different = await run('ver_cronograma', { dia: next, dias: 7 })
  for (const part of ['quase sempre sábado', 'sem estudo depois', 'a cada 5 semanas', 'Folga: não tem Trabalho', 'diferente das outras: Folga', 'um dia ou outro']) assert.ok(different.includes(part), part)
  await run('mudar_dia', { dia: wednesday, compromisso: 'Esporte ou caminhada', nao_tem: true })
  assert.equal(cronograma.either(next)[0].chosen, null)
  await run('mudar_dia', { dia: ahead(1), compromisso: 'Jantar', termina: '21:30' })
  assert.equal(cronograma.dayItems(ahead(1)).find((part) => part.item.kind === 'dinner').last, 21 * 60 + 30)
  await run('pausar_cronograma', { de: ahead(9), ate: ahead(10), motivo: 'Feriado' })
  assert.ok(cronograma.paused(ahead(10)) && !cronograma.paused(ahead(11)))
})

test('mudar o cronograma pede a confirmação da pessoa', () => {
  assert.equal(levelOf('guardar_rotina', {}), 'change')
  assert.equal(levelOf('ver_cronograma', {}), 'read')
  assert.match(explain('montar_cronograma', { refazer_tudo: true }), /refazer_tudo/)
})
