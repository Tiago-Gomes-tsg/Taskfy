// O que a pessoa faz nas telas do celular, a IA daqui também faz, a menos que esteja escrito aqui por que não. No PC é tests/test_agent_reach.py.
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { test } from 'node:test'

const SRC = new URL('../src/', import.meta.url)
const read = (path) => readFileSync(new URL(path, SRC), 'utf8')
const folder = (path) => readdirSync(new URL(path, SRC)).filter((name) => name.endsWith('.js')).map((name) => read(path + name))
const HELP = 'Dê isso a uma ferramenta em src/agente, ou diga em FORA por que fica com a pessoa.'

/** Cada função de outro módulo que estes arquivos usam, como financas.saveEntry. */
function used(files) {
  const found = new Set()
  for (const text of files) {
    for (const [, alias, name] of text.matchAll(/import \* as (\w+) from '\.\.\/([\w/]+)\.js'/g)) {
      for (const [, item] of text.matchAll(new RegExp(`(?<!\\w|\\w\\.)${alias}\\.(\\w+)`, 'g'))) found.add(`${name}.${item}`)
    }
    for (const [, items, name] of text.matchAll(/import \{([^}]+)\} from '\.\.\/([\w/]+)\.js'/g)) for (const item of items.split(',')) found.add(`${name}.${item.trim().split(' ')[0]}`)
  }
  return found
}
const exported = (name) => new Set([...read(`${name}.js`).matchAll(/^export (?:async )?(?:function\*?|const|let) (\[[^\]]+\]|\w+)/gm)].flatMap(([, names]) => names.match(/\w+/g)))

const MODULES = ['academia', 'anime', 'bases', 'bloqueio', 'cadernos', 'cardio', 'catalogo', 'conexao', 'conquistas', 'corpo', 'cronograma', 'estante', 'estudos', 'financas', 'foco', 'github', 'google', 'notas', 'patrimonio', 'persona', 'planejar', 'regras', 'resumo', 'taxas']
// O que fica com a pessoa, ou só mostra algo na tela.
const FORA = {
  // A Academia tem um trabalho próprio em andamento.
  academia: 'asOption MAX_OPTIONS MUSCLES PLANS MAX_TEXT KINDS missing misplaced setMuscle photoOf setPhoto removeItem moveItem workoutFor changeSet removeSet today history lastTime week setLoad guess suggestion bests toNumber numberText weightText bestText setsText MAX_DROPS wayOf countedOf hasWeights partsOf nextDrop',
  // O vídeo na tela, e a senha do Jellyfin.
  anime: 'outside savePosition signIn streamOf',
  // escrever_nota faz o resto, com o texto da base inteira.
  // A senha de Finanças só a pessoa liga, desliga e digita.
  bloqueio: 'isOpen close open turnOn change turnOff recover',
  bases: 'KINDS bare nameOf one discard starting add store rename change editable',
  // Ela responde na própria conversa, e lê com entriesForAi. noteOf só diz na tela se a nota ainda existe.
  cadernos: 'askAi ask around entries noteOf',
  // Para descartar o tempo, ela termina e apaga a série, que pede a confirmação da pessoa.
  cardio: 'androidWarns discard',
  // Ler um catálogo é na tela. Pela conversa do computador, ela procura e põe na Estante.
  catalogo: 'openFeed search pageUrl',
  // Quais aparelhos entram e saem é a pessoa quem decide.
  conexao: 'isOnline syncing deviceName readInvitation join askToJoin forget broughtBy takenOut keepOut bringBack awayAddress ask showScreen sync filesChanged',
  conquistas: 'fresh',
  // anotar_corpo sem valor tira uma medida, e ver_relatorio mostra o resto.
  corpo: 'PARTS SIZES MAX_NOTE sizeOf dayText history notes days sheetOf calculated changes gainText massIndex sizeText remove removeDay',
  // guardar_materias usa outra função.
  cronograma: 'EVERY_DAY weekdayOf minutesOf crossing saveSubject taskFor',
  estante: 'MAX_COLLECTION shelf collections shortTitle inShelfOrder placeOf',
  // setForAi e setSourceForAi são a marca Só para mim.
  estudos: 'MINUTES courseOf nextOf byKey keepPlace setForAi setSourceForAi momentText momentOf usualTime',
  financas: 'CATEGORIES APART GOALS goalText',
  // Ela começa e encerra. Pausar é um toque na tela do foco, e onChange só avisa as outras partes.
  foco: 'pause',
  // Conectar a conta.
  github: 'connected login connect connectAlerts disconnect',
  // Conectar a conta.
  google: 'DAYS parts can connected email connect disconnect isOn kept keptMail',
  // escrever_nota faz o resto. A memória é ligada pela pessoa.
  notas: 'WIKI LINK TAG splitFront outsideCode isAddress toggleTask nameOf folderOf about all one follow backlinks edges daily FOLDER memoryOn memories',
  patrimonio: 'heldText',
  // Ela lança com lancar_dinheiro.
  planejar: 'saveTyped toPay',
  persona: 'DEFAULT LONGEST heard',
  // A ordem e os grupos são de quem olha a lista.
  regras: 'reopen dueOnly nextInterval reviewsToday sameAnswer choicesFor SORTS byDay isOpen',
  resumo: 'home speech',
  taxas: 'stale',
}

test('o que as telas fazem, a IA alcança', () => {
  const [screens, tools] = [used(folder('telas/')), used([...folder('agente/')])]
  const forgotten = MODULES.flatMap((name) => [...exported(name)].filter((item) => screens.has(`${name}.${item}`) && !tools.has(`${name}.${item}`) && !FORA[name].split(' ').includes(item)).map((item) => `${name}.${item}`))
  assert.deepEqual(forgotten, [], HELP)
})

test('a lista do que fica de fora não tem nome velho', () => {
  for (const [name, items] of Object.entries(FORA)) assert.deepEqual(items.split(' ').filter((item) => item && !exported(name).has(item)), [], name)
})

test('todo campo de uma tarefa tem ferramenta', () => {
  const [, fields] = read('regras.js').match(/EMPTY_TASK = \{([^}]+)\}/)
  // Guardados pelo aplicativo, ou que nenhuma tela do celular mostra.
  const kept = ['icon_name', 'start_datetime', 'actual_minutes', 'timer_enabled']
  const tools = read('agente/ferramentas.js')
  const forgotten = [...fields.matchAll(/(\w+):/g)].map(([, name]) => name).filter((name) => !kept.includes(name) && !tools.includes(name))
  assert.deepEqual(forgotten, [], HELP)
})

test('os ajustes do modo ameaça são os da tela', () => {
  const [mode, tool] = [read('ameaca/modo.js'), read('agente/gerir.js')]
  const keys = (text, name) => [...text.match(new RegExp(`const ${name} = \\{([^}]+)\\}`))[1].matchAll(/(\w+): \[|: '(\w+)'/g)].map(([, a, b]) => a ?? b)
  for (const name of ['PACES', 'GAMES']) assert.deepEqual(keys(tool, name), keys(mode, name))
})
