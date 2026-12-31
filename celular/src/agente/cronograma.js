// O cronograma nas mãos do agente, com as mesmas ferramentas de taskfy/integrations/agents/tools_schedule.py: mude nos dois.
import { fold } from '../adicionar.js'
import * as cronograma from '../cronograma.js'
import * as dados from '../dados.js'
import * as reposicao from '../reposicao.js'
import { localIso } from '../tempo.js'

const { DATA, FOCUS, LIMITS, clock, daysOf, duration } = cronograma
const DAYS = ['segunda', 'terca', 'quarta', 'quinta', 'sexta', 'sabado', 'domingo']
const KINDS = Object.fromEntries(DATA.kinds.map((kind) => [fold(kind.name), kind.key]))
const NAMES = Object.fromEntries(Object.entries(KINDS).map(([name, key]) => [key, name]))
const USUAL = Object.fromEntries(DATA.kinds.map((kind) => [kind.key, kind]))
const LEVELS = { foco: 4, normal: 2, manter: 1, pausada: 0 }
const ADJUSTMENTS = {
  minutos_por_estudo: 'block_minutes', pausa: 'break_minutes', maximo_em_dia_cheio: 'busy_max', maximo_em_dia_livre: 'free_max',
  lazer_por_dia: 'leisure_minutes', materias_por_dia: 'per_day', minutos_de_cartoes: 'light_minutes', dias_de_antecedencia: 'days_ahead',
}
const BEST = Object.fromEntries(DATA.times.map(([key, name]) => [fold(name), key]))
const MOVES = ['feito', 'atrasar', 'passar', 'pular', 'desfazer']
const STATES = { done: 'hoje já conta', due: 'falta o de hoje', free: 'hoje não é dia' }
const DAY = 'Dia, AAAA-MM-DD. Vazio é hoje'
const HOUR = 'Hora, como 07:30'
const INTERVIEW = 'Para montar o cronograma com a pessoa, comece por aqui: a resposta diz o que ela ainda não contou. Pergunte uma coisa '
  + 'de cada vez, com palavras simples, e nunca invente horários: sono, trabalho, faculdade, almoço, jantar, academia, lazer, '
  + 'quanto leva para se arrumar, ir e voltar, se alguma hora varia ou costuma atrasar, o que cai em um dia ou outro, escala e folga, o que mais existe na semana, o que ela estuda e qual é o foco agora. Guarde '
  + 'com guardar_rotina e guardar_materias, que já montam a semana, mostre como ficou e pergunte o que mudar.'

const covers = (streak) => (streak.key === 'gym' ? `, treino em outro dia da semana cobre a falta: ${streak.rule.makeup ?? 1 ? 'ligado' : 'desligado'}` : '')
const short = (uid) => uid.slice(0, 8)
function byId(items, given, what) {
  const found = String(given ?? '').length >= 6 ? items.filter((item) => item.uid.startsWith(given)) : []
  if (found.length !== 1) throw new Error(`${what} ${given} não existe. Confira com ver_cronograma.`)
  return found[0]
}
function one(items, name, what, of = (item) => item.name) {
  const found = items.filter((item) => fold(of(item)) === fold(String(name ?? '').trim()))
  if (found.length !== 1) throw new Error(`${what} “${name}” não existe. Existem: ${items.map(of).join(', ') || 'nenhuma'}.`)
  return found[0]
}
function dayOf(value, empty = null) {
  const text = (value ?? '').trim()
  if (!text && empty) return empty
  if (!/^\d{4}-\d\d-\d\d$/.test(text) || Number.isNaN(new Date(`${text}T12:00`).getTime())) throw new Error('O dia precisa ser AAAA-MM-DD.')
  return text
}
const weekdays = (names) => names.map((name) => DAYS.indexOf(name)).join(',')
const names = (days) => daysOf(days).map((day) => DAYS[day]).join(', ') || 'nenhum dia'
const told = (changes, text) => [text, ...changes].join('\n')
const capital = (text) => text.replace(/^./, (letter) => letter.toUpperCase())
const given = (item, pairs) => Object.fromEntries(Object.entries(pairs).filter(([key]) => item[key] !== undefined).map(([key, name]) => [name, item[key]]))

function after() {
  const missing = cronograma.questions().map((kind) => kind.name.toLowerCase())
  return cronograma.summary() + (missing.length ? `\nAinda falta perguntar: ${missing.join(', ')}.` : '')
}

/** Junta as ferramentas às do agente deste celular. */
export function addTools(tool, text, number) {
  const flag = (description) => ({ type: 'boolean', description })
  const list = (items, description) => ({ type: 'array', items, description })
  const objects = (properties, required, description) => list({ type: 'object', properties, required, additionalProperties: false }, description)
  const days = (description) => list(text('Dia', ...DAYS), description)

  tool('ver_cronograma', 'read', `Mostra a rotina, as matérias, a semana de estudo, os estudos dos próximos dias, com id, e as sequências de dias seguidos. ${INTERVIEW}`,
    { dia: text(DAY), dias: number('Quantos dias de estudos mostrar, de 1 a 14. O normal é 3') }, [],
    async ({ dia, dias = 3 }) => {
      const first = dayOf(dia, cronograma.today())
      await cronograma.refresh()
      const how = cronograma.routine()
      const missing = cronograma.questions().map((kind) => NAMES[kind.key])
      const subjects = new Map(cronograma.subjects().map((item) => [item.uid, item.name]))
      const lines = missing.length ? [`Ainda falta perguntar: ${missing.join(', ')}.`] : []
      lines.push('Rotina:', ...cronograma.items().map((item) => {
        const way = [['antes', item.ready], ['de ida', item.going], ['de volta', item.coming], ['de folga depois', item.spare]].filter(([, value]) => value).map(([name, value]) => `, ${value} min ${name}`)
        if (item.loose) way.push(item.kind === 'sleep' ? ', noite sem hora' : ', em algum momento desse horário')
        way.push(...cronograma.rhythm(item).map((part) => `, ${part}`))
        return `- [${short(item.uid)}] ${item.title} (${NAMES[item.kind] ?? item.kind}): ${clock(item.starts)} a ${clock(item.ends)}, ${item.kind !== 'sleep' ? '' : item.loose ? 'noites de ' : 'acorda em '}${names(item.weekdays)}${way.join('')}`
      }))
      const best = Object.entries(BEST).find(([, key]) => key === how.best_time)?.[0] ?? 'tanto faz'
      lines.push(`Ajustes: ${Object.entries(ADJUSTMENTS).map(([name, key]) => `${name} ${how[key]}`).join(', ')}, melhor_hora ${best}, descanso ${names(how.rest_days)}`)
      lines.push('Matérias:', ...cronograma.balance().map(({ subject, minutes, count }) =>
        `- ${subject.name}: ${FOCUS.find(([value]) => value === subject.focus)[1]}, ${duration(minutes)} por semana em ${count}, pode cair em ${names(subject.weekdays)}`))
      lines.push(`Semana. ${cronograma.summary()}`, ...cronograma.blocks().map((block) => {
        const what = block.kind === 'free' ? 'livre' : `${block.kind === 'cards' ? 'cartões de ' : ''}${subjects.get(block.subject_id) ?? ''}`
        return `- [${short(block.uid)}] ${DAYS[block.weekday]}, ${clock(block.start)}, ${block.minutes} min: ${what}${block.fixed ? ', posto à mão' : ''}`
      }))
      for (let step = 0; step < Math.max(1, Math.min(14, dias)); step += 1) {
        const day = cronograma.shift(first, step)
        const special = step === 0 || cronograma.weekdayOf(day) === 0 ? cronograma.special(day) : []
        lines.push(`${capital(cronograma.dayText(day))} (${day})${cronograma.paused(day) ? ', em pausa' : ''}:`, ...(special.length ? [`- esta semana é diferente das outras: ${special.join(', ')}`] : []), ...cronograma.daysOff(day).map(([name, other]) => `- ${name}: não tem ${other}`),
          ...cronograma.either(day).filter((part) => part.days.includes(day)).map((part) => `- ${part.item.title}, um dia ou outro, nesta semana: ${part.chosen ? cronograma.dayText(part.chosen) : 'não tem'}`), ...[reposicao.about(day)].filter(Boolean).map((workout) => `- academia: ${workout}`), ...cronograma.agenda(day).map((item) =>
          `- [${item.mark}] ${clock(item.start)}, ${item.minutes} min: ${cronograma.titleOf(item)}${item.done_at ? ' [feito]' : item.skipped_at ? ' [pulado]' : ''}`))
      }
      lines.push('Sequências:', ...cronograma.streaks().map((item) =>
        `- ${item.title}: ${item.count} dias, recorde ${item.best}, ${STATES[item.today]}, pede ${names(item.rule.weekdays)}, perdoa ${item.rule.grace} por semana${covers(item)}${item.owed ? `, falta compensar ${item.owed} até domingo` : ''}`))
      return lines.join('\n')
    })

  tool('guardar_rotina', 'change', 'Guarda o que a pessoa faz toda semana e monta o cronograma em volta. Um compromisso com o id de ver_cronograma muda, e sem id é criado. Em um novo, diga dias e horas, senão valem os comuns do tipo. Tempo de se arrumar, de ida e de volta só entra se for dito.',
    {
      compromissos: objects({
        id: text('Id, para mudar um que existe'), tipo: text('Tipo', ...Object.keys(KINDS)), nome: text('Nome, quando o tipo não basta'), dias: days('Dias da semana. No sono de sempre, os dias em que acorda. Na noite sem hora, as noites em que se deita'),
        comeca: text(`${HOUR}. No sono, a de deitar`), termina: text(`${HOUR}. No sono, a de acordar`), se_arrumar: number('Minutos para se arrumar antes. No sono, para desacelerar'),
        ida: number('Minutos de ida'), volta: number('Minutos de volta. No sono, da hora de acordar até estar pronto'), horario_varia: flag('Acontece em algum momento entre comeca e termina, como um almoço das 11:30 às 13:00. No tipo dormir, é a noite sem hora: nenhum estudo depois de comeca nem antes de termina, que vale na manhã seguinte a cada noite de dias, e o sono normal continua em outro compromisso'),
        folga_depois: number('Minutos sem estudo depois, para quem costuma sair mais tarde'), um_so_dia: text('Acontece em um só dos dias marcados, e este é o mais comum. Confirme a semana com mudar_dia', ...DAYS), sem_estudo_depois: flag('Nenhum estudo depois dele, até o fim do dia'),
        a_cada_semanas: number('De quantas em quantas semanas, para escala. 1 é toda semana'), desde: text('Uma data em que acontece, AAAA-MM-DD, para contar a_cada_semanas'),
        no_lugar_de: text('Nome do compromisso da rotina que não acontece nos dias deste. Guarde o outro antes'), folga: flag('É uma folga: não ocupa horário, só tira o que está em no_lugar_de'),
        revisar_cartoes: flag('Uns cartões leves durante, como no almoço. Só se a pessoa quiser'),
      }, ['tipo'], 'O que existe na semana'),
      nao_tem: list(text('Tipo', ...Object.keys(KINDS)), 'Tipos que a pessoa disse não ter, para ninguém perguntar de novo'), tirar: list(text('Id'), 'Ids do que sai da rotina'),
    }, [],
    async ({ compromissos = [], nao_tem = [], tirar = [] }) => {
      const everyone = cronograma.items()
      const ready = compromissos.slice(0, 40).map((item) => [{
        kind: KINDS[item.tipo], ...(item.folga && { title: 'Folga' }), ...given(item, { nome: 'title', comeca: 'starts', termina: 'ends', se_arrumar: 'ready', ida: 'going', volta: 'coming', revisar_cartoes: 'light', folga_depois: 'spare', horario_varia: 'loose', sem_estudo_depois: 'closes', a_cada_semanas: 'every', desde: 'since' }),
        ...(item.um_so_dia !== undefined && { usual: DAYS.indexOf(item.um_so_dia) }), ...(item.folga && { starts: 0, ends: 0 }),
        ...(item.no_lugar_de !== undefined && { cancels: item.no_lugar_de ? one(everyone, item.no_lugar_de, 'O compromisso', (other) => other.title).mark : '' }),
        ...(item.dias && { weekdays: weekdays(item.dias) }),
      }, item.id ? byId(everyone, item.id, 'O compromisso').uid : null])
      const gone = tirar.map((id) => byId(everyone, id, 'O compromisso').uid)
      const fresh = ready.filter(([, uid]) => !uid).map(([values]) => values)
      if (fresh.length) await cronograma.saveItems(fresh) // Primeiro, porque um valor errado aqui deixa tudo como estava.
      for (const [values, uid] of ready) if (uid) await cronograma.saveItem(values, uid)
      for (const kind of nao_tem) await cronograma.answerNo(KINDS[kind])
      for (const uid of gone) await cronograma.removeItem(uid)
      // Nem tudo tem caminho, então ninguém adivinha.
      const away = fresh.filter((item) => USUAL[item.kind].going && item.going === undefined && item.coming === undefined && !item.cancels).map((item) => item.title || USUAL[item.kind].name)
      return after() + (away.length ? `\nSem tempo de ida e volta: ${away.join(', ')}. Se tiver, pergunte e guarde.` : '')
    })

  tool('guardar_materias', 'change', 'Guarda o que a pessoa estuda e monta o cronograma. Uma matéria com o mesmo nome muda. A que está em foco ganha mais tempo, e as outras diminuem.',
    {
      materias: objects({
        nome: text('Nome'), foco: text('Quanto importa agora', ...Object.keys(LEVELS)), dias: days('Dias em que pode cair'), minutos: number('Minutos de cada estudo. 0 usa o de sempre'),
        minutos_por_semana: number('Minutos por semana. 0 divide pelo foco'), caderno: text('Nome do caderno dela'), baralho: text('Nome do baralho de cartões dela'),
      }, ['nome'], 'Matérias'),
      tirar: list(text('Nome'), 'Nomes das matérias que saem'),
    }, [],
    async ({ materias = [], tirar = [] }) => {
      const ready = materias.slice(0, 40).map((item) => ({
        ...given(item, { nome: 'name', minutos: 'minutes', minutos_por_semana: 'weekly_minutes' }), ...(item.foco && { focus: LEVELS[item.foco] }), ...(item.dias && { weekdays: weekdays(item.dias) }),
        ...(item.caderno && { notebook_id: one(dados.list('notebook'), item.caderno, 'O caderno').uid }), ...(item.baralho && { deck_id: one(dados.list('deck'), item.baralho, 'O baralho').uid }),
      }))
      const gone = tirar.map((name) => one(cronograma.subjects(), name, 'A matéria').uid)
      if (ready.length) await cronograma.saveSubjects(ready)
      for (const uid of gone) await cronograma.removeSubject(uid)
      return after()
    })

  tool('ajustar_estudo', 'change', 'Muda como o cronograma é montado, e o monta de novo. Só o que vier muda.',
    {
      ...Object.fromEntries(Object.entries(ADJUSTMENTS).map(([name, key]) => [name, number(`${LIMITS[key].name}, de ${LIMITS[key].min} a ${LIMITS[key].max}`)])),
      melhor_hora: text('Quando a pessoa rende mais', ...Object.keys(BEST)), dias_de_descanso: days('Dias sem estudo'), criar_tarefas: flag('Se os estudos viram tarefas sozinhos'),
    }, [],
    async ({ melhor_hora: best, dias_de_descanso: rest, criar_tarefas: tasks, ...values }) => {
      const changes = { ...given(values, ADJUSTMENTS), ...(best && { best_time: BEST[best] }), ...(rest && { rest_days: weekdays(rest) }), ...(tasks !== undefined && { make_tasks: tasks }) }
      if (!Object.keys(changes).length) throw new Error('Diga o que mudar.')
      return cronograma.saveRoutine(changes)
    })

  tool('montar_cronograma', 'change', 'Monta a semana de estudo de novo. O que a pessoa pôs à mão fica, a menos que ela peça para refazer tudo.',
    { refazer_tudo: flag('Refaz também o que ela pôs à mão. Só se ela pedir') }, [], ({ refazer_tudo = false }) => cronograma.rebuild(refazer_tudo))

  tool('mudar_semana_de_estudo', 'change', 'Põe, muda ou tira um horário de estudo de toda semana.',
    {
      acao: text('O que fazer. soltar deixa o cronograma mover de novo um horário posto à mão', 'por', 'mudar', 'tirar', 'soltar'), id: text('Id do horário, mostrado por ver_cronograma. Só não serve para por'), materia: text('Nome da matéria'), dia: text('Dia da semana', ...DAYS),
      comeca: text(HOUR), minutos: number('Duração'), so_cartoes: flag('Só revisar cartões'),
    }, ['acao'],
    async ({ acao, id, materia, dia, comeca, minutos, so_cartoes: cards }) => {
      if (acao === 'por' && !(materia && dia && comeca)) throw new Error('Diga a matéria, o dia e a hora.')
      const uid = acao === 'por' ? null : byId(cronograma.blocks(), id, 'O horário').uid
      if (acao === 'tirar') return cronograma.freeBlock(uid)
      if (acao === 'soltar') return cronograma.releaseBlock(uid)
      return cronograma.saveBlock({
        ...(materia && { subject_id: one(cronograma.subjects(), materia, 'A matéria').uid }), ...(dia && { weekday: DAYS.indexOf(dia) }), ...(comeca && { start: comeca }),
        ...(minutos && { minutes: minutos }), ...(cards !== undefined && { kind: cards ? 'cards' : 'study' }),
      }, uid)
    })

  tool('remarcar_estudo', 'change', 'Marca um estudo como feito, atrasa, passa para outro dia, pula ou desfaz. Vale só para aquela vez.',
    {
      id: text('Id do estudo, mostrado por ver_cronograma'), acao: text('O que fazer', ...MOVES), minutos: number('Quanto atrasar, ou quanto foi estudado de verdade'),
      dia: text('Novo dia, AAAA-MM-DD, para passar'), comeca: text(`${HOUR}, para passar. Vazio acha um lugar livre`),
    }, ['id', 'acao'],
    async ({ id, acao, minutos = null, dia, comeca }) => {
      const name = cronograma.titleOf(cronograma.find(id))
      if (acao === 'feito') {
        await cronograma.finish(id, minutos)
        return `${name}: feito.`
      }
      if (acao === 'atrasar') {
        const changes = await cronograma.delay(id, minutos ?? 30)
        return told(changes, `${name} agora é às ${clock(cronograma.find(id).start)}.`)
      }
      if (acao === 'passar') {
        const changes = await cronograma.move(id, dayOf(dia, cronograma.today()), comeca || null, minutos)
        const now = cronograma.find(id)
        return told(changes, `${name} agora é ${cronograma.dayText(now.day)}, às ${clock(now.start)}.`)
      }
      await (acao === 'pular' ? cronograma.skip : cronograma.reopen)(id)
      return `${name}: ${acao === 'pular' ? 'pulado' : 'de volta ao cronograma'}.`
    }, ({ id }) => cronograma.titleOf(cronograma.find(id)))

  tool('mudar_dia', 'change', 'Muda a rotina em uma data só, como o almoço mais tarde, um dia sem trabalho ou um dentista. Os estudos que ficarem no caminho acham outro lugar. Se a pessoa saiu mais tarde hoje, mande só termina.',
    {
      dia: text('Dia, AAAA-MM-DD'), compromisso: text('Nome do que muda, como em ver_cronograma, ou o nome de algo que só acontece nesse dia'), comeca: text(HOUR), termina: text(HOUR),
      nao_tem: flag('Nesse dia não acontece'), e_neste_dia: flag('Para o que cai em um dia ou outro: nesta semana é, ou foi, neste dia'), voltar: flag('Volta ao horário de sempre'),
    }, ['dia', 'compromisso'],
    async ({ dia, compromisso, comeca, termina, nao_tem: none, voltar, e_neste_dia: chosen = false }) => {
      const day = dayOf(dia)
      const named = (item) => fold(item.title) === fold(compromisso.trim())
      const here = [...cronograma.dayItems(day).map((part) => part.item), ...cronograma.calledOff(day), ...cronograma.items()].filter(named)
      const [item] = here
      if (voltar) {
        const changed = here.find((one) => one.day)
        if (!changed) throw new Error(`Nada mudou em “${compromisso}” nesse dia.`)
        return told(await cronograma.undoDate(changed.uid), `${changed.title}: como sempre.`)
      }
      const either = cronograma.either(day).find((part) => item && [item.mark, item.replaces].includes(part.item.mark) && part.days.includes(day))
      if (chosen && !either) throw new Error(`“${compromisso}” não cai em um dia ou outro, ou não nesse dia.`)
      if (either && (chosen || none)) return told(await cronograma.choose(either.item.uid, day, chosen), `${either.item.title}: nesta semana ${chosen ? `é ${cronograma.dayText(day)}` : 'não tem'}.`)
      if (none) {
        if (!item) throw new Error(`“${compromisso}” não está na rotina. Confira com ver_cronograma.`)
        if (item.day && !item.replaces) return told(await cronograma.undoDate(item.uid), `${item.title}: não está mais nesse dia.`)
        return told(await cronograma.changeDate(item.uid, day), `${item.title}: nesse dia não tem.`)
      }
      if (item && termina && !comeca) {
        if (day === cronograma.today() && cronograma.beganToday().some((one) => one.item.uid === item.uid)) return told(await cronograma.leaveLate(item.uid, termina), `${item.title}: até ${termina} hoje.`)
        comeca = clock(item.starts)
      }
      if (!comeca) throw new Error('Diga a que horas começa.')
      if (item && (!item.day || item.replaces)) return told(await cronograma.changeDate(item.uid, day, comeca, termina || null), `${item.title}: às ${comeca} nesse dia.`)
      if (!termina) throw new Error('Diga a que horas termina.')
      return told(await cronograma.addDate(compromisso, day, comeca, termina), `${compromisso}: das ${comeca} às ${termina}.`)
    })

  tool('registrar_estudo', 'add', 'Anota algo que a pessoa estudou fora do plano, ou que ela treinou. Conta para as sequências.',
    { materia: text('Nome da matéria. Vazio para o treino'), minutos: number('Quanto tempo estudou'), dia: text(DAY), treino: flag('Foi um treino na academia') }, [],
    async ({ materia, minutos = 30, dia, treino = false }) => {
      const day = dayOf(dia, cronograma.today())
      if (treino) await cronograma.recordGym(day)
      else await cronograma.record(one(cronograma.subjects(), materia, 'A matéria').uid, minutos, day)
      return `Anotado. ${cronograma.streaks().map((item) => `${item.title}: ${item.count} dias`).join('; ')}`
    })

  tool('horarios_livres', 'read', 'Mostra os horários livres de um dia, já sem a rotina, os estudos e as tarefas com hora.', { dia: text(DAY) }, [],
    ({ dia }) => {
      const day = dayOf(dia, cronograma.today())
      if (!cronograma.items().length) return 'A pessoa ainda não contou a rotina dela. Veja ver_cronograma.'
      const hour = (moment) => localIso(moment).slice(11, 16)
      return cronograma.freeSlots(day).map((slot) => `- ${hour(slot.start)} a ${hour(slot.end)}${slot.light ? `, só algo leve (${slot.label})` : ''}`).join('\n') || 'Nenhum horário livre nesse dia.'
    })

  tool('configurar_sequencia', 'change', 'Ajusta uma sequência de dias seguidos, o foguinho. Dia que ela não pede nunca a quebra.',
    {
      sequencia: text('Estudo, Academia ou o nome da matéria'), dias: days('Dias que ela pede'), seguir_cronograma: flag('Volta a pedir os dias do cronograma'), perdoa: number('Faltas perdoadas por semana, de 0 a 6'),
      minimo: number('Minutos para o dia contar. 0 aceita qualquer tempo'), mostrar: flag('Se ela aparece'),
      compensa: flag('Só na academia: treinar em outro dia da mesma semana cobre uma falta'),
    }, ['sequencia'],
    async ({ sequencia, dias, seguir_cronograma: follows, perdoa: grace, minimo: minutes, mostrar: active, compensa: makeup }) => {
      const { key } = one(cronograma.streaks({ hidden: true }), sequencia, 'A sequência', (item) => item.title)
      await cronograma.setStreak(key, { follows, grace, minutes, active, makeup, ...(dias?.length && { weekdays: weekdays(dias) }) })
      const now = cronograma.streaks({ hidden: true }).find((item) => item.key === key)
      return `${now.title}: ${now.count} dias, pede ${names(now.rule.weekdays)}, perdoa ${now.rule.grace} por semana${covers(now)}.`
    })

  tool('pausar_cronograma', 'change', 'Pausa os estudos em férias, doença ou feriado, sem perder nenhuma sequência.',
    { de: text('Primeiro dia, AAAA-MM-DD'), ate: text('Último dia, AAAA-MM-DD'), motivo: text('Motivo'), cancelar: flag('Verdadeiro desfaz as pausas desses dias') }, ['de', 'ate'],
    async ({ de, ate, motivo = '', cancelar }) => {
      if (cancelar) {
        const found = cronograma.pauses().filter((item) => item.first_day <= dayOf(ate) && item.last_day >= dayOf(de))
        for (const item of found) await cronograma.removePause(item.uid)
        return found.length ? `Pausas desfeitas: ${found.length}.` : 'Não há pausa nesses dias.'
      }
      await cronograma.addPause(dayOf(de), dayOf(ate), motivo)
      return 'Cronograma em pausa nesses dias. As sequências ficam guardadas.'
    })
}
