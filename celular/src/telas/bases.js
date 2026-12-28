// As Bases: tabelas das notas, com filtros, ordem e grupos. As contas ficam em ../bases.js.
import * as bases from '../bases.js'
import { byName } from '../ordem.js'
import { button, card, chips, confirm, count, empty, field, h, icon, iconButton, input, row, select, sheet, textarea, toast, warn } from '../tela.js'

const SPECIAL = [['!tag', 'Etiqueta'], ['!folder', 'Pasta'], ['!link', 'Tem link para']]
const TESTS = [['==', 'é'], ['!=', 'não é'], ['has', 'contém'], ['lacks', 'não contém'], ['>', 'maior que'], ['<', 'menor que'], ['>=', 'a partir de'], ['<=', 'até'], ['filled', 'tem valor'], ['empty', 'está vazio']]
const FILE_COLUMNS = ['name', 'folder', 'tags', 'mtime', 'ctime', 'links', 'backlinks', 'size']

export const tab = 'estudar'
export const parent = (uid) => (uid ? 'bases' : 'notas')
export const title = (uid) => (bases.one(uid) ? bases.nameOf(bases.one(uid).path) : 'Bases')
export const actions = (uid, view = '0') => {
  const item = bases.one(uid)
  return item ? iconButton('Opções da base', 'more', () => menu(item, Number(view) || 0)) : iconButton('Nova base', 'plus', create)
}
const go = (uid, view = 0) => { location.hash = `#/bases/${uid}/${view}` }

export function render(place, uid, view = '0') {
  if (!uid) return renderAll(place)
  const item = bases.one(uid)
  if (!item) return void place.append(empty('table', 'Esta base não existe mais', 'Ela foi apagada ou mudou de nome.', button('Ver as bases', () => { location.hash = '#/bases' })))
  try {
    const base = new bases.Base(item.text)
    renderBase(place, item, base, base.views[Number(view)] ? Number(view) : 0)
  } catch (error) {
    place.replaceChildren(empty('table', 'Esta base não abriu', error.message, button('Editar como texto', () => editText(item), { icon: 'edit' })))
  }
}

function renderAll(place) {
  const list = bases.bases().sort((a, b) => byName(a.path, b.path))
  place.append(list.length
    ? h('div', { class: 'lista' }, list.map((item) => row({ name: 'table', title: bases.nameOf(item.path), detail: item.path.split('/').slice(0, -1).join('/'), end: icon('right', 20), onclick: () => go(item.uid) })))
    : empty('table', 'Suas notas em tabela', 'Uma base junta as notas de uma pasta ou de uma etiqueta e mostra as propriedades delas em colunas. São os mesmos arquivos .base do Obsidian.', button('Nova base', create, { kind: 'primary', icon: 'plus' })))
}

/** Muda a base e a salva. A tela é desenhada de novo quando os dados mudam. */
async function keep(item, base, change) {
  change()
  if (await bases.store(item, base.text())) toast('Outro aparelho mudou esta base. As duas versões ficaram guardadas.')
}
const safely = (work) => () => Promise.resolve().then(work).catch((error) => warn(error.message))

function renderBase(place, item, base, index) {
  const shelf = new bases.Shelf()
  const names = base.names()
  const table = base.table(index, shelf)
  const rows = table.groups.flatMap(([, found]) => found)
  const open = (found) => { location.hash = `#/notas/${found.note.uid}` }
  place.append(...[
    names.length > 1 && chips('Visões', names.map((name, number) => [String(number), name]), String(index), (number) => { if (number) go(item.uid, number) }),
    h('div', { class: 'acoes mt-0 mb-2' }, button('Filtros', () => editFilters(item, base, index, shelf), { icon: 'search' }), button('Colunas', () => editColumns(item, base, index, shelf), { icon: 'table' })),
    h('p', { class: 'dica' }, `${rows.length < table.total ? `${rows.length} de ${count(table.total, 'nota', 'notas')}` : count(table.total, 'nota', 'notas')}. ${table.kind === 'table' ? 'Toque no nome para abrir, em um valor para mudar e no título para ordenar.' : ''}`),
    table.problem && h('p', { class: 'dica', role: 'alert' }, `Uma coluna não pôde ser calculada. ${table.problem}`),
    !rows.length && h('p', { class: 'vazio' }, 'Nenhuma nota passa nos filtros desta visão.'),
  ].filter(Boolean))
  if (!rows.length) return
  if (table.kind !== 'table') {
    for (const [name, found] of table.groups) {
      if (name) place.append(h('h2', { class: 'secao' }, `${name} (${found.length})`))
      place.append(table.kind === 'list'
        ? h('div', { class: 'lista' }, found.map((one) => row({ name: 'note', title: one.texts[0] || one.path.slice(0, -3), detail: one.texts.slice(1).filter(Boolean).join(' · '), onclick: () => open(one) })))
        : h('div', { class: 'base-cartoes' }, found.map((one) => h('button', { type: 'button', class: 'cartao base-cartao', onclick: () => open(one) }, h('strong', {}, one.texts[0] || one.path.slice(0, -3)),
          one.texts.slice(1).map((text, at) => text && h('span', {}, `${table.columns[at + 1][1]}: ${text}`)).filter(Boolean)))))
    }
    return
  }
  const ways = Object.fromEntries(base.sorting(index).slice(0, 1))
  const cell = (one, at) => {
    const [prop, name] = table.columns[at]
    const text = one.texts[at]
    if (prop.startsWith('file.')) return h('td', {}, h('button', { type: 'button', class: 'base-celula base-nota', onclick: () => open(one) }, text || '–'))
    if (prop.startsWith('formula.')) return h('td', {}, h('span', { class: 'base-celula' }, text))
    return h('td', {}, h('button', { type: 'button', class: 'base-celula', 'aria-label': `${name}: ${text || 'vazio'}. Mudar`, onclick: () => editValue(one, prop, name, one.values[at]) }, text || '\u00a0'))
  }
  place.append(h('div', { class: 'tabela base-tabela' }, h('table', {},
    h('thead', {}, h('tr', {}, table.columns.map(([prop, name]) => h('th', { scope: 'col', 'aria-sort': { ASC: 'ascending', DESC: 'descending' }[ways[prop]] ?? 'none' },
      h('button', { type: 'button', class: 'base-celula', onclick: safely(() => keep(item, base, () => base.sortBy(index, prop))) }, `${name}${{ ASC: ' ↑', DESC: ' ↓' }[ways[prop]] ?? ''}`))))),
    h('tbody', {}, table.groups.flatMap(([name, found]) => [
      ...(name ? [h('tr', {}, h('th', { colspan: table.columns.length, scope: 'rowgroup' }, `${name} (${found.length})`))] : []),
      ...found.map((one) => h('tr', {}, table.columns.map((_, at) => cell(one, at)))),
    ])))))
}

/** Uma folha com um formulário. Ela fecha quando `save` aceita. */
function form(title, action, save, ...content) {
  const panel = sheet(title, h('form', { onsubmit: async () => { await save(); panel.close() } }, ...content, h('button', { class: 'btn btn-primary w-100' }, action)))
  return panel
}

function editValue(one, prop, name, value) {
  const box = typeof value === 'boolean' ? select([['true', 'Sim'], ['false', 'Não']], String(value)) : input({ value: bases.editable(value), maxlength: 2000 })
  const hint = Array.isArray(value) ? 'Separe com vírgulas.' : 'Vazio tira o valor. Data: 2027-01-31.'
  form(one.path.split('/').at(-1).slice(0, -3), 'Salvar', () => bases.change(one.note, prop, box.value), field(name, box, typeof value === 'boolean' ? '' : hint))
}

function create() {
  const [name, kind, value] = [input({ maxlength: 200, required: true, placeholder: 'Livros' }), select([['', 'Todas'], ['folder', 'As de uma pasta'], ['tag', 'As que têm uma etiqueta']], ''), input({ maxlength: 200 })]
  form('Nova base', 'Criar', async () => go(await bases.add(name.value, bases.starting(kind.value, value.value))), field('Nome', name), field('Quais notas', kind), field('Pasta ou etiqueta', value, 'Deixe vazio para todas.'))
}

const known = (base, index, shelf) => [...new Set([...FILE_COLUMNS.map((name) => `file.${name}`), ...shelf.names(), ...Object.keys(base.formulas).map((name) => `formula.${name}`), ...base.columns(index)])]

function editColumns(item, base, index, shelf) {
  let chosen = base.columns(index)
  const list = h('div', { class: 'lista mb-3' })
  const draw = () => list.replaceChildren(...[...chosen, ...known(base, index, shelf).filter((prop) => !chosen.includes(prop))].map((prop) => {
    const at = chosen.indexOf(prop)
    const box = h('input', { type: 'checkbox', class: 'form-check-input', checked: at >= 0 })
    box.addEventListener('change', () => {
      chosen = box.checked ? [...chosen, prop] : chosen.filter((other) => other !== prop)
      draw()
    })
    const up = at > 0 && iconButton(`Subir ${base.title(prop)}`, 'up', () => {
      chosen.splice(at - 1, 2, prop, chosen[at - 1])
      draw()
    })
    return h('div', { class: 'base-coluna' }, h('label', {}, box, h('span', {}, base.title(prop))), up || '')
  }))
  draw()
  form('Colunas', 'Salvar', () => keep(item, base, () => base.show(index, chosen)), list)
}

function editFilters(item, base, index, shelf) {
  const found = base.filterForm(index)
  if (!found) {
    toast('Este filtro é mais complexo do que o formulário mostra. Mude no texto.')
    return editText(item)
  }
  const mode = select([['and', 'Todas as condições'], ['or', 'Qualquer uma das condições']], found[0])
  const names = [...SPECIAL, ...known(base, index, shelf).map((prop) => [prop, base.title(prop)])]
  const list = h('div', {})
  const lines = []
  const add = (prop = '', test = 'tag', value = '') => {
    const key = prop ? bases.bare(prop) : `!${test}`
    const name = select(names.some(([other]) => other === key) ? names : [...names, [key, prop]], key)
    const [how, text] = [select(TESTS, prop ? test : '=='), input({ value, maxlength: 500, placeholder: 'Valor', 'aria-label': 'Valor' })]
    name.setAttribute('aria-label', 'Propriedade')
    how.setAttribute('aria-label', 'Condição')
    const line = { name, how, text }
    const fit = () => {
      const special = name.value.startsWith('!')
      how.hidden = special
      text.hidden = !special && ['filled', 'empty'].includes(how.value)
    }
    name.addEventListener('change', fit)
    how.addEventListener('change', fit)
    fit()
    line.place = card(h('div', { class: 'base-filtro' }, name, how, text, button('Tirar', () => {
      lines.splice(lines.indexOf(line), 1)
      line.place.remove()
    }, { icon: 'close' })))
    lines.push(line)
    list.append(line.place)
  }
  for (const line of found[1].length ? found[1] : [[]]) add(...line)
  const save = () => keep(item, base, () => base.setFilters(index, mode.value, lines.flatMap(({ name, how, text }) => {
    const value = text.value.trim()
    if (name.value.startsWith('!')) return value ? [['', name.value.slice(1), name.value === '!tag' ? value.replace(/^#+/, '') : value]] : []
    return value || ['filled', 'empty'].includes(how.value) ? [[name.value, how.value, value]] : []
  })))
  form('Filtros', 'Salvar', save, base.data.filters ? h('p', { class: 'dica' }, 'O filtro da base inteira continua valendo também.') : '', field('Mostrar as notas que passam em', mode), list,
    h('div', { class: 'mb-3' }, button('Condição', () => add(), { icon: 'plus' })))
}

function editView(item, index, fresh) {
  const base = new bases.Base(item.text)
  const view = fresh ? {} : base.views[index]
  const known_ = [['', 'Sem grupos'], ...known(base, index, new bases.Shelf()).map((prop) => [prop, base.title(prop)])]
  const drawn = Object.hasOwn(bases.KINDS, view.type ?? '')
  const name = input({ value: fresh ? '' : base.names()[index], maxlength: 80, required: true })
  const kind = select(Object.entries(bases.KINDS), fresh ? 'cards' : drawn ? view.type : 'table')
  const group = select(known_, fresh ? '' : base.grouping(index))
  const limit = input({ type: 'number', min: 0, max: 1000, inputmode: 'numeric', value: view.limit > 0 ? view.limit : '' })
  const save = async () => {
    if (!name.value.trim()) throw new Error('Escreva o nome da visão.')
    const place = fresh ? base.addView(name.value.trim(), kind.value, index) : index
    await keep(item, base, () => {
      const now = base.views[place]
      now.name = name.value.trim()
      // Uma visão de um tipo que só o Obsidian desenha continua dele, a não ser que outro seja escolhido.
      if (kind.value !== 'table' || drawn) now.type = kind.value
      base.groupBy(place, group.value)
      delete now.limit
      if (Number(limit.value) > 0) now.limit = Math.trunc(Number(limit.value))
    })
    go(item.uid, place)
  }
  form(fresh ? 'Nova visão' : 'Mudar esta visão', 'Salvar', save, field('Nome', name), field('Mostrar como', kind), field('Agrupar por', group), field('Até quantas notas', limit, 'Vazio mostra todas.'))
}

function editText(item) {
  const text = textarea({ value: item.text, class: 'form-control nota-texto', rows: 14, spellcheck: false, autocapitalize: 'off' })
  form('Editar como texto', 'Salvar', () => bases.store(item, text.value), field('Texto', text))
}

function menu(item, index) {
  let base = null
  try { base = new bases.Base(item.text) } catch { /* Só o texto pode ser mudado. */ }
  if (!base?.views[index]) index = 0
  const then = (work) => () => { panel.close(); return work() }
  const name = () => {
    const box = input({ value: item.path.slice(0, -5), maxlength: 200, required: true })
    form('Mudar nome da base', 'Salvar', async () => go(await bases.rename(item, box.value), index), field('Nome', box))
  }
  const panel = sheet(bases.nameOf(item.path), h('div', { class: 'd-grid gap-2' }, ...[
    base && button('Nova visão', then(() => editView(item, index, true)), { icon: 'plus' }),
    base && button('Mudar esta visão', then(() => editView(item, index, false)), { icon: 'edit' }),
    base?.views.length > 1 && button('Apagar esta visão', then(async () => {
      if (!(await confirm('Apagar esta visão?', `“${base.names()[index]}” sai da base. As notas não mudam.`, 'Apagar'))) return
      await keep(item, base, () => base.views.splice(index, 1))
      go(item.uid)
    }), { icon: 'close' }),
    button('Mudar nome da base', then(name), { icon: 'edit' }),
    button('Editar como texto', then(() => editText(item)), { icon: 'note' }),
    button('Apagar a base', then(async () => {
      if (!(await confirm('Apagar esta base?', `“${bases.nameOf(item.path)}” sai de todos os aparelhos. As notas dela não mudam.`, 'Apagar'))) return
      await bases.discard(item)
      location.hash = '#/bases'
    }), { kind: 'danger', icon: 'delete' }),
  ].filter(Boolean)))
}
