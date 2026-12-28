// As Bases: tabelas das notas, guardadas nos arquivos .base do Obsidian. Segue taskfy/core/bases.py: mude nos dois.
// O que esta versão não conhece em um arquivo continua nele ao salvar.
import { parseDocument, stringify } from 'yaml'
import { File, Link, Problem, Scope, cached, condition, isNumber, order, readDate, shown, simple, toText, truthy, typed } from './expressoes.js'
import { Links, WIKI, about, all, create, folderOf, pathFrom, properties as readProperties, remove, save, splitFront } from './notas.js'
import { goodPath, keyOf } from './versoes.js'
import * as dados from './dados.js'

export const KINDS = { table: 'Tabela', cards: 'Cartões', list: 'Lista' }
export const FILE_TITLES = {
  name: 'Nome', basename: 'Nome', path: 'Caminho', folder: 'Pasta', ext: 'Tipo', size: 'Tamanho', ctime: 'Criada', mtime: 'Mudada',
  tags: 'Etiquetas', links: 'Links', backlinks: 'Citada em', embeds: 'Anexos', properties: 'Propriedades',
}
const [MOST_ROWS, DEEPEST] = [1000, 20]
const isMap = (value) => value !== null && typeof value === 'object' && !Array.isArray(value)
const plainCopy = (value) => JSON.parse(JSON.stringify(value))

// Os arquivos

// Os poucos tipos que o Obsidian escreve. Uma data continua texto, e nada é repetido por referência.
const TAGS = [
  { tag: 'tag:yaml.org,2002:null', default: true, test: /^(?:~|null|Null|NULL)?$/, resolve: () => null },
  { tag: 'tag:yaml.org,2002:bool', default: true, test: /^(?:true|True|TRUE|false|False|FALSE)$/, resolve: (text) => /^t/i.test(text) },
  { tag: 'tag:yaml.org,2002:float', default: true, test: /^(?:[-+]?[0-9]+|[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?)$/, resolve: Number },
]

export function readYaml(text) {
  const failed = (line) => new Problem(`O texto da base tem um erro${line ? ` na linha ${line}` : ''}.`)
  let found
  try {
    found = parseDocument(text, { schema: 'failsafe', customTags: (tags) => [...tags, ...TAGS], uniqueKeys: false, logLevel: 'silent' })
  } catch { throw failed() }
  if (found.errors.length) throw failed(found.errors[0].linePos?.[0].line)
  try { return found.toJS({ maxAliasCount: 0 }) } catch { throw failed() }
}

const fronts = new Map()
/** As propriedades de uma nota, com os tipos delas. */
export function propertiesOf(text) {
  const [front] = splitFront(text)
  if (!front) return {}
  if (!fronts.has(front)) {
    if (fronts.size > 4000) fronts.clear()
    let found = null
    try { found = readYaml(front) } catch { /* Fica o que a leitura simples achar. */ }
    if (!isMap(found)) found = Object.fromEntries(Object.entries(readProperties(front)).map(([name, values]) => [name, values.length > 1 ? values : values[0] || null]))
    fronts.set(front, found)
  }
  return typed(fronts.get(front))
}

class Entry extends File {
  constructor(note, shelf) {
    super()
    Object.assign(this, { note, shelf, path: note.path })
  }

  properties() { return (this.own ??= propertiesOf(this.note.text)) }
  get tags() { return about(this.note).tags }
  get links() { return about(this.note).links }

  hasTag(tag) {
    tag = tag.replace(/^#+/, '').toLowerCase()
    return this.tags.some((own) => own.toLowerCase() === tag || own.toLowerCase().startsWith(`${tag}/`))
  }

  hasLink(target) {
    target = target.trim().replace(/^\[\[|\]\]$/g, '').split('|')[0].split('#')[0]
    const place = this.shelf.links.resolve(target, this.path)
    return this.links.some((item) => (place ? this.shelf.links.resolve(item, this.path) === place : item.toLowerCase() === target.toLowerCase()))
  }

  field(name) {
    const base = this.path.split('/').at(-1)
    switch (name) {
      case 'name': return base
      case 'basename': return base.slice(0, -3)
      case 'path': return this.path
      case 'folder': return folderOf(this.path)
      case 'ext': return 'md'
      case 'size': return new TextEncoder().encode(this.note.text).length
      case 'file': return this
      case 'tags': return this.tags.map((tag) => `#${tag}`)
      case 'links': return this.links.map((item) => new Link(item))
      case 'backlinks': return this.shelf.citing(this.path).map((path) => new Link(path))
      case 'embeds': return [...new Set([...this.note.text.matchAll(WIKI)].filter((found) => found[1]).map((found) => found[2].trim()))].filter(Boolean).map((item) => new Link(item))
      case 'properties': return this.properties()
      case 'ctime': case 'mtime': {
        const moment = new Date(this.note[name === 'ctime' ? 'created_at' : 'updated_at'])
        moment.setMilliseconds(0)
        return Number.isNaN(moment.getTime()) ? null : moment
      }
      default: throw new Problem(`“file.${name}” não existe.`)
    }
  }
}

/** Todas as notas, prontas para as perguntas de uma base. */
export class Shelf {
  constructor(notes = all()) {
    this.links = new Links(notes.map((note) => note.path))
    this.entries = new Map(notes.map((note) => [note.path, new Entry(note, this)]))
  }

  citing(path) {
    if (!this.cited) {
      this.cited = new Map()
      for (const entry of this.entries.values()) {
        for (const place of new Set(entry.links.map((item) => this.links.resolve(item, entry.path)))) {
          if (place && place !== entry.path) this.cited.set(place, [...(this.cited.get(place) ?? []), entry.path])
        }
      }
    }
    return this.cited.get(path) ?? []
  }

  find(name) { return this.entries.get(this.links.resolve(name)) ?? null }

  /** As propriedades que as notas têm, as mais usadas primeiro. */
  names() {
    const count = new Map()
    for (const entry of this.entries.values()) for (const name of Object.keys(entry.properties())) count.set(name, (count.get(name) ?? 0) + 1)
    const [low, compare] = [(name) => name.toLowerCase(), (a, b) => (a > b) - (a < b)]
    return [...count.keys()].sort((a, b) => count.get(b) - count.get(a) || compare(low(a), low(b)))
  }
}

// Uma base

/** A mesma propriedade tem o mesmo nome com ou sem `note.`. */
export function bare(prop) {
  const name = prop.replace(/^note\./, '')
  return /^(file|formula)\./.test(name) ? prop : name
}
const split = (prop) => {
  const at = prop.indexOf('.')
  return at < 0 ? [prop, ''] : [prop.slice(0, at), prop.slice(at + 1)]
}
const put = (view, name, value) => { if (value === null) delete view[name]; else view[name] = value }

/** O que não tem valor vai para o fim, em qualquer direção. */
function sorted(items, way) {
  const none = ([value]) => value === null || value === undefined || value === '' || (Array.isArray(value) && !value.length)
  const sign = way === 'DESC' ? -1 : 1
  return [...items.filter((item) => !none(item)).sort(([one], [other]) => order(one, other) * sign), ...items.filter(none)].map(([, item]) => item)
}

function valueOf(scope, prop) {
  const [head, tail] = split(prop)
  if (head === 'file' && tail) return scope.file.field(tail === 'name' ? 'basename' : tail)
  if (head === 'formula' && tail) return scope.formula(tail)
  return scope.prop(prop)
}

function passes(filters, scope, depth = 0) {
  if (filters === null || filters === undefined || filters === '') return true
  if (typeof filters === 'string') return truthy(scope.calculate(cached(filters)))
  if (typeof filters === 'boolean') return filters
  if (depth > DEEPEST) throw new Problem('Os filtros da base têm grupos demais, um dentro do outro.')
  if (isMap(filters) && Object.keys(filters).length === 1) {
    const [[mode, found]] = Object.entries(filters)
    const items = Array.isArray(found) ? found : [found]
    if (mode === 'and') return items.every((item) => passes(item, scope, depth + 1))
    if (mode === 'or') return !items.length || items.some((item) => passes(item, scope, depth + 1))
    if (mode === 'not') return !items.some((item) => item && passes(item, scope, depth + 1))
  }
  throw new Problem('Cada grupo de filtros precisa ser and, or ou not.')
}

export class Base {
  constructor(text) {
    this.data = text.trim() ? readYaml(text) : {}
    if (!isMap(this.data)) throw new Problem('Isto não é uma base: faltam as partes dela, como views.')
    const { views } = this.data
    if (views !== null && views !== undefined && !(Array.isArray(views) && views.every(isMap))) throw new Problem('A parte views da base precisa ser uma lista.')
    if (!views?.length) this.data.views = [{ type: 'table', name: 'Tabela', order: ['file.name'] }]
  }

  get views() { return this.data.views }
  names() { return this.views.map((view, index) => toText(view.name) || `Visão ${index + 1}`) }
  text() { return stringify(this.data, { lineWidth: 0, version: '1.1', schema: 'yaml-1.1' }) }
  get formulas() { return isMap(this.data.formulas) ? Object.fromEntries(Object.entries(this.data.formulas).map(([name, text]) => [name, toText(text)])) : {} }

  columns(index) {
    const { order: columns } = this.views[index]
    return Array.isArray(columns) && columns.length ? columns.filter((item) => typeof item === 'string').map(bare) : ['file.name']
  }

  title(prop) {
    const known = this.data.properties
    for (const name of isMap(known) ? [prop, `note.${prop}`] : []) {
      const title = Object.hasOwn(known, name) && isMap(known[name]) && toText(known[name].displayName)
      if (title) return title
    }
    const [head, tail] = split(prop)
    return head === 'file' && tail ? FILE_TITLES[tail] ?? tail : head === 'formula' && tail ? tail : prop
  }

  sorting(index) {
    const found = this.views[index].sort
    return (Array.isArray(found) ? found : []).filter((item) => isMap(item) && item.property && ['ASC', 'DESC'].includes(item.direction)).map((item) => [bare(String(item.property)), item.direction])
  }

  grouping(index) {
    const found = this.views[index].groupBy
    return bare(toText(isMap(found) ? found.property : found))
  }

  // Mudar

  /** Um toque no título: para cima, para baixo, e como era. */
  sortBy(index, prop) {
    const [now] = this.sorting(index)
    const way = { ASC: 'DESC', DESC: '' }[now?.[0] === prop ? now[1] : ''] ?? 'ASC'
    put(this.views[index], 'sort', way ? [{ property: prop, direction: way }] : null)
  }

  groupBy(index, prop) {
    if (prop === this.grouping(index)) return
    delete this.views[index].groupOrder
    put(this.views[index], 'groupBy', prop ? { property: prop, direction: 'ASC' } : null)
  }

  show(index, columns) { this.views[index].order = columns.length ? columns : ['file.name'] }

  addView(name, kind, like) {
    const { type: _type, name: _name, ...rest } = like === undefined ? { order: ['file.name'] } : plainCopy(this.views[like])
    return this.views.push({ type: kind, name, ...rest }) - 1
  }

  /** Os filtros de uma visão como um formulário os mostra, ou null quando são mais do que isso. */
  filterForm(index) {
    let found = this.views[index].filters
    if (!found) return ['and', []]
    if (typeof found === 'string') found = { and: [found] }
    if (!isMap(found) || Object.keys(found).length !== 1) return null
    const [[mode, items]] = Object.entries(found)
    if (!['and', 'or'].includes(mode) || !Array.isArray(items) || !items.every((item) => typeof item === 'string')) return null
    const lines = items.map(simple)
    return lines.every(Boolean) ? [mode, lines] : null
  }

  setFilters(index, mode, lines) { put(this.views[index], 'filters', lines.length ? { [mode]: lines.map((line) => condition(...line)) } : null) }

  /** As notas de uma visão. Um erro nos filtros interrompe, porque apareceriam as notas erradas. */
  table(index, shelf = new Shelf(), now = new Date(), here = null) {
    const view = this.views[index]
    const { formulas } = this
    const [columns, group, kind] = [this.columns(index), this.grouping(index), toText(view.type)]
    const table = { kind: Object.hasOwn(KINDS, kind) ? kind : 'table', columns: columns.map((prop) => [prop, this.title(prop)]), groups: [], total: 0, problem: '' }
    const value = (scope, prop) => {
      try { return valueOf(scope, prop) } catch (error) {
        if (!(error instanceof Problem)) throw error
        table.problem ||= `${this.title(prop)}: ${error.message}`
        return null
      }
    }
    let found = []
    for (const entry of shelf.entries.values()) {
      const scope = new Scope(entry, formulas, now, here, (name) => shelf.find(name))
      if (passes(this.data.filters, scope) && passes(view.filters, scope)) found.push([entry, scope])
    }
    const places = new Map(found.map(([entry]) => [entry, entry.path.toLowerCase()]))
    found.sort(([a], [b]) => (places.get(a) < places.get(b) ? -1 : 1))
    for (const [prop, way] of this.sorting(index).reverse()) found = sorted(found.map((item) => [value(item[1], prop), item]), way)
    table.total = found.length
    found = found.slice(0, Math.min(MOST_ROWS, isNumber(view.limit) && view.limit > 0 ? Math.trunc(view.limit) : MOST_ROWS))
    const groups = new Map()
    for (const [entry, scope] of found) {
      const key = group ? value(scope, group) : null
      if (!groups.has(shown(key))) groups.set(shown(key), [key, []])
      const values = columns.map((prop) => value(scope, prop))
      groups.get(shown(key))[1].push({ note: entry.note, path: entry.path, values, texts: values.map(shown) })
    }
    if (!group) table.groups = [['', groups.get('')?.[1] ?? []]]
    else {
      const names = Array.isArray(view.groupOrder) && view.groupOrder.length
        ? [...new Set(view.groupOrder.map((item) => shown(typed(item))))].filter((name) => groups.has(name))
        : sorted([...groups].map(([name, [key]]) => [key, name]), isMap(view.groupBy) ? toText(view.groupBy.direction) : '')
      table.groups = names.map((name) => [name || 'Sem valor', groups.get(name)[1]])
    }
    return table
  }
}

/** Uma tabela pequena para a IA, que paga por cada palavra. */
export function asText(table, most) {
  const lines = [table.columns.map(([, title]) => title).join(' | ')]
  let left = most
  for (const [name, rows] of table.groups) {
    if (left <= 0) break
    if (name) lines.push(`[${name}]`)
    for (const row of rows.slice(0, left)) lines.push(row.texts.map((text) => [...text.trim().split(/\s+/).join(' ')].slice(0, 120).join('')).join(' | '))
    left -= rows.length
  }
  const count = Math.min(most, table.groups.reduce((sum, [, rows]) => sum + rows.length, 0))
  lines.push(count < table.total ? `(${count} de ${table.total} notas)` : `(${table.total} nota${table.total === 1 ? '' : 's'})`)
  if (table.problem) lines.push(`Aviso: ${table.problem}`)
  return lines.join('\n')
}

// Mudar uma propriedade de uma nota

const KEY = /^("(?:[^"\\]|\\.)*"|'[^']*'|[^\s:#"'-][^:\n]*):(?:\s|$)/
const SAFE = /^\p{L}[\p{L}\p{N}_ ]*(?<! )$/u
const WORDS = ['true', 'false', 'null', 'yes', 'no', 'on', 'off', 'y', 'n']
const isSafe = (text) => SAFE.test(text) && !WORDS.includes(text.toLowerCase())

function written(value) {
  value = value.trim().split(/\s+/).join(' ')
  const day = /^\d{4}-\d\d-\d\d(?:T\d\d:\d\d(?::\d\d)?)?$/.test(value) && readDate(value)
  return /^-?(?:0|[1-9]\d{0,14})(?:\.\d+)?$/.test(value) || day || ['true', 'false'].includes(value) || isSafe(value) ? value : JSON.stringify(value)
}

/** A nota com outro valor em uma propriedade. As outras linhas ficam como estão escritas. */
export function setProperty(text, name, value) {
  text = text.replaceAll('\r\n', '\n')
  let [front, body] = splitFront(text)
  if (text.startsWith('---\n---\n')) body = text.slice(8)
  const old = propertiesOf(text)
  const key = Object.keys(old).find((item) => item.toLowerCase() === name.toLowerCase()) ?? name
  const before = Object.hasOwn(old, key) ? old[key] : null
  if (before !== null && Object.getPrototypeOf(before) === Object.prototype) throw new Problem('Esta propriedade tem partes dentro dela. Mude na nota.')
  const title = isSafe(key) ? key : JSON.stringify(key)
  const fresh = Array.isArray(before) ? [`${title}:`, ...value.split(',').map((part) => part.trim()).filter(Boolean).map((part) => `  - ${written(part)}`)]
    : [value.trim() ? `${title}: ${written(value)}` : `${title}:`]
  const lines = front ? front.split('\n') : []
  const result = []
  let done = false
  for (let at = 0; at < lines.length; at += 1) {
    const found = !done && KEY.exec(lines[at])
    if (!found || toText(readYaml(found[1])) !== key) {
      result.push(lines[at])
      continue
    }
    result.push(...fresh)
    done = true
    while (at + 1 < lines.length && (!lines[at + 1].trim() || ' \t-'.includes(lines[at + 1][0]))) at += 1
  }
  const changed = ['---', ...result, ...(done ? [] : fresh), '---', body].join('\n')
  const now = propertiesOf(changed)
  const others = (values) => JSON.stringify(Object.entries(values).filter(([item]) => item !== key))
  if (others(now) !== others(old) || !Object.hasOwn(now, key)) throw new Problem('Não consegui mudar só esta propriedade. Mude na nota.')
  return changed
}

// As bases deste celular

const usable = (item) => item && !item.deleted_at && goodPath(item.path) && item.path.endsWith('.base') && typeof item.text === 'string'
export const nameOf = (path) => path.split('/').at(-1).slice(0, -5)
export const bases = () => dados.list('note').filter(usable).sort((a, b) => (keyOf(a.path) < keyOf(b.path) ? -1 : 1))
export const one = (uid) => { const found = dados.find(uid); return usable(found) ? found : null }
export const find = (name) => {
  const wanted = keyOf(name.trim().replace(/\.base$/i, ''))
  const list = bases()
  return list.find((item) => keyOf(item.path.slice(0, -5)) === wanted) ?? list.find((item) => keyOf(nameOf(item.path)) === wanted) ?? null
}
/** O caminho que a pessoa escreveu, como Leituras/Livros. */
const baseFrom = (text) => pathFrom(text.trim().replace(/\.base$/i, '')).replace(/\.md$/, '.base')

/** Uma base nova, com as notas de uma pasta ou etiqueta e as propriedades que elas mais usam. */
export function starting(kind, value, shelf = new Shelf()) {
  const base = new Base('')
  if (kind && value.trim()) base.setFilters(0, 'and', [['', kind, value.trim().replace(/^#+/, '')]])
  const chosen = new Shelf(base.table(0, shelf).groups[0][1].map((row) => row.note))
  base.show(0, ['file.name', ...chosen.names().filter((name) => !['tags', 'tag', 'aliases', 'cssclasses'].includes(name.toLowerCase())).slice(0, 4)])
  return base
}
export const add = (name, base = new Base('')) => create(baseFrom(name), base.text())
/** Salva a base. `item` é como ela estava ao ser aberta: se outro aparelho a mudou, as duas versões ficam. */
export async function store(item, text) {
  new Base(text) // Um texto errado não é salvo.
  return save(item.uid, text, item.text)
}
export async function write(name, text, mode) {
  if (mode === 'acrescentar') throw new Error('Uma base não é completada. Mande o texto inteiro, com substituir.')
  new Base(text)
  const path = baseFrom(name)
  const old = bases().find((item) => keyOf(item.path) === keyOf(path))
  if (old && mode !== 'substituir') throw new Error(`A base ${path} já existe. Use substituir.`)
  if (old) await save(old.uid, text)
  else await create(path, text)
  return path
}
export async function rename(item, name) {
  const path = baseFrom(name)
  if (path === item.path) return item.uid
  if (keyOf(path) === keyOf(item.path)) throw new Error('Mude mais do que as maiúsculas.')
  const uid = await create(path, item.text)
  await remove(item)
  return uid
}
export const discard = (item) => remove(item)

/** Um valor como setProperty o recebe de volta. */
export function editable(value) {
  if (Array.isArray(value)) return value.map(editable).join(', ')
  if (value instanceof Link) return `[[${value.target}${value.shown ? `|${value.shown}` : ''}]]`
  return value instanceof Date ? toText(value).replace(' ', 'T') : toText(value)
}
/** Muda uma propriedade de uma nota, pela tabela. */
export const change = (note, prop, value) => save(note.uid, setProperty(note.text, prop, value), note.text)
