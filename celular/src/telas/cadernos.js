import { fold } from '../adicionar.js'
import * as cadernos from '../cadernos.js'
import * as conexao from '../conexao.js'
import * as conquistas from '../conquistas.js'
import * as dados from '../dados.js'
import * as estudos from '../estudos.js'
import * as ia from '../ia.js'
import { readTexts } from '../livro.js'
import * as notas from '../notas.js'
import { button, card, confirm, count, empty, field, h, icon, iconButton, input, longList, row, sheet, textarea, toast, warn } from '../tela.js'
import { formatMoment } from '../tempo.js'
import * as persona from '../persona.js'
import { computer, setup } from './agente.js'
import { ask as askHomework } from './deveres.js'
import { prepare } from './conversa.js'

export const tab = 'estudar'
export const parent = (uid) => (dados.find(uid) ? 'cadernos' : 'estudar')
export const title = (uid) => dados.find(uid)?.name ?? 'Cadernos'
export const actions = (uid) => {
  const notebook = dados.find(uid)
  return h('div', { class: 'd-flex' }, iconButton('Como usar os Cadernos', 'help', guide),
    notebook ? iconButton('Editar caderno', 'edit', () => edit(notebook)) : iconButton('Novo caderno', 'plus', () => edit()))
}
const KINDS = { answer: 'Resposta da IA', search: 'Trechos encontrados', summary: 'Resumo da IA', note: 'Anotação' }
const GUIDE = [
  ['1. Crie um caderno', 'Um caderno guarda um assunto, como uma matéria ou uma prova. Toque no + e dê um nome.'],
  ['2. Adicione as fontes', 'Fontes são o que você quer estudar: PDF, EPUB, Word, uma nota ou um texto colado. Páginas escaneadas são só imagens e não funcionam.'],
  ['3. Pergunte', 'A lupa mostra os trechos que combinam. Perguntar à IA escreve uma resposta, usando só as suas fontes.'],
  ['4. Confira', 'Os números como [1] mostram de onde veio cada parte. Toque no trecho, abaixo da resposta, para ler o original.'],
  ['5. Guarde o que importa', 'Resumir mostra os pontos principais. Anotar guarda as suas ideias.'],
  ['6. Use as suas aulas', 'Em Materiais ficam os vídeos, fotos e documentos da pasta escolhida no computador, com as aulas em ordem. O computador transcreve cada aula uma vez só.'],
  ['7. Escolha o que a IA vê', 'O cadeado deixa um material ou uma fonte só para você: aparece na sua busca, e nunca vai para a IA. Do resto, ela recebe só os trechos ligados à pergunta, para gastar pouco.'],
  ['8. Marque o dever de casa', 'É uma tarefa com dia e hora: exercícios, cartões, uma aula ou leitura. Atrasou? Mude o horário.'],
  ['9. Estude com a IA', (name) => `Abre uma conversa em que a ${name} explica a matéria, faz perguntas ou revisa os cartões com você. Também dá para pedir direto a ela, escrevendo ou falando.`],
]
// Os mesmos pedidos de notebooks_page.py.
const STUDY = [
  ['book', 'Explicar a matéria', (name) => `Me explique a matéria do Caderno “${name}”, do básico ao mais difícil, com exemplos simples. Pare de tempos em tempos para ver se eu entendi.`],
  ['help', 'Me fazer perguntas', (name) => `Me faça perguntas sobre o Caderno “${name}”, uma de cada vez. Espere a minha resposta, corrija com base nas fontes e, no fim, diga o que preciso rever.`],
  ['cards', 'Revisar meus cartões', (name) => `Revise comigo os cartões de hoje do baralho “${name}”, um de cada vez: mostre só a pergunta, espere a minha resposta, corrija e registre como me saí. Se o baralho não existir, ofereça criar cartões a partir do Caderno.`],
  ['calendar', 'Me passar um dever de casa', (name) => `Me passe um dever de casa do Caderno “${name}”, como um professor: monte os exercícios a partir das fontes, veja meus horários livres e combine o dia e a hora comigo antes de marcar.`],
  ['star', 'Criar conquistas para mim', (name) => `Veja como vão os meus estudos e crie até três conquistas possíveis para o Caderno “${name}”.`],
]

function guide() {
  sheet('Como usar os Cadernos', h('p', {}, 'Você junta o material de um assunto, e a IA ajuda a estudar só com ele. É a mesma ideia do NotebookLM, do Google.'),
    GUIDE.map(([title, text]) => card(h('h2', {}, title), h('p', { class: 'mb-0' }, typeof text === 'function' ? text(persona.name()) : text))))
}

function study(notebook) {
  const panel = sheet('Estudar com a IA', h('div', { class: 'lista' }, STUDY.map(([name, title, ask]) => row({ name, title, onclick: () => {
    panel.close()
    const { id } = computer()
    if (id === 'aqui' && !ia.ready()) return void (location.hash = '#/agente')
    prepare(ask(notebook.name))
    location.hash = `#/conversa/${id}/nova`
  } }))))
}

export function render(place, uid) {
  const notebook = dados.find(uid)
  if (notebook) return renderNotebook(place, notebook)
  const [aulas, open] = [dados.list('material').filter((item) => item.kind === 'video').length, estudos.homework().filter((item) => !estudos.isDone(item))]
  const late = open.filter(estudos.isLate).length
  place.append(h('div', { class: 'lista' },
    row({ name: 'folder', title: 'Materiais', detail: aulas ? count(aulas, 'aula em vídeo', 'aulas em vídeo') : 'Aulas, fotos, prints e documentos', onclick: () => { location.hash = '#/materiais' }, end: icon('right', 20) }),
    row({ name: 'calendar', title: 'Dever de casa', detail: open.length ? [count(open.length, 'aberto', 'abertos'), late && count(late, 'atrasado', 'atrasados')].filter(Boolean).join(' · ') : 'Nenhum aberto',
      onclick: () => { location.hash = '#/deveres' }, end: icon('right', 20) }),
    row({ name: 'star', title: 'Conquistas', detail: `${count(conquistas.earned('study').length, 'ganha', 'ganhas')} · ${count(conquistas.waiting('study').length, 'meta aberta', 'metas abertas')}`,
      onclick: () => { location.hash = '#/premios' }, end: icon('right', 20) })))
  const all = dados.list('notebook').sort((a, b) => b.updated_at.localeCompare(a.updated_at))
  if (!all.length) {
    return void place.append(empty('book', 'Um caderno para cada assunto', 'Junte PDFs, livros e anotações, busque neles e veja de qual trecho veio cada resposta.',
      button('Novo caderno', () => edit(), { kind: 'primary', icon: 'plus' })))
  }
  place.append(h('h2', { class: 'secao' }, 'Cadernos'), h('div', { class: 'lista' }, all.map((item) => row({
    name: 'book', title: item.name, detail: `${count(cadernos.sources(item.uid).length, 'fonte', 'fontes')} · ${formatMoment(item.updated_at)}`,
    onclick: () => { location.hash = `#/cadernos/${item.uid}` } }))))
}

function edit(notebook) {
  const name = input({ value: notebook?.name ?? '', maxlength: 80, required: true, placeholder: 'Redes de computadores' })
  const save = async (event) => {
    event.preventDefault()
    const value = name.value.trim().split(/\s+/).join(' ')
    if (!value) return
    if (dados.list('notebook').some((item) => item.uid !== notebook?.uid && fold(item.name) === fold(value))) return toast('Já existe um caderno com esse nome.')
    const uid = await dados.save(notebook?.uid ?? (await dados.uidOf('notebook', '', fold(value))), 'notebook', { name: value })
    panel.close()
    location.hash = `#/cadernos/${uid}`
  }
  const remove = async () => {
    if (!(await confirm('Excluir caderno?', `As fontes, respostas e anotações de “${notebook.name}” saem de todos os aparelhos. Os arquivos originais ficam.`, 'Excluir'))) return
    panel.close()
    location.hash = '#/cadernos'
    await cadernos.remove(notebook.uid)
  }
  const panel = sheet(notebook ? 'Caderno' : 'Novo caderno', h('form', { onsubmit: save }, field('Assunto', name),
    h('div', { class: 'acoes' }, notebook && button('Excluir', remove, { kind: 'danger', icon: 'delete' }), h('button', { class: 'btn btn-primary' }, 'Salvar'))))
}

function renderNotebook(place, notebook) {
  const sources = cadernos.sources(notebook.uid)
  const question = input({ type: 'search', placeholder: 'Busque nas fontes', 'aria-label': 'Busque nas fontes', maxlength: 500, enterkeyhint: 'search' })
  const ask = async (event) => {
    event.preventDefault()
    if (!question.value.trim()) return question.focus()
    question.blur()
    await cadernos.ask(notebook.uid, question.value)
  }
  /** A IA lê os trechos daqui e responde, sem o computador. Sem pergunta, faz um resumo. */
  const think = async (wanted) => {
    if (!ia.ready()) return setup()
    if (ia.limit() && ia.spent() >= ia.limit() && !(await confirm('Limite do mês atingido', 'O gasto deste mês chegou ao valor que você definiu. Perguntar mesmo assim?', 'Perguntar'))) return
    status.textContent = 'A IA está lendo as fontes…'
    try { await cadernos.askAi(notebook.uid, wanted) } finally { status.textContent = '' }
  }
  const status = h('p', { class: 'dica', role: 'status' })
  const askAi = () => {
    if (!question.value.trim()) {
      toast('Escreva a pergunta no campo acima.')
      return question.focus()
    }
    question.blur()
    return think(question.value)
  }
  place.append(...[
    row({ name: 'folder', title: sources.length ? count(sources.length, 'fonte', 'fontes') : 'Nenhuma fonte ainda',
      detail: sources.length ? sources.map((item) => item.title).join(', ').slice(0, 90) : 'Adicione um PDF, um livro, uma nota ou um texto', onclick: () => showSources(notebook), end: icon('right', 20) }),
    sources.length > 0 && h('form', { class: 'rapida', onsubmit: ask }, question, h('button', { class: 'btn btn-primary btn-icone', 'aria-label': 'Buscar' }, icon('search'))),
    sources.length > 0 && h('div', { class: 'acoes mt-0' }, button('Perguntar à IA', askAi, { icon: 'agent' }), button('Resumir', () => think(''), { icon: 'list' })), status,
    sources.length > 0 && button('Estudar com a IA', () => study(notebook), { icon: 'agent', class: 'btn btn-secondary w-100' }),
    h('div', { class: 'acoes my-2' }, button('Anotar', () => editNote(notebook), { icon: 'edit' }), button('Dever de casa', () => askHomework({ notebook: notebook.uid }), { icon: 'calendar' })),
    ...cadernos.entries(notebook.uid).slice(0, 100).map((entry) => entryCard(notebook, entry))].filter(Boolean))
}

function entryCard(notebook, entry) {
  const remove = async () => {
    if (await confirm('Excluir?', `“${entry.title.slice(0, 80)}” sai deste caderno.`, 'Excluir')) await dados.erase(entry.uid)
  }
  const citations = entry.citations ?? []
  return card(
    h('div', { class: 'd-flex align-items-center' }, h('span', { class: 'text-secondary flex-fill' }, KINDS[entry.kind] ?? ''),
      entry.kind === 'note' && iconButton('Editar', 'edit', () => editNote(notebook, entry)), iconButton('Excluir', 'delete', remove)),
    h('h2', {}, entry.title), entry.body && h('p', { style: 'white-space:pre-wrap;overflow-wrap:anywhere' }, entry.body),
    citations.map((citation, index) => row({
      title: `[${index + 1}] ${[citation.title, citation.place].filter(Boolean).join(' · ')}`,
      detail: entry.kind === 'search' && (citation.text.length > 220 ? `${citation.text.slice(0, 220)}…` : citation.text), onclick: () => showPassage(notebook, citation) })))
}

async function showPassage(notebook, citation) {
  const parts = await cadernos.around(notebook.uid, citation)
  const second = estudos.momentOf(citation.place)
  const lesson = second === null ? null : estudos.byKey(cadernos.sources(notebook.uid).find((item) => item.title === citation.title && item.material)?.material)
  const panel = sheet([citation.title, citation.place].filter(Boolean).join(' · '), lesson && button('Assistir neste ponto', () => {
    panel.close()
    location.hash = `#/aula/${lesson.uid}/${second}`
  }, { kind: 'primary', icon: 'play', class: 'btn btn-primary w-100 mb-3' }), parts.map((text) => h('p', {}, text === citation.text ? h('strong', {}, text) : text)))
}

function editNote(notebook, entry) {
  const name = input({ value: entry?.title ?? '', maxlength: 120 })
  const body = textarea({ value: entry?.body ?? '', rows: 8, maxlength: 50000, required: true })
  const save = async (event) => {
    event.preventDefault()
    if (!body.value.trim()) return
    await cadernos.saveNote(notebook.uid, entry?.uid, name.value, body.value)
    panel.close()
  }
  const panel = sheet(entry ? 'Editar anotação' : 'Nova anotação', h('form', { onsubmit: save }, field('Título', name), field('Anotação', body), h('button', { class: 'btn btn-primary w-100' }, 'Salvar')))
}

function pickNotes(notebook, draw) {
  const used = new Set(cadernos.sources(notebook.uid).filter((item) => item.kind === 'note').map((item) => item.title.toLowerCase()))
  const all = notas.all().filter((note) => !note.path.startsWith(`${notas.FOLDER}/`) && !used.has(note.path.slice(0, -3).toLowerCase()))
  if (!all.length) return toast('Não há outra nota para adicionar.')
  const search = input({ type: 'search', placeholder: 'Buscar pelo nome', 'aria-label': 'Buscar pelo nome' })
  const list = h('div', {})
  const show = () => list.replaceChildren(longList(all.filter((note) => fold(note.path).includes(fold(search.value.trim()))), (note) => row({
    name: 'note', title: notas.nameOf(note.path), detail: notas.folderOf(note.path), onclick: async () => {
      await cadernos.addNote(notebook.uid, note)
      panel.close()
      draw()
    } })))
  search.addEventListener('input', show)
  show()
  const panel = sheet('Notas', h('p', { class: 'dica' }, 'Quando a nota mudar, o caderno usa o texto novo.'), h('div', { class: 'mb-3' }, search), list)
}

function showSources(notebook) {
  const list = h('div', {})
  const status = h('p', { class: 'dica', role: 'status' })
  const draw = () => {
    const sources = cadernos.sources(notebook.uid)
    list.replaceChildren(sources.length ? h('div', { class: 'lista' }, sources.map((source) => h('div', { class: 'd-flex align-items-center' },
      row({ title: source.title, detail: [source.kind === 'note' ? (cadernos.noteOf(source) ? 'Nota' : 'Nota que não existe mais: vale o último texto') : source.kind === 'text' ? 'Texto' : source.kind.toUpperCase(), !cadernos.forAi(source) && 'Só para mim'].filter(Boolean).join(' · ') }),
      // A IA já lê as notas, então um cadeado aqui prometeria demais.
      source.kind !== 'note' && iconButton(cadernos.forAi(source) ? `Deixar ${source.title} só para mim` : `Liberar ${source.title} para a IA`, 'lock', async () => {
        const allowed = !cadernos.forAi(source)
        await estudos.setSourceForAi(source, allowed)
        toast(allowed ? 'A IA já pode usar esta fonte.' : 'Agora só você usa esta fonte.')
        draw()
      }, { 'aria-pressed': String(!cadernos.forAi(source)) }),
      iconButton(`Remover ${source.title}`, 'delete', async () => {
        if (!(await confirm('Remover fonte?', `“${source.title}” sai deste caderno. O arquivo original fica onde está.`, 'Remover'))) return
        await dados.erase(source.uid)
        draw()
      })))) : '')
  }
  /** Lê o arquivo aqui no celular e guarda só o texto. */
  const add = async (name, load) => {
    status.textContent = `Lendo ${name}…`
    try {
      const kind = name.split('.').pop().toLowerCase()
      const parts = await readTexts(name, await load())
      await cadernos.addSource(notebook.uid, name.replace(/\.\w+$/, ''), kind, parts.flatMap(([text, place]) => cadernos.split(text, place)))
      draw()
    } finally { status.textContent = '' }
  }
  const picker = h('input', { type: 'file', hidden: true, multiple: true, accept: '.pdf,.epub,.docx,.txt,.md', onchange: async () => {
    for (const file of picker.files) await add(file.name, () => file.arrayBuffer()).catch((error) => warn(error.message))
    picker.value = ''
  } })
  const fromLibrary = async () => {
    const items = (await conexao.library()).filter((item) => /\.(pdf|epub|docx|txt|md)$/i.test(item.name) && conexao.reachable(item))
    if (!items.length) return toast('Nenhum aparelho ligado tem PDF, livro ou texto.')
    const chosen = sheet('Arquivos dos aparelhos', h('div', { class: 'lista' }, items.slice(0, 300).map((item) => row({
      name: 'book', title: item.title, detail: conexao.places(item).join(' e '), onclick: async () => {
        chosen.close()
        await add(item.name, async () => {
          const response = await fetch(await conexao.urlOf(item))
          if (!response.ok) throw new Error('Não consegui ler o arquivo. Tente de novo.')
          return response.arrayBuffer()
        })
      } }))))
  }
  draw()
  sheet('Fontes', list, status, picker,
    h('div', { class: 'd-grid gap-2' }, button('Arquivos dos aparelhos', fromLibrary, { icon: 'devices' }), button('Arquivos do celular', () => picker.click(), { icon: 'upload' }),
      button('Notas', () => pickNotes(notebook, draw), { icon: 'note' }), button('Colar um texto', () => pasteText(notebook, draw), { icon: 'copy' })))
}

function pasteText(notebook, done) {
  const name = input({ maxlength: 120 })
  const text = textarea({ rows: 8, required: true })
  const save = async (event) => {
    event.preventDefault()
    if (!text.value.trim()) return
    await cadernos.addSource(notebook.uid, name.value.trim() || text.value.trim().split(/\s+/).join(' ').slice(0, 60), 'text', cadernos.split(text.value), 1)
    panel.close()
    done()
  }
  const panel = sheet('Colar um texto', h('form', { onsubmit: save }, field('Título', name), field('Texto', text), h('button', { class: 'btn btn-primary w-100' }, 'Adicionar')))
}
