// O que muda, apaga e organiza o que já existe, e o que as outras ferramentas não alcançam.
// testes/alcance.test.js compara as telas com as ferramentas, e guarda a lista do que fica com a pessoa.
import * as academia from '../academia.js'
import { fold } from '../adicionar.js'
import * as anime from '../anime.js'
import * as cadernos from '../cadernos.js'
import * as conexao from '../conexao.js'
import * as conquistas from '../conquistas.js'
import * as dados from '../dados.js'
import * as estante from '../estante.js'
import * as estudos from '../estudos.js'
import { parseCents, readStatement } from '../extrato.js'
import * as financas from '../financas.js'
import * as notas from '../notas.js'
import * as patrimonio from '../patrimonio.js'
import * as persona from '../persona.js'
import * as regras from '../regras.js'
import * as resumo from '../resumo.js'
import ready from '../sugestoes.json' with { type: 'json' }
import temas from '../temas.json' with { type: 'json' }

const EVERY = { nunca: '', semana: 'week', mes: 'month', ano: 'year' }
// Os mesmos de PACES e GAMES em ameaca/modo.js, que só abre com a tela.
const PACES = { raramente: 'rare', 'as vezes': 'normal', 'toda hora': 'often' }
const GAMES = { sortear: '', nave: 'ship', musica: 'music' }
const reais = (value) => Math.abs(parseCents(value))
const title = (item) => item.title
const only = (fields, allowed, kind) => {
  const wrong = Object.keys(fields).filter((key) => !allowed.includes(key))
  if (wrong.length) throw new Error(`${kind} não tem ${wrong.join(', ')}.`)
  if (!Object.keys(fields).length) throw new Error('Diga o que mudar.')
}

export function addTools(tool, text, number, { named, short }) {
  const flag = (description) => ({ type: 'boolean', description })
  const labels = { categoria: 'category', prioridade: 'priority' }
  const nameOf = (item) => item.name
  const inside = (kind, name) => named(dados.list(kind), name ?? '', kind === 'deck' ? 'Baralho' : 'Caderno', nameOf)
  const goalNamed = (name) => named(financas.goals(), name, 'Meta', nameOf)
  const placeNamed = (name) => named(patrimonio.held(), name, 'Lugar ou bem', nameOf)
  const cardsOf = (deck) => dados.list('card').filter((item) => item.deck_id === deck.uid)

  // O nome inteiro, para quem aprova ler o que some. dentro_de é o caderno, o baralho, a meta ou o lugar.
  const REMOVE = {
    categoria: [() => dados.list('category'), nameOf, (item) => regras.removeLabel('category', item.uid)],
    prioridade: [() => dados.list('priority'), nameOf, (item) => regras.removeLabel('priority', item.uid)],
    caderno: [() => dados.list('notebook'), nameOf, (item) => cadernos.remove(item.uid)],
    fonte: [(from) => cadernos.sources(inside('notebook', from).uid).filter(cadernos.forAi), title, (item) => dados.erase(item.uid)],
    nota_do_caderno: [(from) => cadernos.entriesForAi(inside('notebook', from).uid), title, (item) => dados.erase(item.uid)],
    baralho: [() => dados.list('deck'), nameOf, (item) => regras.removeDeck(item.uid)],
    cartao: [(from) => cardsOf(inside('deck', from)), (item) => item.front, (item) => dados.erase(item.uid)],
    dever: [() => estudos.homework(), (item) => item.task.title, (item) => estudos.removeHomework(item)],
    treino: [() => academia.workouts(), nameOf, (item) => academia.removeWorkout(item.uid)],
    exercicio: [() => academia.exercises(), nameOf, (item) => academia.removeExercise(item.uid)],
    conquista: [() => conquistas.waiting(), title, (item) => conquistas.remove(item.uid)],
    anime: [() => dados.list('anime'), title, (item) => anime.remove(item)],
    lancamento: [() => dados.list('money_entry').filter((item) => !item.hidden_at), title, (item) => financas.removeEntry(item.uid)],
    conta_a_pagar: [() => financas.bills(), title, (item) => financas.removeBill(item.uid)],
    meta: [() => financas.goals(), nameOf, (item) => financas.removeGoal(item.uid)],
    guardado: [(from) => financas.savings(goalNamed(from ?? '').uid), (item) => item.day, (item) => financas.removeSaving(item.uid)],
    patrimonio: [() => patrimonio.held(), nameOf, (item) => patrimonio.removePlace(item.uid)],
    movimento: [(from) => placeNamed(from ?? '').steps.filter((step) => step.move).map((step) => ({ ...step, uid: step.move })), (item) => item.day, (item) => patrimonio.removeMove(item.uid)],
  }

  tool('apagar', 'delete', 'Apaga um item em todos os aparelhos. Não dá para desfazer. Para uma tarefa, use apagar_tarefa.',
    { tipo: text('O que é', ...Object.keys(REMOVE)), nome: text('Nome completo. De um guardado ou movimento, o dia dele, como 2026-12-24'), dentro_de: text('De uma fonte ou nota_do_caderno, o caderno. De um cartao, o baralho. De um guardado, a meta. De um movimento, o lugar'), id: text('Id, quando houver mais de um com o mesmo nome') }, ['tipo', 'nome'],
    async ({ tipo, nome, dentro_de: from, id = '' }) => {
      const [list, of, remove] = REMOVE[tipo]
      const found = list(from).filter((item) => fold(of(item)) === fold(nome.trim()) && item.uid.startsWith(id))
      if (!found.length) throw new Error(`Não encontrei ${tipo} com o nome completo “${nome}”.`)
      if (found.length > 1) throw new Error(`Há mais de um. Informe também o id: ${found.map((item) => `${short(item.uid)}${item.cents ? ` (${financas.moneyText(item.cents)})` : ''}`).join(', ')}.`)
      await remove(found[0])
      return `Apagado: ${of(found[0])}`
    })

  tool('criar_categoria', 'add', 'Cria uma categoria ou uma prioridade de tarefas.',
    { tipo: text('O que é', ...Object.keys(labels)), nome: text('Nome'), cor: text('Em hexadecimal, como #FF79A8'), importancia: number('De uma prioridade, de 0 a 100. A maior vem primeiro') }, ['tipo', 'nome'],
    async ({ tipo, nome, cor, importancia }) => {
      await regras.saveLabel(labels[tipo], { name: nome, color: cor, weight: importancia })
      return `Criada: ${nome.trim()}`
    })

  const EDIT = {
    async categoria(name, { novo_nome, cor }) {
      const item = named(dados.list('category'), name, 'Categoria', nameOf)
      return regras.saveLabel('category', { name: novo_nome ?? item.name, color: cor }, item.uid)
    },
    async prioridade(name, { novo_nome, cor, importancia }) {
      const item = named(dados.list('priority'), name, 'Prioridade', nameOf)
      return regras.saveLabel('priority', { name: novo_nome ?? item.name, color: cor, weight: importancia }, item.uid)
    },
    caderno: async (name, { novo_nome }) => regras.rename('notebook', inside('notebook', name).uid, novo_nome),
    async baralho(name, { novo_nome, descricao }) {
      const item = inside('deck', name)
      if (novo_nome) await regras.rename('deck', item.uid, novo_nome)
      if (descricao !== undefined) await dados.save(item.uid, 'deck', { description: descricao.trim().slice(0, 500) })
    },
    async cartao(name, { novo_nome, resposta, dentro_de: from }) {
      const item = named(cardsOf(inside('deck', from)), name, 'Cartão', (card) => card.front)
      await dados.save(item.uid, 'card', { ...(novo_nome?.trim() && { front: novo_nome.trim().slice(0, 2000) }), ...(resposta?.trim() && { back: resposta.trim().slice(0, 4000) }) })
    },
    async nota_do_caderno(name, { novo_nome, texto, dentro_de: from }) {
      const notebook = inside('notebook', from)
      const item = named(cadernos.entriesForAi(notebook.uid).filter((entry) => entry.kind === 'note'), name, 'Nota', title)
      await cadernos.saveNote(notebook.uid, item.uid, novo_nome ?? item.title, texto ?? item.body)
    },
    async nota(name, { novo_nome }) {
      await notas.rename(notas.find(name), notas.pathFrom(novo_nome))
    },
    async conquista(name, { conquistada }) {
      if (!conquistada) throw new Error('Para desfazer, use desfazer_conquista.')
      await conquistas.give(named(conquistas.waiting(), name, 'Conquista', title).uid)
    },
    async anime(name, { novo_nome, episodios }) {
      const item = named(dados.list('anime'), name, 'Anime', title)
      if (episodios !== undefined) {
        if (item.kind !== 'service') throw new Error('Só uma série de serviço oficial precisa desse número.')
        await anime.setEpisodeCount(item, episodios)
      }
      if (novo_nome?.trim()) await dados.save(item.uid, 'anime', { title: novo_nome.trim().slice(0, 200) })
    },
  }
  const PARTS = {
    categoria: ['novo_nome', 'cor'], prioridade: ['novo_nome', 'cor', 'importancia'], caderno: ['novo_nome'], baralho: ['novo_nome', 'descricao'],
    cartao: ['novo_nome', 'resposta', 'dentro_de'], nota_do_caderno: ['novo_nome', 'texto', 'dentro_de'], nota: ['novo_nome'], conquista: ['conquistada'], anime: ['novo_nome', 'episodios'],
  }

  tool('editar_item', 'change', 'Muda o nome e outros dados de um item que já existe. Só o que vier muda.',
    {
      tipo: text('O que é. nota é a do Markdown, e os links para ela são corrigidos', ...Object.keys(EDIT)), nome: text('Nome de agora. De um cartao, a pergunta. De uma nota, o caminho'), novo_nome: text('Novo nome, título, pergunta ou caminho'),
      dentro_de: text('O baralho do cartao, ou o caderno da nota_do_caderno'), cor: text('De categoria ou prioridade, como #FF79A8'), importancia: number('De uma prioridade, de 0 a 100'),
      descricao: text('De um baralho'), resposta: text('De um cartao'), texto: text('De uma nota_do_caderno'), episodios: number('De um anime de serviço oficial'),
      conquistada: flag('De uma conquista marcada à mão: a pessoa conseguiu'),
    }, ['tipo', 'nome'],
    async ({ tipo, nome, ...fields }) => {
      only(fields, PARTS[tipo], tipo)
      await EDIT[tipo](nome, fields)
      return `Mudado: ${fields.novo_nome ?? nome}`
    })

  const MONEY = {
    async lancamento(name, id, { novo_nome, valor, dia, categoria }) {
      const found = dados.list('money_entry').filter((item) => !item.hidden_at && fold(item.title) === fold(name.trim()) && item.uid.startsWith(id))
      if (found.length !== 1) throw new Error('Informe o nome completo e o id do lançamento, como em ver_financas.')
      const [item] = found
      await financas.saveEntry({ title: novo_nome ?? item.title, cents: valor ? parseCents(valor) : item.cents, day: dia ?? item.day, category: categoria ?? item.category }, item.uid)
    },
    async conta(name, id, { novo_nome, valor, dia, categoria, repete, vezes }) {
      const item = named(financas.bills(), name, 'Conta')
      await financas.saveBill({ title: novo_nome ?? item.title, cents: valor ? reais(valor) : item.cents, due: dia ?? item.due, repeats: repete ? EVERY[repete] : item.repeats, times: vezes ?? item.times, category: categoria ?? item.category }, item.uid)
    },
    async meta(name, id, { novo_nome, valor, categoria, onde, prazo }) {
      const item = goalNamed(name)
      const due = (prazo ?? item.due ?? '').trim()
      if (item.kind === 'limit' && due) throw new Error('Só uma meta de juntar tem prazo.')
      if (novo_nome ?? valor ?? categoria ?? prazo) await financas.saveGoal({ kind: item.kind, cents: valor ? reais(valor) : item.cents, name: novo_nome ?? item.name, category: categoria ?? item.category, due: fold(due) === 'nenhum' ? '' : due }, item.uid)
      if (onde) await financas.placeGoal(item.uid, placeNamed(onde).uid)
    },
    async guardado(name, id, { valor, dia, descricao, onde }) {
      const goal = goalNamed(name)
      const item = financas.savings(goal.uid).find((saving) => id && saving.uid.startsWith(id))
      if (!item) throw new Error('Informe o id do valor guardado, como em ver_financas.')
      const place = onde ? placeNamed(onde).uid : item.place_id
      await financas.putInGoal(goal.uid, valor ? parseCents(valor) : item.cents, { note: descricao ?? item.note, day: dia ?? item.day, place, counted: Boolean(item.counted) }, item.uid)
    },
    async lugar(name, id, { novo_nome, tipo_de_lugar, banco, detalhe }) {
      const item = placeNamed(name)
      const kind = tipo_de_lugar ? patrimonio.KINDS.find((known) => known.name === tipo_de_lugar).key : item.kind.key
      await patrimonio.savePlace({ name: novo_nome ?? item.name, kind, bank: banco ?? item.bank, detail: detalhe ?? item.detail }, item.uid)
    },
    async movimento(name, id, { valor, dia, descricao }) {
      const place = placeNamed(name)
      const step = place.steps.find((known) => id && known.move?.startsWith(id))
      if (!step) throw new Error('Informe o id do movimento, como em ver_patrimonio com o lugar.')
      await patrimonio.saveMove(place.uid, { kind: step.kind, cents: valor ? parseCents(valor) : step.cents, note: descricao ?? step.note, day: dia ?? step.day }, step.move)
    },
  }
  const MONEY_PARTS = {
    lancamento: ['novo_nome', 'valor', 'dia', 'categoria'], conta: ['novo_nome', 'valor', 'dia', 'categoria', 'repete', 'vezes'], meta: ['novo_nome', 'valor', 'categoria', 'onde', 'prazo'],
    guardado: ['valor', 'dia', 'descricao', 'onde'], lugar: ['novo_nome', 'tipo_de_lugar', 'banco', 'detalhe'], movimento: ['valor', 'dia', 'descricao'],
  }

  tool('editar_financas', 'money', 'Corrige algo já anotado em Finanças ou no Patrimônio. Só o que vier muda. Não move dinheiro.',
    {
      tipo: text('lugar é um lugar ou bem do Patrimônio, e movimento é o dinheiro que entrou nele ou saiu dele. guardado é o de uma meta', ...Object.keys(MONEY)), nome: text('Nome de agora. De um guardado, o da meta. De um movimento, o do lugar'),
      id: text('De um lancamento ou guardado, como em ver_financas. De um movimento, como em ver_patrimonio'), novo_nome: text('Novo nome'), valor: text('Em reais. Negativo é gasto, retirada ou saída'), dia: text('Dia ou vencimento, como 2026-12-24'),
      categoria: text('Categoria', ...financas.CATEGORIES), repete: text('De uma conta', ...Object.keys(EVERY)), vezes: number('De uma conta: quantas faltam. 0 é sem fim'), descricao: text('De um guardado ou movimento'),
      tipo_de_lugar: text('De um lugar', ...patrimonio.KINDS.map(nameOf)), banco: text('De um lugar'), detalhe: text('De um lugar'), onde: text('Lugar onde fica o dinheiro de uma meta ou de um guardado'),
      prazo: text('De uma meta de juntar: até que dia ter tudo, como 2027-06-30. nenhum tira o prazo'),
    }, ['tipo', 'nome'],
    async ({ tipo, nome, id = '', ...fields }) => {
      only(fields, MONEY_PARTS[tipo], tipo)
      await MONEY[tipo](nome, id, fields)
      return `Corrigido: ${fields.novo_nome ?? nome}`
    })

  const fileOf = async (id) => {
    const item = String(id).length >= 6 && estudos.openToAi(await conexao.library()).find((file) => file.sha256.startsWith(id))
    if (!item) throw new Error(`Não existe arquivo com o id ${id}.`)
    return item
  }
  const FILE = { id: text('Id mostrado por buscar_arquivos') }

  tool('importar_extrato', 'money', 'Traz para Finanças os lançamentos de um arquivo de extrato OFX ou CSV. O que já está lá não se repete.', { ...FILE, inverter: flag('Verdadeiro se no arquivo os gastos são positivos') }, ['id'],
    async ({ id, inverter = false }) => {
      const item = await fileOf(id)
      if (!/\.(ofx|csv)$/i.test(item.name)) throw new Error('O extrato precisa ser um arquivo OFX ou CSV.')
      const reply = await fetch(await conexao.urlOf(item))
      if (!reply.ok) throw new Error('Não consegui ler o arquivo.')
      const { lines } = await readStatement(new Uint8Array(await reply.arrayBuffer()))
      const { added } = await financas.importLines(lines, inverter)
      return `${added} lançamentos novos de ${lines.length} no arquivo.`
    })

  tool('mover_arquivo', 'change', 'Baixa um arquivo para este celular, envia para um computador da pessoa, tira o que foi baixado daqui, ou muda a pasta de um livro ou HQ na Estante.',
    { ...FILE, acao: text('O que fazer. tirar apaga só a cópia deste celular', 'baixar', 'enviar', 'tirar', 'organizar'), aparelho: text('Nome do computador, para enviar'),
      estante: text('Para organizar: a pasta', ...Object.values(estante.CATEGORIES)), colecao: text('Para organizar: a coleção dentro da pasta, como o nome de uma série. Vazio tira') }, ['id', 'acao'],
    async ({ id, acao, aparelho = '', estante: shelf, colecao }) => {
      const item = await fileOf(id)
      if (acao === 'organizar') {
        if (item.kind !== 'book') throw new Error(`${item.name} não é um livro nem uma HQ.`)
        if (shelf === undefined && colecao === undefined) throw new Error('Diga a pasta ou a coleção.')
        await estante.place(item, { category: shelf && (Object.keys(estante.CATEGORIES).find((key) => fold(estante.CATEGORIES[key]) === fold(shelf)) ?? shelf), collection: colecao })
        const [now] = estante.placed([item])
        return `${item.title} está em ${[estante.CATEGORIES[now.category], now.collection].filter(Boolean).join(' › ')}.`
      }
      if (acao === 'baixar') {
        await conexao.download(item)
        return `${item.name} está neste celular.`
      }
      if (!conexao.isHere(item)) throw new Error(`${item.name} não está neste celular.`)
      if (acao === 'tirar') {
        await conexao.removeDownload(item)
        return `${item.name} saiu deste celular.`
      }
      const peer = named(conexao.peers(), aparelho, 'Computador', nameOf)
      await conexao.send(item, peer.id)
      return `${item.name} enviado para ${peer.name}.`
    }, () => '')

  tool('anime', ({ acao }) => (acao === 'ver' ? 'read' : 'change'), 'Mostra as séries da pessoa, adiciona uma, procura episódios novos ou marca o que foi visto.',
    { acao: text('O que fazer', 'ver', 'adicionar', 'atualizar', 'visto', 'nao_visto'), nome: text('Nome da série'), endereco: text('Para adicionar: playlist ou vídeo do YouTube, ou a página em um serviço oficial'), episodio: number('Número do episódio') }, ['acao'],
    async ({ acao, nome = '', endereco = '', episodio }) => {
      if (acao === 'adicionar') return `Adicionado: ${(await anime.add(endereco)).map((uid) => dados.find(uid).title).join(', ')}`
      if (acao === 'ver' && !nome.trim()) {
        const known = new Set(dados.list('anime').map((item) => item.url))
        return [...dados.list('anime').map((item) => {
          const all = anime.episodesOf(item.uid)
          return `- ${item.title}: ${all.filter((one) => one.watched_at).length} de ${all.length} vistos`
        }), 'Prontas para adicionar:', ...ready.playlists.filter(([, id]) => !known.has(`youtube:playlist:${id}`)).map(([name, id]) => `- ${name}: https://www.youtube.com/playlist?list=${id}`)].join('\n')
      }
      const series = named(dados.list('anime'), nome, 'Anime', title)
      if (acao === 'atualizar') await anime.refresh(series)
      const all = anime.episodesOf(series.uid)
      if (acao === 'ver' || acao === 'atualizar') return `${series.title}, ${all.length} episódios:\n${all.slice(0, 200).map((item) => `${item.number}. ${item.title}${item.watched_at ? ' [visto]' : ''}`).join('\n')}`
      const one = all.find((item) => item.number === episodio)
      if (!one) throw new Error(`${series.title} não tem o episódio ${episodio}.`)
      await anime.mark(one.uid, acao === 'visto')
      return `${series.title}, episódio ${episodio}: ${acao === 'visto' ? 'visto' : 'não visto'}.`
    })

  const THEMES = Object.fromEntries(Object.entries(temas).map(([key, theme]) => [fold(theme.name), key]))
  const SETTINGS = {
    tema: [Object.keys(THEMES), async (value) => {
      await dados.set('theme', THEMES[value])
      ;(await import('../aparencia.js')).apply(THEMES[value], true)
    }],
    meu_lugar: [null, async (value) => {
      const [place] = await (await import('../mundo/fontes.js')).places(value)
      if (!place) throw new Error('Nenhuma cidade com esse nome.')
      await resumo.setHome({ name: place.name, lon: place.lon, lat: place.lat })
    }],
    avisar_sobre_prazos: [['ligado', 'desligado'], async (value) => (await import('../avisos.js')).choose({ on: value === 'ligado' })],
    antecedencia_dos_avisos: [null, async (value) => (await import('../avisos.js')).choose({ lead: Number(value) }), 'minutos, de 5 a 1440'],
    nome_da_ia: [null, (value) => persona.rename(value)],
    olho: [['ligado', 'desligado'], async (value) => (await import('../companhia.js')).settings.show(value === 'ligado')],
    modo_ameaca_sem_avisar: [['ligado', 'desligado'], (value) => dados.set('threat', value === 'ligado')],
    frequencia_do_modo_ameaca: [Object.keys(PACES), (value) => dados.set('threatPace', PACES[value])],
    jogo_do_modo_ameaca: [Object.keys(GAMES), (value) => dados.set('threatGame', GAMES[value])],
  }

  tool('mudar_ajuste', 'change', 'Muda um ajuste deste celular. Os outros ajustes só a pessoa muda.',
    { ajuste: text('Ajuste', ...Object.keys(SETTINGS)), valor: text(Object.entries(SETTINGS).map(([name, [values, , about]]) => `${name}: ${values?.join(', ') ?? about ?? 'texto'}`).join('; ')) }, ['ajuste', 'valor'],
    async ({ ajuste, valor }) => {
      const [values, change] = SETTINGS[ajuste]
      const value = values ? fold(valor.trim()) : valor.trim()
      if (!value || (values && !values.includes(value))) throw new Error(`Valores: ${values?.join(', ') ?? 'um texto'}.`)
      await change(value)
      return `${ajuste.replaceAll('_', ' ')}: ${valor}.`
    })
}
