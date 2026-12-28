// As expressões dos filtros e das fórmulas de uma Base. Segue taskfy/core/base_language.py: mude nos dois.
import { fold } from './adicionar.js'

const [LONGEST, DEEPEST, STEPS, LONGEST_TEXT] = [5000, 60, 50_000, 100_000]
const TOKEN = /\s*(?:(?<number>\d+(?:\.\d+)?)|(?<text>"(?:[^"\\]|\\[^])*"|'(?:[^'\\]|\\[^])*')|(?<name>[\p{L}_][\p{L}\p{N}_]*)|(?<mark>&&|\|\||==|!=|>=|<=|[-+*/%()<>!.,[\]]))/uy
const BINARY = { '||': 1, '&&': 2, '==': 3, '!=': 3, '<': 4, '>': 4, '<=': 4, '>=': 4, '+': 5, '-': 5, '*': 6, '/': 6, '%': 6 }
const ISO = /^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d)(?:\.\d+)?)?)?/
const WIKI = /^!?\[\[([^[\]|\n]+)(?:\|([^[\]\n]*))?\]\]$/
const PERIOD = /\s*([+-]?\d+(?:\.\d+)?)\s*([A-Za-z]+)/y
const [MINUTE, HOUR, DAY] = [60_000, 3_600_000, 86_400_000]
const units = (pairs) => Object.fromEntries(pairs.flatMap(([names, size]) => names.split(' ').map((name) => [name, size])))
const UNITS = units([['s second seconds', 1000], ['m minute minutes', MINUTE], ['h hour hours', HOUR], ['d day days', DAY], ['w week weeks', 7 * DAY]])
const MONTHS = units([['M month months', 1], ['y year years', 12]])
const MONTH_NAMES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro']
const DAY_NAMES = ['domingo', 'segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado']

/** Uma expressão que não dá para ler ou calcular. */
export class Problem extends Error {}
export class Period { constructor(milliseconds, months = 0) { Object.assign(this, { milliseconds, months }) } }
export class Link {
  constructor(target, shown = '') { Object.assign(this, { target, shown }) }
  name() { return this.shown || this.target.split('#')[0].split('/').at(-1).replace(/\.md$/i, '') }
}
/** O que as expressões podem perguntar de um arquivo: path, field, hasTag, hasLink e properties. As respostas ficam em bases.js. */
export class File {}

// Ler

export function read(text) {
  if (text.length > LONGEST) throw new Problem('A expressão é longa demais.')
  const tokens = []
  let at = 0
  while (text.slice(at).trim()) {
    TOKEN.lastIndex = at
    const found = TOKEN.exec(text)
    if (!found) throw new Problem(`Não entendi “${[...text.slice(at).trim()][0]}” em “${text.trim().slice(0, 80)}”.`)
    tokens.push(Object.entries(found.groups).find(([, value]) => value !== undefined))
    at = TOKEN.lastIndex
  }
  if (!tokens.length) throw new Problem('Escreva a expressão.')
  return new Reader(tokens, text.trim().slice(0, 80)).all()
}

class Reader {
  constructor(tokens, text) { Object.assign(this, { tokens, text, at: 0, depth: 0 }) }

  all() {
    const tree = this.binary(1)
    if (this.at < this.tokens.length) throw new Problem(`Não entendi “${this.tokens[this.at][1]}” em “${this.text}”.`)
    return tree
  }

  nextIs(...marks) { return this.tokens[this.at]?.[0] === 'mark' && marks.includes(this.tokens[this.at][1]) }

  take(mark) {
    if (!this.nextIs(mark)) throw new Problem(`Falta “${mark}” em “${this.text}”.`)
    this.at += 1
  }

  binary(level) {
    this.depth += 1
    if (this.depth > DEEPEST) throw new Problem('A expressão tem parênteses demais.')
    let left = this.unary()
    while (this.tokens[this.at]?.[0] === 'mark' && (BINARY[this.tokens[this.at][1]] ?? 0) >= level) {
      const mark = this.tokens[this.at][1]
      this.at += 1
      left = ['binary', mark, left, this.binary(BINARY[mark] + 1)]
    }
    this.depth -= 1
    return left
  }

  unary() {
    if (!this.nextIs('!', '-')) return this.after(this.first())
    const mark = this.tokens[this.at][1]
    this.at += 1
    this.depth += 1
    if (this.depth > DEEPEST) throw new Problem('A expressão tem sinais demais.')
    const inside = this.unary()
    this.depth -= 1
    return ['unary', mark, inside]
  }

  first() {
    if (this.at >= this.tokens.length) throw new Problem(`Falta alguma coisa no fim de “${this.text}”.`)
    const [kind, text] = this.tokens[this.at]
    this.at += 1
    if (kind === 'number') return ['value', Number(text)]
    if (kind === 'text') return ['value', text.slice(1, -1).replace(/\\([^])/g, (_, sign) => ({ n: '\n', t: '\t' })[sign] ?? sign)]
    if (kind === 'name') {
      if (['true', 'false', 'null'].includes(text)) return ['value', { true: true, false: false, null: null }[text]]
      return this.nextIs('(') ? ['call', text, this.inside(')')] : ['name', text]
    }
    if (text === '(') {
      const tree = this.binary(1)
      this.take(')')
      return tree
    }
    if (text === '[') {
      this.at -= 1
      return ['list', this.inside(']')]
    }
    if (text === '/') throw new Problem('Expressões regulares (entre barras) ainda não funcionam no Taskfy.')
    throw new Problem(`Não entendi “${text}” em “${this.text}”.`)
  }

  inside(end) {
    this.at += 1
    const items = []
    while (!this.nextIs(end)) {
      items.push(this.binary(1))
      if (!this.nextIs(end)) this.take(',')
    }
    this.at += 1
    return items
  }

  after(tree) {
    while (this.nextIs('.', '[')) {
      if (this.nextIs('[')) {
        this.at += 1
        tree = ['item', tree, this.binary(1)]
        this.take(']')
        continue
      }
      this.at += 1
      if (this.tokens[this.at]?.[0] !== 'name') throw new Problem(`Falta um nome depois do ponto em “${this.text}”.`)
      const name = this.tokens[this.at][1]
      this.at += 1
      tree = this.nextIs('(') ? ['method', tree, name, this.inside(')')] : ['field', tree, name]
    }
    return tree
  }
}

// Valores

const isText = (value) => typeof value === 'string'
export const isNumber = (value) => typeof value === 'number'
const isDate = (value) => value instanceof Date
const isMap = (value) => value !== null && typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype
const two = (value) => String(value).padStart(2, '0')

export function readDate(text) {
  const found = ISO.exec(text.trim())
  if (!found) return null
  const [year, month, day, hour, minute, second] = found.slice(1).map((part) => Number(part ?? 0))
  const moment = new Date(2000, 0, 1)
  moment.setFullYear(year, month - 1, day)
  moment.setHours(hour, minute, second, 0)
  return year && moment.getMonth() === month - 1 && moment.getDate() === day && hour < 24 && minute < 60 && second < 60 ? moment : null
}

/** Uma propriedade como as expressões a veem: datas e links são mais do que texto. */
export function typed(value) {
  if (isText(value)) {
    const plain = value.trim().replace(/(?:Z|[+-]\d\d:?\d\d)$/, '')
    const moment = ISO.exec(plain)?.[0] === plain && readDate(value)
    if (moment) return moment
    const link = WIKI.exec(value.trim())
    return link ? new Link(link[1].trim(), (link[2] ?? '').trim()) : value
  }
  if (Array.isArray(value)) return value.map(typed)
  if (isMap(value)) return Object.fromEntries(Object.entries(value).map(([name, item]) => [name, typed(item)]))
  return value ?? null
}

function readPeriod(text) {
  text = text.trim()
  let [at, milliseconds, months] = [0, 0, 0]
  while (at < text.length) {
    PERIOD.lastIndex = at
    const found = PERIOD.exec(text)
    const unit = found && (found[2].length === 1 ? found[2] : found[2].toLowerCase())
    if (!found || !(Object.hasOwn(UNITS, unit) || Object.hasOwn(MONTHS, unit))) return null
    milliseconds += Number(found[1]) * (UNITS[unit] ?? 0)
    months += Number(found[1]) * (MONTHS[unit] ?? 0)
    at = PERIOD.lastIndex
  }
  return text ? new Period(milliseconds, months) : null
}

function moved(moment, period, sign) {
  const fresh = new Date(moment)
  if (period.months) {
    const months = fresh.getFullYear() * 12 + fresh.getMonth() + sign * Math.trunc(period.months)
    const [year, month] = [Math.floor(months / 12), ((months % 12) + 12) % 12]
    fresh.setFullYear(year, month, Math.min(fresh.getDate(), new Date(year, month + 1, 0).getDate()))
  }
  // Os dias são do calendário, mesmo onde o relógio muda no verão.
  const days = Math.trunc(period.milliseconds / DAY)
  fresh.setDate(fresh.getDate() + sign * days)
  const end = new Date(fresh.getTime() + sign * (period.milliseconds - days * DAY))
  if (!(end.getFullYear() >= 1 && end.getFullYear() <= 9999)) throw new Problem('A data passa do que o calendário alcança.')
  return end
}

const isEmpty = (value) => value === null || value === undefined || value === '' || (Array.isArray(value) && !value.length) || (isMap(value) && !Object.keys(value).length)
export const truthy = (value) => !(isEmpty(value) || value === false || (isNumber(value) && (value === 0 || Number.isNaN(value))))

const dayText = (value) => `${String(value.getFullYear()).padStart(4, '0')}-${two(value.getMonth() + 1)}-${two(value.getDate())}`
const dateText = (value) => dayText(value) + (value.getHours() || value.getMinutes() || value.getSeconds() ? ` ${two(value.getHours())}:${two(value.getMinutes())}` : '')

export function toText(value) {
  if (value === null || value === undefined) return ''
  if (isDate(value)) return dateText(value)
  if (value instanceof Period) return periodText(value)
  if (value instanceof Link) return value.name()
  if (value instanceof File) return value.path
  if (Array.isArray(value)) return value.map(toText).join(', ')
  if (isMap(value)) return Object.entries(value).map(([name, item]) => `${name}: ${toText(item)}`).join(', ')
  return Object.is(value, -0) ? '0' : String(value)
}

function periodText(value) {
  const parts = value.months ? [[value.months, 'mês', 'meses']] : []
  let rest = Math.abs(value.milliseconds) / 1000
  for (const [size, one, many] of [[86_400, 'dia', 'dias'], [3600, 'hora', 'horas'], [60, 'minuto', 'minutos']]) {
    const amount = Math.floor(rest / size)
    rest -= amount * size
    if (amount) parts.push([amount, one, many])
  }
  const text = parts.slice(0, 2).map(([amount, one, many]) => `${toText(amount)} ${amount === 1 ? one : many}`).join(' ')
  return (value.milliseconds < 0 && text ? '-' : '') + (text || '0 minutos')
}

/** O texto de uma célula. */
export const shown = (value) => (typeof value === 'boolean' ? (value ? 'sim' : 'não') : toText(value))

function placeOf(value) {
  if (value instanceof Link) value = value.target
  else if (value instanceof File) value = value.path
  if (!isText(value)) return value
  return (WIKI.exec(value.trim())?.[1] ?? value).trim().replace(/\.md$/i, '').split('/').at(-1).toLowerCase()
}

/** Uma data e um texto, ou um link e um texto, como duas coisas do mesmo tipo. */
function pair(one, other) {
  if (isDate(one) && isText(other)) return [one, readDate(other)]
  if (isDate(other) && isText(one)) return [readDate(one), other]
  if (one instanceof Link || other instanceof Link) return [placeOf(one), placeOf(other)]
  return [one, other]
}

export function same(one, other) {
  ;[one, other] = pair(one ?? null, other ?? null)
  if (Array.isArray(one) && Array.isArray(other)) return one.length === other.length && one.every((item, index) => same(item, other[index]))
  if (one instanceof File && other instanceof File) return one.path === other.path
  if (isDate(one) && isDate(other)) return one.getTime() === other.getTime()
  if (one instanceof Period && other instanceof Period) return one.milliseconds === other.milliseconds && one.months === other.months
  if (isMap(one) && isMap(other)) return JSON.stringify(one) === JSON.stringify(other)
  return one === other
}

const kindOf = (value) => (isNumber(value) ? 0 : isDate(value) ? 1 : typeof value === 'boolean' ? 2 : 3)
const compare = (one, other) => (one > other) - (one < other)
/** Para ordenar. Números, datas, sim ou não, e depois os textos. */
export function order(one, other) {
  if (kindOf(one) !== kindOf(other)) return kindOf(one) - kindOf(other)
  if (kindOf(one) < 3) return compare(+one, +other)
  ;[one, other] = [toText(one), toText(other)]
  return compare(fold(one), fold(other)) || compare(one, other)
}

// Calcular

/** O que os nomes de uma expressão querem dizer: uma nota, as fórmulas dela, e onde a base aparece. */
export class Scope {
  constructor(file, formulas, now, here = null, openFile = () => null) {
    Object.assign(this, { file, formulas, now, here, openFile, steps: 0, done: new Map(), doing: new Set(), extra: {} })
  }

  prop(name) { return find(this.file.properties(), name) }

  formula(name) {
    if (!Object.hasOwn(this.formulas, name)) throw new Problem(`A fórmula “${name}” não existe nesta base.`)
    if (this.doing.has(name)) throw new Problem(`A fórmula “${name}” depende dela mesma.`)
    if (!this.done.has(name)) {
      this.doing.add(name)
      try {
        this.done.set(name, this.calculate(cached(this.formulas[name])))
      } finally {
        this.doing.delete(name)
      }
    }
    return this.done.get(name)
  }

  calculate(tree) {
    this.steps += 1
    if (this.steps > STEPS) throw new Problem('A conta é longa demais.')
    const [kind, one, other, third] = tree
    if (kind === 'value') return one
    if (kind === 'list') return one.map((item) => this.calculate(item))
    if (kind === 'name') return this.named(one)
    if (kind === 'unary') {
      const value = this.calculate(other)
      return one === '!' ? !truthy(value) : isNumber(value) ? -value : null
    }
    if (kind === 'binary') return this.binary(one, other, third)
    if (kind === 'call') return this.call(one, other)
    const space = one[0] === 'name' && ['note', 'formula'].includes(one[1]) && !Object.hasOwn(this.extra, one[1]) ? one[1] : ''
    if (kind === 'field' && space) return space === 'note' ? this.prop(other) : this.formula(other)
    if (kind === 'item') {
      const name = this.calculate(other)
      if (space) return space === 'note' ? this.prop(toText(name)) : this.formula(toText(name))
      return itemOf(this.calculate(one), name)
    }
    const owner = this.calculate(one)
    return kind === 'field' ? fieldOf(owner, other) : this.method(owner, other, third)
  }

  named(name) {
    if (Object.hasOwn(this.extra, name)) return this.extra[name]
    if (name === 'file') return this.file
    if (name === 'this') return this.here
    if (name === 'note') return this.file.properties()
    return this.prop(name)
  }

  binary(mark, left, right) {
    if (mark === '&&' || mark === '||') {
      const first = truthy(this.calculate(left))
      return first === (mark === '&&') ? truthy(this.calculate(right)) : first
    }
    let [one, other] = [this.calculate(left), this.calculate(right)]
    if (mark === '==' || mark === '!=') return same(one, other) === (mark === '==')
    if (!['<', '>', '<=', '>='].includes(mark)) return sum(mark, one, other)
    ;[one, other] = pair(one, other)
    if (one instanceof Period && other instanceof Period) [one, other] = [lengthOf(one), lengthOf(other)]
    if (!([isNumber, isText, isDate].some((is) => is(one) && is(other)))) return false
    if (isDate(one)) [one, other] = [one.getTime(), other.getTime()]
    return mark === '<' ? one < other : mark === '>' ? one > other : mark === '<=' ? one <= other : one >= other
  }

  call(name, args) {
    if (name === 'if') {
      needs(name, args, 2, 3)
      const chosen = args[truthy(this.calculate(args[0])) ? 1 : 2]
      return chosen ? this.calculate(chosen) : null
    }
    if (!FUNCTIONS.includes(name)) throw new Problem(`A função “${name}” ainda não funciona no Taskfy.`)
    const values = args.map((item) => this.calculate(item))
    if (name === 'now') return this.now
    if (name === 'today') return midnight(this.now)
    if (name === 'max' || name === 'min') {
      const numbers = values.filter(isNumber)
      return numbers.length ? Math[name](...numbers) : null
    }
    needs(name, args, 1, name === 'link' ? 2 : 1)
    const [value] = values
    if (name === 'date') return isDate(value) ? value : isText(value) ? readDate(value) : null
    if (name === 'duration') {
      const period = value instanceof Period ? value : readPeriod(toText(value))
      if (!period) throw new Problem(`“${toText(value).slice(0, 40)}” não é um tempo, como 1 week ou 3d.`)
      return period
    }
    if (name === 'list') return Array.isArray(value) ? value : value === null ? [] : [value]
    if (name === 'number') return toNumber(value)
    if (name === 'link') return new Link(targetOf(value), values.length > 1 ? toText(values[1]) : '')
    return value instanceof File ? value : this.openFile(value instanceof Link ? value.target : toText(value))
  }

  method(owner, name, args) {
    if (Array.isArray(owner) && (name === 'filter' || name === 'map')) {
      needs(name, args, 1, 1)
      const before = this.extra
      const results = owner.map((value, index) => {
        this.extra = { ...before, value, index }
        return this.calculate(args[0])
      })
      this.extra = before
      return name === 'map' ? results : owner.filter((_, index) => truthy(results[index]))
    }
    return methodOf(owner, name, args.map((item) => this.calculate(item)), this.now)
  }
}

const FUNCTIONS = ['now', 'today', 'max', 'min', 'date', 'duration', 'list', 'number', 'link', 'file']
const trees = new Map()
export function cached(text) {
  if (!trees.has(text)) {
    if (trees.size > 500) trees.clear()
    trees.set(text, read(text))
  }
  return trees.get(text)
}

function needs(name, args, least, most) {
  if (args.length < least || args.length > most) throw new Problem(`“${name}” recebe ${least === most ? least : `de ${least} a ${most}`} valor${most > 1 ? 'es' : ''}.`)
}

function find(values, name) {
  if (Object.hasOwn(values, name)) return values[name]
  const key = Object.keys(values).find((item) => item.toLowerCase() === name.toLowerCase())
  return key === undefined ? null : values[key]
}

const targetOf = (value) => (value instanceof File ? value.path : value instanceof Link ? value.target : toText(value))
const midnight = (value) => new Date(value.getFullYear(), value.getMonth(), value.getDate())
const lengthOf = (period) => period.milliseconds + period.months * 30 * DAY
function toNumber(value) {
  if (typeof value === 'boolean' || isDate(value)) return Number(value)
  if (isNumber(value)) return value
  const text = toText(value).trim()
  return /^[+-]?\d+(\.\d+)?$/.test(text) ? Number(text) : null
}

/** O tempo entre duas datas do calendário, sem a hora que o relógio muda no verão. */
const between = (one, other) => one - other - (one.getTimezoneOffset() - other.getTimezoneOffset()) * MINUTE

function sum(mark, one, other) {
  if (isNumber(one) && isNumber(other)) {
    if (mark === '+') return one + other
    if (mark === '-') return one - other
    if (mark === '*') return one * other
    return other === 0 ? null : mark === '/' ? one / other : one % other
  }
  const sign = mark === '+' ? 1 : -1
  if (isDate(one) && '+-'.includes(mark)) {
    if (isDate(other) && mark === '-') return new Period(between(one, other))
    const period = other instanceof Period ? other : isText(other) ? readPeriod(other) : null
    if (period) return moved(one, period, sign)
  }
  if (one instanceof Period && other instanceof Period && '+-'.includes(mark)) return new Period(one.milliseconds + sign * other.milliseconds, one.months + sign * other.months)
  if (one instanceof Period && isNumber(other) && mark === '*') return new Period(one.milliseconds * other, one.months * other)
  if (mark === '+' && (isText(one) || isText(other))) return short(toText(one) + toText(other))
  if (one === null || other === null) return null
  throw new Problem(`Não dá para fazer “${mark}” entre “${toText(one).slice(0, 30)}” e “${toText(other).slice(0, 30)}”.`)
}

function short(text) {
  if (text.length > LONGEST_TEXT) throw new Problem('O texto da conta ficou longo demais.')
  return text
}

function itemOf(owner, name) {
  if (isNumber(name) && (Array.isArray(owner) || isText(owner))) return (isText(owner) ? [...owner] : owner)[Math.trunc(name)] ?? null
  return fieldOf(owner, toText(name))
}

const DATE_FIELDS = { year: 'getFullYear', day: 'getDate', hour: 'getHours', minute: 'getMinutes', second: 'getSeconds', millisecond: 'getMilliseconds' }
const PERIOD_FIELDS = { days: DAY, hours: HOUR, minutes: MINUTE, seconds: 1000, milliseconds: 1 }
function fieldOf(owner, name) {
  if (owner === null || owner === undefined) return null
  if (owner instanceof File) return owner.field(name)
  if (isMap(owner)) return find(owner, name)
  if (name === 'length' && (isText(owner) || Array.isArray(owner))) return [...owner].length
  if (isDate(owner) && name === 'month') return owner.getMonth() + 1
  if (isDate(owner) && Object.hasOwn(DATE_FIELDS, name)) return owner[DATE_FIELDS[name]]()
  if (owner instanceof Period && Object.hasOwn(PERIOD_FIELDS, name)) return lengthOf(owner) / PERIOD_FIELDS[name]
  throw new Problem(`“${name}” não existe em “${toText(owner).slice(0, 30)}”.`)
}

const has = (owner, wanted) => (Array.isArray(owner)
  // Uma etiqueta é escrita com ou sem o sinal dela.
  ? owner.some((item) => same(item, wanted) || (isText(item) && item[0] === '#' && item.slice(1) === wanted))
  : toText(owner).toLowerCase().includes(toText(wanted).toLowerCase()))

function methodOf(owner, name, args, now) {
  if (name === 'isEmpty') return isEmpty(owner)
  if (name === 'isTruthy') return truthy(owner)
  if (name === 'toString') return toText(owner)
  if (name === 'isType') {
    needs(name, args, 1, 1)
    return typeOf(owner) === toText(args[0]).toLowerCase()
  }
  if (owner === null || owner === undefined) return /^(contains|has|in|starts|ends)/.test(name) ? false : null
  if (['contains', 'containsAny', 'containsAll'].includes(name) && (isText(owner) || Array.isArray(owner) || owner instanceof Link)) {
    needs(name, args, 1, name === 'contains' ? 1 : 50)
    return args[name === 'containsAll' ? 'every' : 'some']((item) => has(owner, item))
  }
  const methods = METHODS[typeOf(owner)] ?? {}
  if (!Object.hasOwn(methods, name)) throw new Problem(`A função “${name}” ainda não funciona no Taskfy para “${toText(owner).slice(0, 30)}”.`)
  const [least, most, work] = methods[name]
  needs(name, args, least, most)
  return work(owner, now, ...args)
}

function typeOf(value) {
  if (value === null || value === undefined) return 'null'
  if (['boolean', 'number', 'string'].includes(typeof value)) return typeof value
  return isDate(value) ? 'date' : value instanceof Period ? 'duration' : Array.isArray(value) ? 'list' : value instanceof Link ? 'link' : value instanceof File ? 'file' : 'object'
}

const whole = (value) => (isNumber(value) && !Number.isNaN(value) ? Math.trunc(Math.max(-1e9, Math.min(1e9, value))) : 0)
const places = (digits) => Math.max(0, Math.min(10, whole(digits)))
const slice = (value, _now, start, end = null) => {
  const part = (isText(value) ? [...value] : value).slice(whole(start), end === null ? undefined : whole(end))
  return isText(value) ? part.join('') : part
}
const numbers = (value) => value.filter(isNumber)
/** A soma certa das casas decimais, como a do computador. */
const total = (items) => {
  let [result, lost] = [0, 0]
  for (const item of items) {
    const next = result + item
    lost += Math.abs(result) >= Math.abs(item) ? result - next + item : item - next + result
    result = next
  }
  return result + lost
}

function formatDate(value, _now, shape) {
  const [month, day] = [MONTH_NAMES[value.getMonth()], DAY_NAMES[value.getDay()]]
  const parts = {
    YYYY: String(value.getFullYear()).padStart(4, '0'), YY: two(value.getFullYear() % 100), MMMM: month, MMM: month.slice(0, 3), MM: two(value.getMonth() + 1), M: value.getMonth() + 1,
    DD: two(value.getDate()), D: value.getDate(), dddd: day, ddd: day.slice(0, 3), HH: two(value.getHours()), H: value.getHours(),
    mm: two(value.getMinutes()), m: value.getMinutes(), ss: two(value.getSeconds()), s: value.getSeconds(),
  }
  return toText(shape).replace(/\[([^\]]*)\]|YYYY|YY|MMMM|MMM|MM|M|DD|D|dddd|ddd|HH|H|mm|m|ss|s/g, (found, plain) => plain ?? parts[found])
}

function relative(value, now) {
  const days = Math.round(between(midnight(value), midnight(now)) / DAY)
  if (Math.abs(days) < 2) return ['ontem', 'hoje', 'amanhã'][days + 1]
  const [size, one, many] = [[365, 'ano', 'anos'], [30, 'mês', 'meses'], [1, 'dia', 'dias']].find(([least]) => Math.abs(days) >= least)
  const amount = Math.floor(Math.abs(days) / size)
  return `${days > 0 ? 'em' : 'há'} ${amount} ${amount === 1 ? one : many}`
}

const METHODS = {
  file: {
    hasTag: [1, 50, (file, _now, ...tags) => tags.some((tag) => file.hasTag(toText(tag)))],
    hasLink: [1, 1, (file, _now, target) => file.hasLink(targetOf(target))],
    inFolder: [1, 1, (file, _now, folder) => {
      const wanted = toText(folder).replace(/^\/+|\/+$/g, '').toLowerCase()
      return !wanted || file.path.toLowerCase().startsWith(`${wanted}/`)
    }],
    hasProperty: [1, 1, (file, _now, name) => Object.keys(file.properties()).some((key) => key.toLowerCase() === toText(name).toLowerCase())],
    asLink: [0, 1, (file, _now, text = '') => new Link(file.path, toText(text))],
  },
  number: {
    abs: [0, 0, (value) => Math.abs(value)], ceil: [0, 0, (value) => Math.ceil(value)], floor: [0, 0, (value) => Math.floor(value)],
    round: [0, 1, (value, _now, digits = 0) => Math.floor(value * 10 ** places(digits) + 0.5) / 10 ** places(digits)],
    toFixed: [0, 1, (value, _now, digits = 0) => value.toFixed(places(digits))],
  },
  string: {
    startsWith: [1, 1, (value, _now, start) => value.startsWith(toText(start))], endsWith: [1, 1, (value, _now, end) => value.endsWith(toText(end))],
    lower: [0, 0, (value) => value.toLowerCase()], upper: [0, 0, (value) => value.toUpperCase()],
    title: [0, 0, (value) => value.replace(/\S+/g, (word) => word.slice(0, 1).toUpperCase() + word.slice(1).toLowerCase())],
    trim: [0, 0, (value) => value.trim()], slice: [1, 2, slice],
    split: [1, 2, (value, _now, mark, most = null) => (toText(mark) ? value.split(toText(mark)) : [...value]).slice(0, most === null ? undefined : Math.max(0, whole(most)))],
    replace: [2, 2, (value, _now, old, fresh) => (toText(old) ? short(value.replaceAll(toText(old), () => toText(fresh))) : value)],
    repeat: [1, 1, (value, _now, times) => {
      if (Math.max(0, whole(times)) * value.length > LONGEST_TEXT) throw new Problem('O texto da conta ficou longo demais.')
      return value.repeat(Math.max(0, whole(times)))
    }],
    reverse: [0, 0, (value) => [...value].reverse().join('')],
  },
  date: {
    format: [1, 1, formatDate], date: [0, 0, midnight], relative: [0, 0, relative],
    time: [0, 0, (value) => [value.getHours(), value.getMinutes(), value.getSeconds()].map(two).join(':')],
  },
  list: {
    join: [1, 1, (value, _now, mark) => short(value.map(toText).join(toText(mark)))],
    sort: [0, 0, (value) => [...value.filter((item) => item !== null).sort(order), ...value.filter((item) => item === null)]],
    unique: [0, 0, (value) => value.slice(0, 2000).reduce((found, item) => (found.some((other) => same(item, other)) ? found : [...found, item]), [])],
    reverse: [0, 0, (value) => value.toReversed()], slice: [1, 2, slice], flat: [0, 0, (value) => value.flat()],
    sum: [0, 0, (value) => total(numbers(value))], mean: [0, 0, (value) => (numbers(value).length ? total(numbers(value)) / numbers(value).length : null)],
  },
}

// Condições simples, que um formulário mostra

const NAME = /^[\p{L}_][\p{L}\p{N}_]*$/u
const WORDS = ['file', 'note', 'formula', 'this', 'true', 'false', 'null']
const SPACES = ['file', 'note', 'formula']

/** Como uma expressão chama uma propriedade. */
function reference(prop) {
  const at = prop.indexOf('.')
  const [head, tail] = at < 0 ? [prop, ''] : [prop.slice(0, at), prop.slice(at + 1)]
  if (SPACES.includes(head) && tail) return NAME.test(tail) ? `${head}.${tail}` : `${head}[${JSON.stringify(tail)}]`
  return NAME.test(prop) && !WORDS.includes(prop) ? prop : `note[${JSON.stringify(prop)}]`
}

/** A expressão de uma linha do formulário. */
export function condition(prop, test, value) {
  const plain = value.trim()
  const text = JSON.stringify(plain)
  const own = { tag: 'hasTag', folder: 'inFolder', link: 'hasLink' }[test]
  if (own) return `file.${own}(${text})`
  const name = reference(prop)
  if (test === 'empty' || test === 'filled') return `${test === 'filled' ? '!' : ''}${name}.isEmpty()`
  if (test === 'has' || test === 'lacks') return `${test === 'lacks' ? '!' : ''}${name}.contains(${text})`
  return `${name} ${test} ${/^(-?\d+(\.\d+)?|true|false)$/.test(plain) ? plain : text}`
}

function named(tree) {
  if (tree[0] === 'name' && ![...SPACES, 'this'].includes(tree[1])) return tree[1]
  if (['field', 'item'].includes(tree[0]) && tree[1][0] === 'name' && SPACES.includes(tree[1][1])) {
    const tail = tree[0] === 'field' ? tree[2] : tree[2][0] === 'value' ? tree[2][1] : null
    if (isText(tail)) return tree[1][1] === 'note' && !WORDS.includes(tail) ? tail : `${tree[1][1]}.${tail}`
  }
  return ''
}

/** A propriedade, o teste e o valor de uma expressão que `condition` poderia ter escrito. */
export function simple(text) {
  let tree
  try { tree = read(text) } catch { return null }
  const no = tree[0] === 'unary' && tree[1] === '!'
  const inside = no ? tree[2] : tree
  if (inside[0] === 'method') {
    const [, owner, name, args] = inside
    const only = args.length === 1 && args[0][0] === 'value' && isText(args[0][1])
    const own = { hasTag: 'tag', inFolder: 'folder', hasLink: 'link' }[name]
    if (owner[0] === 'name' && owner[1] === 'file' && !no && only && own) return ['', own, args[0][1]]
    const prop = named(owner)
    if (prop && name === 'isEmpty' && !args.length) return [prop, no ? 'filled' : 'empty', '']
    if (prop && name === 'contains' && only) return [prop, no ? 'lacks' : 'has', args[0][1]]
  }
  const prop = tree[0] === 'binary' && ['==', '!=', '<', '>', '<=', '>='].includes(tree[1]) && named(tree[2])
  if (!prop) return null
  const value = tree[3]
  if (value[0] === 'unary' && value[1] === '-' && value[2][0] === 'value' && isNumber(value[2][1])) return [prop, tree[1], `-${toText(value[2][1])}`]
  return value[0] === 'value' && value[1] !== null ? [prop, tree[1], toText(value[1])] : null
}
