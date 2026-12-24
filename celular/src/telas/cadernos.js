import { fold } from '../adicionar.js'
import * as cadernos from '../cadernos.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as ia from '../ia.js'
import { readTexts } from '../livro.js'
import { button, card, confirm, count, empty, field, h, icon, iconButton, input, row, sheet, textarea, toast, warn } from '../tela.js'
import { formatMoment } from '../tempo.js'
import { setup } from './agente.js'

export const tab = 'estudar'
export const parent = (uid) => (dados.find(uid) ? 'cadernos' : 'estudar')
export const title = (uid) => dados.find(uid)?.name ?? 'Cadernos'
export const actions = (uid) => {
  const notebook = dados.find(uid)
  return notebook ? iconButton('Editar caderno', 'edit', () => edit(notebook)) : iconButton('Novo caderno', 'plus', () => edit())
}
const KINDS = { answer: 'Resposta da IA', search: 'Trechos encontrados', summary: 'Resumo da IA', note: 'Anotação' }

export function render(place, uid) {
  const notebook = dados.find(uid)
  if (notebook) return renderNotebook(place, notebook)
  const all = dados.list('notebook').sort((a, b) => b.updated_at.localeCompare(a.updated_at))
  if (!all.length) {
    return void place.append(empty('book', 'Um caderno para cada assunto', 'Junte PDFs, livros e anotações, busque neles e veja de qual trecho veio cada resposta.',
      button('Novo caderno', () => edit(), { kind: 'primary', icon: 'plus' })))
  }
  place.append(h('div', { class: 'lista' }, all.map((item) => row({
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
  place.append(
    row({ name: 'folder', title: sources.length ? count(sources.length, 'fonte', 'fontes') : 'Nenhuma fonte ainda',
      detail: sources.length ? sources.map((item) => item.title).join(', ').slice(0, 90) : 'Adicione um PDF, um livro ou um texto', onclick: () => showSources(notebook), end: icon('right', 20) }),
    sources.length > 0 && h('form', { class: 'rapida', onsubmit: ask }, question, h('button', { class: 'btn btn-primary btn-icone', 'aria-label': 'Buscar' }, icon('search'))),
    sources.length > 0 && h('div', { class: 'acoes mt-0' }, button('Perguntar à IA', askAi, { icon: 'agent' }), button('Resumir', () => think(''), { icon: 'list' })), status,
    button('Anotar', () => editNote(notebook), { icon: 'edit', class: 'btn btn-secondary w-100 my-2' }),
    ...cadernos.entries(notebook.uid).slice(0, 100).map((entry) => entryCard(notebook, entry)))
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
  sheet([citation.title, citation.place].filter(Boolean).join(' · '), parts.map((text) => h('p', {}, text === citation.text ? h('strong', {}, text) : text)))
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

function showSources(notebook) {
  const list = h('div', {})
  const status = h('p', { class: 'dica', role: 'status' })
  const draw = () => {
    const sources = cadernos.sources(notebook.uid)
    list.replaceChildren(sources.length ? h('div', { class: 'lista' }, sources.map((source) => h('div', { class: 'd-flex align-items-center' },
      row({ title: source.title, detail: source.kind === 'text' ? 'Texto' : source.kind.toUpperCase() }),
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
      button('Colar um texto', () => pasteText(notebook, draw), { icon: 'copy' })))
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
