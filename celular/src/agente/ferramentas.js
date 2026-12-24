// O que o agente deste celular pode fazer no Taskfy. O Spotify fica de fora: as regras dele não aceitam controle por IA.
import * as academia from '../academia.js'
import { fold, parseTask } from '../adicionar.js'
import * as cadernos from '../cadernos.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as foco from '../foco.js'
import * as regras from '../regras.js'
import * as resumo from '../resumo.js'
import { endOfDay, formatDuration, formatMoment, localIso } from '../tempo.js'

const PART = 20_000
const SCREENS = ['hoje', 'tarefas', 'estudar', 'cadernos', 'arquivos', 'mundo', 'ler', 'musica', 'anime', 'camera', 'academia', 'foco', 'calendario', 'relatorio', 'categorias', 'lixeira', 'ferramentas', 'seguranca', 'aparelhos']

const text = (description, ...choices) => ({ type: 'string', description, ...(choices.length && { enum: choices }) })
const number = (description) => ({ type: 'integer', description })
const id = (of) => text(`Id mostrado por ${of}`)

// Níveis: 'read' só lê, 'add' cria algo novo, 'change' muda o que existe e 'delete' apaga. Os dois últimos podem pedir confirmação.
const TOOLS = {}
function tool(name, level, description, fields, required, run, about) {
  TOOLS[name] = { level, run, about, schema: { name, description, eager_input_streaming: true, input_schema: { type: 'object', properties: fields, required, additionalProperties: false } } }
}

const short = (uid) => uid.slice(0, 8)

function pick(kind, given, name) {
  const found = String(given).length >= 6 ? dados.list(kind).filter((item) => item.uid.startsWith(given) && !item.deleted_at) : []
  if (found.length !== 1) throw new Error(`Não existe ${name} com o id ${given}.`)
  return found[0]
}
const byName = (kind, name) => dados.list(kind).find((item) => fold(item.name) === fold(name))

function part(all, start = 0) {
  const piece = all.slice(start, start + PART)
  return start + PART < all.length ? `${piece}\n\n(Continua. Leia de novo com inicio=${start + PART}, de um total de ${all.length}.)` : piece
}
const lines = (list, none) => list.join('\n') || none
const words = (search = '') => fold(search).split(/\s+/).filter(Boolean)
const matches = (title, search) => words(search).every((word) => fold(title).includes(word))

function describe(task) {
  const due = regras.dueOf(task)
  return `${short(task.uid)}. ${task.title}${task.status === 'done' ? ' [concluída]' : ''}${due ? `, prazo ${formatMoment(due)}` : ''}`
}

tool('resumo_do_dia', 'read', 'Conta o dia da pessoa: tarefas, treino, tempo na cidade dela e o que estudar.', {}, [], async () => {
  const problem = await resumo.lookWeather().then(() => '', (error) => error.message)
  return (await resumo.lines({ problem })).map((line) => line.text).join('\n')
})

// Tarefas

tool('listar_tarefas', 'read', 'Lista as tarefas, com id, título e prazo.',
  { busca: text('Texto para filtrar'), situacao: text('Situação', 'abertas', 'concluidas') }, [],
  ({ busca, situacao }) => lines(regras.tasks({ search: busca, done: situacao === 'concluidas' }).slice(0, 100).map(describe), 'Nenhuma tarefa encontrada.'))

tool('criar_tarefa', 'add', "Cria uma tarefa a partir de uma linha, como 'Pagar luz amanhã 18h #casa !alta todo mês'. Prazo, categoria (#), prioridade (!) e repetição são reconhecidos no texto.",
  { texto: text('A tarefa em uma linha'), descricao: text('Detalhes') }, ['texto'],
  async ({ texto, descricao = '' }) => {
    const task = parseTask(texto, { categories: dados.list('category'), priorities: dados.list('priority') })
    if (!task.title) throw new Error('A tarefa precisa de um título.')
    const uid = await regras.newTask({
      title: task.title.slice(0, 120), description: descricao, due_type: task.due ? 'datetime' : 'none', due_datetime: task.due && localIso(task.due),
      recurrence_rule: task.rule, estimated_minutes: task.minutes, category_id: task.category?.uid ?? null, priority_id: task.priority?.uid ?? null,
    })
    return `Tarefa criada: ${describe(dados.find(uid))}`
  })

tool('mudar_tarefa', 'change', 'Muda o título, a descrição ou o prazo de uma tarefa. Só o que for informado muda.',
  { id: id('listar_tarefas'), titulo: text('Novo título'), descricao: text('Nova descrição'), prazo: text('AAAA-MM-DD ou AAAA-MM-DDTHH:MM, no horário da pessoa. Vazio tira o prazo.') }, ['id'],
  async ({ id: given, titulo, descricao, prazo }) => {
    const task = pick('task', given, 'tarefa')
    const changes = {}
    if (titulo?.trim()) changes.title = titulo.trim().slice(0, 120)
    if (descricao !== undefined) changes.description = descricao
    if (prazo !== undefined) {
      if (prazo && !/^\d{4}-\d\d-\d\d(T\d\d:\d\d)?$/.test(prazo)) throw new Error('O prazo precisa ser AAAA-MM-DD ou AAAA-MM-DDTHH:MM.')
      const moment = prazo ? (prazo.length > 10 ? new Date(prazo) : endOfDay(new Date(`${prazo}T12:00`))) : null
      if (moment && Number.isNaN(moment.getTime())) throw new Error('Esta data não existe.')
      Object.assign(changes, { due_type: moment ? 'datetime' : 'none', due_datetime: moment && localIso(moment), end_datetime: null })
    }
    await dados.save(task.uid, 'task', changes)
    return `Tarefa mudada: ${describe(dados.find(task.uid))}`
  }, ({ id: given }) => pick('task', given, 'tarefa').title)

tool('concluir_tarefa', 'change', 'Marca uma tarefa como concluída.', { id: id('listar_tarefas') }, ['id'],
  async ({ id: given }) => {
    const task = pick('task', given, 'tarefa')
    if (task.status === 'done') return 'Esta tarefa já estava concluída.'
    await regras.complete(task.uid)
    return `Tarefa concluída: ${task.title}`
  }, ({ id: given }) => pick('task', given, 'tarefa').title)

tool('apagar_tarefa', 'delete', 'Manda uma tarefa para a lixeira, de onde a pessoa pode restaurar.', { id: id('listar_tarefas') }, ['id'],
  async ({ id: given }) => {
    const task = pick('task', given, 'tarefa')
    await dados.save(task.uid, 'task', { deleted_at: dados.utcNow() })
    return `Tarefa na lixeira: ${task.title}`
  }, ({ id: given }) => pick('task', given, 'tarefa').title)

// Estudo

tool('listar_cadernos', 'read', 'Lista os cadernos de estudo, com as fontes de cada um.', {}, [],
  () => lines(dados.list('notebook').map((item) => `${short(item.uid)}. ${item.name}: ${cadernos.sources(item.uid).map((source) => source.title).join(', ') || 'sem fontes'}`), 'Nenhum caderno ainda.'))

tool('ler_caderno', 'read', 'Lê o texto das fontes e as notas de um caderno, em partes.',
  { id: id('listar_cadernos'), inicio: number('Posição em que a leitura começa, dita no fim da parte anterior') }, ['id'],
  async ({ id: given, inicio }) => {
    const notebook = pick('notebook', given, 'caderno')
    const found = (await cadernos.passagesOf(notebook.uid)).map((item) => `[${[item.title, item.place].filter(Boolean).join(', ')}] ${item.text}`)
    found.push(...cadernos.entries(notebook.uid).map((entry) => `[Nota: ${entry.title}] ${entry.body}`))
    return part(found.join('\n\n') || 'Este caderno está vazio.', inicio)
  })

tool('buscar_no_caderno', 'read', 'Acha nas fontes de um caderno os trechos que mais combinam com uma pergunta.',
  { id: id('listar_cadernos'), pergunta: text('Pergunta ou palavras') }, ['id', 'pergunta'],
  async ({ id: given, pergunta }) => {
    const found = cadernos.search(await cadernos.passagesOf(pick('notebook', given, 'caderno').uid), pergunta, 12)
    return lines(found.map((item) => `[${[item.title, item.place].filter(Boolean).join(', ')}] ${item.text}\n`), 'Nenhum trecho encontrado.')
  })

tool('anotar_no_caderno', 'add', 'Salva uma nota em um caderno, que é criado se não existir.',
  { caderno: text('Nome do caderno'), titulo: text('Título da nota'), texto: text('Conteúdo') }, ['caderno', 'titulo', 'texto'],
  async ({ caderno, titulo, texto }) => {
    const name = caderno.trim().split(/\s+/).join(' ').slice(0, 80)
    if (!name || !texto.trim()) throw new Error('A nota precisa do nome do caderno e de um texto.')
    const uid = byName('notebook', name)?.uid ?? await dados.save(await dados.uidOf('notebook', '', fold(name)), 'notebook', { name })
    await cadernos.saveNote(uid, null, titulo.slice(0, 120), texto)
    return `Nota salva no caderno ${name}.`
  })

tool('listar_baralhos', 'read', 'Lista os baralhos de cartões e quantos cartões há para revisar hoje.', {}, [],
  () => lines(dados.list('deck').map((deck) => `${deck.name}: ${regras.cards(deck.uid).length} cartões, ${regras.dueCards(deck.uid).length} para revisar`), 'Nenhum baralho ainda.'))

tool('criar_cartoes', 'add', 'Adiciona cartões de estudo a um baralho, criado se não existir. Cartões repetidos são ignorados.',
  { baralho: text('Nome do baralho'), cartoes: { type: 'array', items: { type: 'object', properties: { frente: text('Pergunta'), verso: text('Resposta') }, required: ['frente', 'verso'], additionalProperties: false } } }, ['baralho', 'cartoes'],
  async ({ baralho, cartoes }) => {
    const name = baralho.trim().slice(0, 80)
    if (!name) throw new Error('Diga o nome do baralho.')
    const deck = byName('deck', name)?.uid ?? await dados.save(await dados.uidOf('deck', '', fold(name)), 'deck', { name, description: '' })
    const known = new Set(regras.cards(deck).map((card) => fold(card.front)))
    const fresh = cartoes.slice(0, 200).map(({ frente, verso }) => [String(frente ?? '').trim().slice(0, 2000), String(verso ?? '').trim().slice(0, 4000)])
      .filter(([front, back]) => front && back && !known.has(fold(front)) && known.add(fold(front)))
    await dados.saveAll(fresh.map(([front, back]) => [null, 'card', { deck_id: deck, front, back, interval_days: 0, due_at: null, archived_at: null }]))
    return `${fresh.length} cartões adicionados ao baralho ${name}.`
  })

// Academia

const done = (kind, set) => academia.setText(kind, set)

tool('ver_academia', 'read', 'Mostra os treinos, os exercícios e as séries mais recentes da academia.', {}, [],
  () => {
    const plans = academia.workouts().map((workout) => `Treino ${workout.name} (${academia.daysOf(workout).map((day) => academia.WEEKDAYS[day]).join(', ') || 'sem dia'}): `
      + academia.items(workout.uid).map((item) => `${item.exercise.name} ${item.sets}x${item.reps}`).join('; '))
    const last = academia.sets().slice(-60).map((set) => [set, dados.find(set.exercise_id)]).filter(([, exercise]) => exercise)
      .map(([set, exercise]) => `${formatMoment(set.done_at)}: ${exercise.name}, ${done(exercise.kind, set)}`)
    return `${lines(plans, 'Nenhum treino montado.')}\n\nExercícios: ${academia.exercises().map((item) => item.name).join(', ') || 'nenhum'}\n\nÚltimas séries:\n${lines(last, 'nenhuma')}`
  })

tool('registrar_serie', 'add', 'Registra uma série feita agora na academia. O exercício precisa existir.',
  { exercicio: text('Nome do exercício, como em ver_academia'), repeticoes: number('Repetições, ou segundos em exercícios de tempo'), carga: { type: 'number', description: 'Quilos' } }, ['exercicio', 'repeticoes'],
  async ({ exercicio, repeticoes, carga = 0 }) => {
    const found = academia.exercises().find((item) => fold(item.name) === fold(exercicio))
    if (!found) throw new Error(`Não existe o exercício ${exercicio}.`)
    const uid = await academia.log(found.uid, repeticoes, carga)
    return `Série registrada: ${found.name}, ${done(found.kind, dados.find(uid))}`
  })

tool('montar_treino', 'add', 'Cria um treino da academia com seus exercícios. Exercícios que não existem são criados.',
  {
    nome: text('Nome do treino'), dias: { type: 'array', items: text('Dia', ...academia.WEEKDAYS) },
    exercicios: { type: 'array', items: { type: 'object', properties: { nome: text('Nome'), musculo: text('Músculo', ...academia.MUSCLES), tipo: text('Carga, só repetições ou tempo', 'weight', 'reps', 'time'), series: number('Séries'), repeticoes: number('Repetições ou segundos') }, required: ['nome', 'musculo', 'tipo', 'series', 'repeticoes'], additionalProperties: false } },
  }, ['nome', 'dias', 'exercicios'],
  async ({ nome, dias, exercicios }) => {
    const workout = await academia.saveWorkout(nome, dias.map((day) => academia.WEEKDAYS.indexOf(day)))
    for (const item of exercicios.slice(0, 20)) {
      const exercise = academia.exercises().find((mine) => fold(mine.name) === fold(item.nome))?.uid ?? await academia.saveExercise({ name: item.nome, muscle: item.musculo, kind: item.tipo })
      await academia.addItem(workout, exercise, item.series, item.repeticoes)
    }
    return `Treino ${nome} montado com ${Math.min(20, exercicios.length)} exercícios.`
  })

// O resto do Taskfy

tool('foco', 'add', 'Começa ou encerra a sessão de foco, ou diz como ela está.',
  { acao: text('O que fazer', 'ver', 'iniciar', 'encerrar'), minutos: number('Duração, ao iniciar'), tarefa: id('listar_tarefas') }, ['acao'],
  async ({ acao, minutos = 25, tarefa }) => {
    const now = foco.session()
    if (acao === 'iniciar') {
      if (now) throw new Error('Já existe uma sessão aberta.')
      await foco.start(tarefa && pick('task', tarefa, 'tarefa').uid, Math.min(600, Math.max(1, minutos)))
      return 'Foco iniciado.'
    }
    if (!now) return 'Nenhuma sessão de foco aberta.'
    if (acao === 'encerrar') return `Foco de ${formatDuration(await foco.stop())} guardado.`
    return `${now.paused_at ? 'Pausado' : 'Focando'} há ${formatDuration(foco.elapsed(now))}, com ${now.estimated_minutes ?? 'nenhum'} minuto planejado.`
  })

tool('buscar_arquivos', 'read', 'Procura arquivos em todos os aparelhos da pessoa e diz onde cada um está.', { busca: text('Palavras do nome') }, [],
  async ({ busca }) => lines((await conexao.library()).filter((item) => matches(item.title, busca)).slice(0, 80)
    .map((item) => `${item.sha256.slice(0, 8)}. ${item.name}: ${conexao.places(item).join(' e ')}`), 'Nenhum arquivo encontrado.'))

tool('ler_arquivo', 'read', 'Lê o texto de um PDF, EPUB, Word ou texto da pessoa, em partes. Um arquivo de um aparelho desligado não abre.',
  { id: id('buscar_arquivos'), inicio: number('Posição em que a leitura começa, dita no fim da parte anterior') }, ['id'],
  async ({ id: given, inicio }) => {
    const item = String(given).length >= 6 && (await conexao.library()).find((file) => file.sha256.startsWith(given))
    if (!item) throw new Error(`Não existe arquivo com o id ${given}.`)
    const reply = await fetch(await conexao.urlOf(item))
    if (!reply.ok) throw new Error('Não consegui ler o arquivo.')
    const { readTexts } = await import('../livro.js')
    return part((await readTexts(item.name, await reply.arrayBuffer())).map(([content, place]) => (place ? `[${place}] ${content}` : content)).join('\n\n'), inicio)
  })

tool('tocar_musica', 'add', 'Toca uma música dos arquivos da pessoa neste celular, ou pausa. Não controla o Spotify.',
  { acao: text('O que fazer', 'tocar', 'pausar'), busca: text('Palavras do nome da música') }, ['acao'],
  async ({ acao, busca }) => {
    const musica = await import('../telas/musica.js')
    if (acao === 'pausar') {
      musica.pause()
      return 'Música pausada.'
    }
    const songs = (await conexao.library()).filter((item) => item.kind === 'music' && conexao.reachable(item))
    const song = songs.find((item) => matches(item.title, busca))
    if (!song) throw new Error('Nenhuma música com esse nome está ao alcance.')
    await musica.play(songs, song)
    return `Tocando ${song.title}.`
  })

tool('tempo_agora', 'read', 'Diz o tempo agora em uma cidade.', { cidade: text('Nome da cidade') }, ['cidade'],
  async ({ cidade }) => {
    const fontes = await import('../mundo/fontes.js')
    const [place] = await fontes.places(cidade)
    if (!place) throw new Error('Nenhuma cidade com esse nome.')
    const air = await fontes.weatherAt(place.lon, place.lat)
    return `${place.name}, ${place.area}: ${air.temperature} °C, chuva ${air.rain} mm/h, nuvens ${air.clouds}%, vento ${air.wind} km/h.`
  })

tool('abrir_tela', 'add', 'Mostra uma tela do Taskfy neste celular.', { tela: text('Tela', ...SCREENS) }, ['tela'],
  ({ tela }) => {
    location.hash = `#/${tela}`
    return `Tela ${tela} aberta.`
  })

export const schemas = Object.values(TOOLS).map((item) => item.schema)
export const levelOf = (name) => TOOLS[name]?.level ?? 'read'

/** O que a pessoa lê sobre um pedido do agente. */
export function explain(name, input) {
  let about = ''
  try { about = TOOLS[name]?.about?.(input) ?? '' } catch { /* O id não existe: a própria ferramenta vai dizer. */ }
  const rest = Object.entries(input ?? {}).filter(([key]) => !(about && key === 'id')).map(([key, value]) => `${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`)
  return [about, ...rest].filter(Boolean).join('\n').slice(0, 3000)
}

function check(value, schema, name) {
  const kind = schema.type
  const right = kind === 'array' ? Array.isArray(value) : kind === 'object' ? value && typeof value === 'object' && !Array.isArray(value)
    : kind === 'integer' ? Number.isInteger(value) : typeof value === kind
  if (!right || (schema.enum && !schema.enum.includes(value))) throw new Error(`Valor inválido em ${name}.`)
  if (kind === 'array') value.forEach((item) => check(item, schema.items, name))
  if (kind !== 'object') return
  for (const key of schema.required) if (value[key] === undefined) throw new Error(`Falta ${key}.`)
  for (const [key, item] of Object.entries(value)) {
    if (!Object.hasOwn(schema.properties, key)) throw new Error(`Campo desconhecido: ${key}.`)
    check(item, schema.properties[key], key)
  }
}

export async function run(name, input) {
  if (!Object.hasOwn(TOOLS, name)) throw new Error(`Ferramenta desconhecida: ${name}.`)
  check(input, TOOLS[name].schema.input_schema, name)
  return TOOLS[name].run(input)
}
