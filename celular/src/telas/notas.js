import { fold } from '../adicionar.js'
import * as dados from '../dados.js'
import * as mapa from '../mapa.js'
import { inline, marcacao } from '../marcacao.js'
import * as notas from '../notas.js'
import { byName } from '../ordem.js'
import { button, chips, confirm, count, empty, field, h, icon, iconButton, input, longList, row, sheet, textarea, toast, warn } from '../tela.js'
import { formatMoment } from '../tempo.js'

const SAVE = 1200
const CALLOUTS = { note: 'Nota', info: 'Informação', tip: 'Dica', warning: 'Atenção', danger: 'Perigo', example: 'Exemplo', question: 'Pergunta', quote: 'Citação', todo: 'A fazer', success: 'Certo', failure: 'Falhou', bug: 'Erro', abstract: 'Resumo', important: 'Importante' }
const STEP = '\u2003'
// Marca o recuo de um item de lista. É uma letra reservada, que nenhum texto usa e que não conta como espaço.
const DEPTH = '\uE000'

export const tab = 'estudar'
const inFolder = (first) => first === 'pasta'
const MAP = 'mapa'
export const parent = (first, ...rest) => {
  const note = notas.one(first)
  if (rest[0] === 'editar') return `notas/${first}`
  if (first === MAP) return 'notas'
  const folder = note ? notas.folderOf(note.path) : inFolder(first) ? rest.slice(0, -1).join('/') : null
  if (folder === null) return 'estudar'
  return folder ? address(folder) : 'notas'
}
export const title = (first, ...rest) => (first === MAP ? 'Mapa' : inFolder(first) ? rest.at(-1) : notas.one(first) ? notas.nameOf(notas.one(first).path) : 'Notas')
export const actions = (first, ...rest) => {
  const note = notas.one(first)
  if (first === MAP) return null
  return note ? iconButton('Opções da nota', 'more', () => menu(note)) : iconButton('Nova nota', 'plus', () => add(inFolder(first) ? rest.join('/') : ''))
}

const address = (folder) => `notas/pasta/${encodeURIComponent(folder)}`
const go = (uid, edit) => { location.hash = `#/notas/${uid}${edit ? '/editar' : ''}` }
let query = ''
// O que está sendo escrito e ainda não foi salvo. Fica aqui porque a tela pode ser desenhada de novo.
let draft = null
let saving = Promise.resolve()

export function render(place, first, ...rest) {
  if (first === MAP) return renderMap(place)
  if (inFolder(first)) return renderFolder(place, rest.join('/'))
  const note = notas.one(first)
  if (note) return rest[0] === 'editar' ? renderEditor(place, note) : renderNote(place, note)
  if (first) return void place.append(empty('note', 'Esta nota não existe mais', 'Ela foi apagada ou mudou de nome.', button('Ver as notas', () => { location.hash = '#/notas' })))
  renderAll(place)
}

const line = (note, detail = `${notas.folderOf(note.path) ? `${notas.folderOf(note.path)} · ` : ''}${formatMoment(note.updated_at)}`) =>
  row({ name: 'note', title: notas.nameOf(note.path), detail, onclick: () => go(note.uid) })

function renderAll(place) {
  const all = notas.all()
  if (!all.length) {
    return void place.append(empty('note', 'Suas notas, ligadas umas às outras', 'Escreva aqui ou conecte o computador: são as mesmas notas do Obsidian, e a IA usa a mesma pasta para lembrar das coisas.',
      button('Nova nota', () => add(), { kind: 'primary', icon: 'plus' })))
  }
  const box = input({ type: 'search', value: query, placeholder: 'Buscar, ou #etiqueta', 'aria-label': 'Buscar nas notas', enterkeyhint: 'search' })
  const list = h('div', {})
  const draw = () => {
    query = box.value
    if (query.trim()) {
      const found = notas.search(query)
      list.replaceChildren(found.length ? longList(found, (hit) => line(hit.note, hit.line)) : h('p', { class: 'vazio' }, 'Nada encontrado.'))
      return
    }
    const folders = foldersIn('', all)
    list.replaceChildren(folders ?? '', h('h2', { class: 'secao' }, 'Recentes'), longList(all, (note) => line(note)))
  }
  let waiting
  box.addEventListener('input', () => { clearTimeout(waiting); waiting = setTimeout(draw, 150) })
  draw()
  place.append(h('div', { class: 'acoes mt-0 mb-3' }, button('Nota do dia', async () => go(await notas.daily(), true), { icon: 'calendar' }), button('Mapa', () => { location.hash = '#/notas/mapa' }, { icon: 'globe' }), button('Bases', () => { location.hash = '#/bases' }, { icon: 'table' })),
    h('div', { class: 'mb-3' }, box), list)
  return () => clearTimeout(waiting)
}

// Mapa

let drawn = { key: '' }

/** As notas e as ligações delas. As contas só são refeitas quando algo muda. */
function drawing() {
  const [all, pairs] = notas.edges()
  const key = JSON.stringify([all.map((note) => note.path), pairs])
  if (key !== drawn.key) drawn = { key, ...mapa.prepare(all, pairs) }
  return { ...drawn, notes: drawn.notes.map((note) => notas.one(note.uid) ?? note) }
}

/** O que a pessoa arrastou, só das notas que existem. */
function mapState() {
  const kept = dados.get('mapa')
  const good = (places, size) => Object.fromEntries(Object.entries(places ?? {}).filter(([path, place]) => place?.length === size && place.every(Number.isFinite) && notas.byPath(path)))
  return { deep: kept?.deep === true, moved: { flat: good(kept?.moved?.flat, 2), globe: good(kept?.moved?.globe, 3) } }
}

function renderMap(place) {
  const found = drawing()
  if (!found.notes.length) return void place.append(empty('globe', 'Ainda não há notas', 'Ligue uma nota à outra escrevendo [[nome da nota]], e elas aparecem aqui.'))
  const state = mapState()
  const canvas = h('canvas', { class: 'mapa-notas', role: 'img', 'aria-label': `Mapa de ${count(found.notes.length, 'nota', 'notas')} e ${count(found.pairs.length, 'ligação', 'ligações')}` })
  const map = mapa.show(canvas, found, state, {
    special: (note) => note.path.startsWith(`${notas.FOLDER}/`), name: (note) => notas.nameOf(note.path), choose: (note) => go(note.uid),
    save: () => dados.set('mapa', structuredClone(state)).catch((error) => warn(error.message)),
  })
  const kinds = h('div', {})
  const pick = (kind) => {
    if (kind) map.use(kind === 'globe')
    kinds.replaceChildren(chips('Desenho do mapa', [['flat', '2D'], ['globe', '3D']], state.deep ? 'globe' : 'flat', pick))
  }
  pick()
  place.append(h('div', { class: 'mapa-topo' }, kinds, iconButton('Centralizar o mapa', 'center', map.center), button('Organizar', map.organize, { icon: 'restore' })), canvas,
    h('p', { class: 'dica' }, `Arraste o fundo para mover ou girar, e um ponto para levá-lo. Dois dedos aproximam. Toque abre a nota. A outra cor é a memória da IA.${found.leftOut ? ` Aparecem as ${found.notes.length} mais ligadas; ${found.leftOut} ficaram de fora.` : ''}`))
  return map.leave
}

function foldersIn(folder, all) {
  const start = folder ? `${folder}/` : ''
  const inside = Map.groupBy(all.filter((note) => note.path.startsWith(start) && note.path.slice(start.length).includes('/')), (note) => note.path.slice(start.length).split('/')[0])
  if (!inside.size) return null
  return h('div', { class: 'lista' }, [...inside].sort(([a], [b]) => byName(a, b)).map(([name, notes]) =>
    row({ name: start + name === notas.FOLDER ? 'agent' : 'folder', title: name, detail: count(notes.length, 'nota', 'notas'), end: icon('right', 20), onclick: () => { location.hash = `#/${address(start + name)}` } })))
}

function renderFolder(place, folder) {
  const all = notas.all()
  if (folder === notas.FOLDER) {
    const use = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked: notas.memoryOn(), id: 'usar-memoria' })
    use.addEventListener('change', () => dados.set('memory', use.checked).catch((error) => warn(error.message)))
    place.append(h('div', { class: 'form-check form-switch mb-2' }, use, h('label', { class: 'form-check-label', for: 'usar-memoria' }, 'Usar a memória nas conversas deste celular')),
      h('p', { class: 'dica' }, 'Cada conversa nova começa com uma linha por assunto. O resto é lido só quando faz falta.'))
    const items = notas.memories()
    return void place.append(items.length ? h('div', { class: 'lista' }, items.map(({ note, summary }) => line(note, summary))) : h('p', { class: 'vazio' }, 'A IA ainda não guardou nada.'))
  }
  const here = all.filter((note) => notas.folderOf(note.path) === folder).sort((a, b) => byName(a.path, b.path))
  const folders = foldersIn(folder, all)
  place.append(...[folders, here.length > 0 && longList(here, (note) => line(note, formatMoment(note.updated_at)))].filter(Boolean))
  if (!folders && !here.length) place.append(h('p', { class: 'vazio' }, 'Esta pasta está vazia.'))
}

// Ler

/** Uma nota como o Obsidian mostra. Nada vira HTML, e nenhuma imagem é buscada na internet. */
function drawNote(note) {
  const lines = notas.outsideCode(notas.splitFront(note.text)[1]).map(([text, isText]) => {
    const quote = /^\s*(?:>\s?)+/.exec(text)?.[0] ?? ''
    text = text.slice(quote.length)
    if (!isText) return text
    const callout = quote && /^\[!([\w-]+)\][+-]?\s*(.*)$/.exec(text)
    if (callout) return `**${callout[2] || CALLOUTS[callout[1].toLowerCase()] || callout[1]}**`
    text = text.replace(/%%.*?%%/g, '').replace(/\s\^[\w-]+$/, '')
    // A marcação não guarda o recuo das listas, então ele vai junto do texto.
    return text.replace(/^(\s+)([-*+]|\d+[.)])\s+/, (_, space, mark) => `${mark} ${DEPTH.repeat(Math.min(6, Math.ceil(space.replaceAll('\t', '    ').length / 4)))}`)
  })
  let task = -1
  let current = note.text
  const item = (text) => {
    const depth = /^\uE000*/.exec(text)[0].length
    text = text.slice(depth)
    const found = /^\[(.)\]\s+(.*)$/su.exec(text)
    const place = depth > 0 && { style: `margin-inline-start:${depth * 1.25}rem` }
    if (!found) return h('div', { class: 'nota-nivel', ...place }, ...inline(text, leaf))
    const number = (task += 1)
    const box = h('input', { type: 'checkbox', class: 'form-check-input', checked: found[1] !== ' ' })
    box.addEventListener('change', () => {
      const seen = current
      current = notas.toggleTask(current, number)
      // Com o foco na caixa, a tela não mostraria o que chega de outro aparelho.
      box.blur()
      saving = saving.then(() => notas.save(note.uid, notas.toggleTask(seen, number), seen)).catch((error) => { box.checked = !box.checked; warn(error.message) })
    })
    return h('label', { class: 'nota-tarefa', ...place }, box, h('span', {}, ...inline(found[2], leaf)))
  }
  const open = (target, text) => h('a', { href: '#', onclick: (event) => { event.preventDefault(); follow(note, target).catch((error) => warn(error.message)) } }, text)
  const picture = (name) => h('span', { class: 'text-secondary' }, `[imagem: ${name.split('/').at(-1)}]`)
  /** Links entre notas, etiquetas e destaques, no texto que sobrou da marcação comum. */
  const leaf = (text) => {
    const parts = []
    let last = 0
    const all = new RegExp(`(?<wiki>${notas.WIKI.source})|(?<link>${notas.LINK.source})|(?<tag>${notas.TAG.source})|(?<mark>==(?=\\S).+?(?<=\\S)==)|(?<cut>~~(?=\\S).+?(?<=\\S)~~)`, 'gu')
    for (const match of text.matchAll(all)) {
      const { wiki, link, tag, mark, cut } = match.groups
      parts.push(text.slice(last, match.index))
      last = match.index + match[0].length
      if (wiki) {
        const [, image, target, heading = '', shown] = new RegExp(notas.WIKI.source).exec(wiki)
        if (image && /\.\w{2,5}$/.test(target.trim())) parts.push(picture(target.trim()))
        else parts.push(open(target.trim() + heading, shown || (target ? target.trim() + heading.replaceAll('#', ' > ') : heading.replace(/^#/, ''))))
      } else if (link) {
        const [, image, shown, wide, short] = new RegExp(notas.LINK.source).exec(link)
        const target = wide ?? short
        if (image) parts.push(picture(target))
        else if (notas.isAddress(target) && !target.startsWith('#')) parts.push(`${shown} (${target})`)
        else parts.push(open(safely(target), shown || target))
      } else if (tag) parts.push(h('a', { href: '#/notas', onclick: () => { query = tag } }, tag))
      else parts.push(h(mark ? 'mark' : 's', {}, (mark ?? cut).slice(2, -2)))
    }
    parts.push(text.slice(last))
    return parts.filter((part) => part !== '')
  }
  return h('div', { class: 'fala nota' }, ...marcacao(lines.join('\n'), { leaf, item }))
}
const safely = (text) => { try { return decodeURIComponent(text) } catch { return text } }

/** Como no Obsidian, um link para uma nota que não existe cria a nota. */
async function follow(from, target) {
  const [, name, heading] = /^([^#]*)#?(.*)$/s.exec(target)
  const note = name.trim() ? notas.follow(name, from.path) : from
  if (!note) {
    const uid = await notas.create(notas.pathFrom(name))
    toast(`A nota “${notas.nameOf(notas.one(uid).path)}” foi criada.`)
    return go(uid, true)
  }
  if (note.uid !== from.uid) {
    jump = heading
    return go(note.uid)
  }
  toHeading(heading)
}
let jump = ''
function toHeading(name) {
  const wanted = fold(name.split('#').at(-1).trim())
  const found = wanted && [...document.querySelectorAll('.nota h3')].find((item) => fold(item.textContent) === wanted)
  if (found) found.scrollIntoView({ block: 'start' })
}

function renderNote(place, note) {
  const { headings, tags } = notas.about(note)
  const cited = notas.backlinks(note)
  place.append(...[
    h('div', { class: 'acoes mt-0 mb-3' }, button('Editar', () => go(note.uid, true), { kind: 'primary', icon: 'edit' }),
      headings.length > 2 && button('Seções', () => {
        const panel = sheet('Seções', h('div', { class: 'lista' }, headings.map((item) => row({ title: `${STEP.repeat(item.level - 1)}${item.text}`, onclick: () => { panel.close(); toHeading(item.text) } }))))
      }, { icon: 'list' })),
    tags.length > 0 && chips('Etiquetas', tags.map((tag) => [tag, `#${tag}`]), '', (tag) => { query = `#${tag}`; location.hash = '#/notas' }),
    note.text.trim() ? drawNote(note) : h('p', { class: 'vazio' }, 'Esta nota está vazia.'),
    cited.length > 0 && h('h2', { class: 'secao' }, 'Citada em'),
    cited.length > 0 && h('div', { class: 'lista' }, cited.map((hit) => line(hit.note, hit.line))),
  ].filter(Boolean))
  if (jump) {
    const name = jump
    jump = ''
    setTimeout(() => toHeading(name), 60)
  }
}

// Escrever

async function flush() {
  while (draft?.saving) await draft.saving
  if (!draft || draft.text === draft.seen) return
  const mine = draft
  const { uid, text, seen } = mine
  mine.saving = notas.save(uid, text, seen).then((clash) => {
    mine.seen = text
    if (clash) toast('Outro aparelho mudou esta nota. As duas versões ficaram guardadas.')
  }).finally(() => { mine.saving = null })
  await mine.saving
}
document.addEventListener('visibilitychange', () => { if (document.hidden) flush().catch(() => {}) })

function renderEditor(place, note) {
  if (draft?.uid !== note.uid) draft = { uid: note.uid, text: note.text, seen: note.text, saving: null }
  // Nada foi mudado aqui, então vale o que chegou de outro aparelho.
  else if (draft.text === draft.seen) draft.text = draft.seen = note.text
  const state = h('p', { class: 'dica', role: 'status' }, 'Salva sozinha')
  const text = textarea({ value: draft.text, class: 'form-control nota-texto', 'aria-label': 'Texto da nota', placeholder: 'Escreva em Markdown. [[Nome]] liga a outra nota.', autocapitalize: 'sentences' })
  let waiting
  const store = async () => {
    clearTimeout(waiting)
    try {
      await flush()
      state.textContent = 'Salva'
    } catch (error) {
      state.textContent = 'Não foi salva. O texto continua aqui.'
      throw error
    }
  }
  text.addEventListener('input', () => {
    draft.text = text.value
    state.textContent = 'Editando…'
    clearTimeout(waiting)
    waiting = setTimeout(() => store().catch((error) => warn(error.message)), SAVE)
  })
  const insert = (start, end = '') => () => {
    const [from, to] = [text.selectionStart, text.selectionEnd]
    text.setRangeText(`${start}${text.value.slice(from, to)}${end}`, from, to, 'end')
    if (from === to) text.setSelectionRange(from + start.length, from + start.length)
    text.dispatchEvent(new Event('input'))
    text.focus()
  }
  const link = () => {
    const [from, to] = [text.selectionStart, text.selectionEnd]
    const finder = new notas.Links(notas.all().map((item) => item.path))
    const panel = sheet('Ligar a outra nota', longList(notas.all().filter((item) => item.uid !== note.uid), (item) => row({ name: 'note', title: notas.nameOf(item.path), detail: notas.folderOf(item.path), onclick: () => {
      panel.close()
      text.setSelectionRange(from, to)
      const chosen = text.value.slice(from, to)
      text.setRangeText(`[[${finder.shortest(item.path)}${chosen ? `|${chosen}` : ''}]]`, from, to, 'end')
      text.dispatchEvent(new Event('input'))
      text.focus()
    } })))
  }
  place.append(h('div', { class: 'acoes mt-0 mb-2' }, button('Pronto', async () => { await store(); go(note.uid) }, { kind: 'primary', icon: 'check', style: 'flex-basis:90px' }), button('Tarefa', insert('- [ ] '), { icon: 'tasks', style: 'flex-basis:90px' }), button('Link', link, { icon: 'note', style: 'flex-basis:90px' })), state, text)
  return () => {
    clearTimeout(waiting)
    flush().catch((error) => warn(`A nota não foi salva: ${error.message}`))
  }
}

function add(folder = '') {
  if (folder === notas.FOLDER) folder = ''
  const name = input({ value: folder ? `${folder}/` : '', maxlength: 200, required: true, placeholder: 'Ideias/Aplicativo' })
  const save = async () => {
    const uid = await notas.create(notas.pathFrom(name.value))
    panel.close()
    go(uid, true)
  }
  const panel = sheet('Nova nota', h('form', { onsubmit: save }, field('Nome', name, 'Antes da barra vai a pasta.'), h('button', { class: 'btn btn-primary w-100' }, 'Criar')))
}

function menu(note) {
  const panel = sheet(notas.nameOf(note.path), h('div', { class: 'd-grid gap-2' },
    button('Mudar nome ou pasta', () => { panel.close(); rename(notas.one(note.uid) ?? note) }, { icon: 'edit' }),
    button('Apagar', async () => {
      panel.close()
      if (!(await confirm('Apagar esta nota?', `“${notas.nameOf(note.path)}” sai de todos os aparelhos. No computador, ela fica na pasta .trash das notas.`, 'Apagar'))) return
      await flush()
      const now = notas.one(note.uid)
      draft = null
      if (now) await notas.remove(now)
      location.hash = '#/notas'
    }, { kind: 'danger', icon: 'delete' })))
}

function rename(note) {
  const name = input({ value: note.path.slice(0, -3), maxlength: 200, required: true })
  const save = async () => {
    await flush()
    const uid = await notas.rename(notas.one(note.uid), notas.pathFrom(name.value))
    draft = null
    panel.close()
    location.replace(`#/notas/${uid}`)
  }
  const panel = sheet('Mudar nome ou pasta', h('form', { onsubmit: save }, field('Nome', name, 'Os links para ela são corrigidos.'), h('button', { class: 'btn btn-primary w-100' }, 'Salvar')))
}
