// Os dados do celular: os mesmos registros que os computadores trocam entre si.
// Entre duas versões de um registro vale a mais recente, como em taskfy/link/sync.py.

import { copyPath, keyOf, wouldLose } from './versoes.js'

const DATABASE = 'taskfy'
const listeners = new Set()
const records = new Map()
// Uma lista pronta por tipo. Ler todos os registros a cada consulta deixava as telas lentas.
const kinds = new Map()
const lists = new Map()
const meta = new Map()
let database

const request = (source) =>
  new Promise((resolve, reject) => {
    source.onsuccess = () => resolve(source.result)
    source.onerror = () => reject(source.error)
  })

export const hex = (bytes) =>
  [...crypto.getRandomValues(new Uint8Array(bytes))].map((byte) => byte.toString(16).padStart(2, '0')).join('')

export async function open(name = DATABASE) {
  const opening = indexedDB.open(name, 2)
  opening.onupgradeneeded = ({ oldVersion }) => {
    if (oldVersion < 1) {
      opening.result.createObjectStore('records', { keyPath: 'uid' })
      opening.result.createObjectStore('meta')
    }
    opening.result.createObjectStore('texts')
  }
  database = await request(opening)
  const reading = database.transaction(['records', 'meta'])
  for (const map of [records, kinds, lists, meta]) map.clear()
  for (const record of await request(reading.objectStore('records').getAll())) remember(record)
  const store = reading.objectStore('meta')
  const [keys, values] = await Promise.all([request(store.getAllKeys()), request(store.getAll())])
  keys.forEach((key, index) => meta.set(key, values[index]))
  if (!get('device')) await set('device', hex(16))
  if (!get('certificate')) await set('certificate', hex(32))
}

export const get = (key, fallback = null) => (meta.has(key) ? meta.get(key) : fallback)

export function set(key, value) {
  meta.set(key, value)
  return write([], [key])
}

// O texto das fontes dos cadernos pode ter livros inteiros. Ele fica no disco, fora da memória.
const texts = new Map()

function takeText(uid, data) {
  const { passages, ...rest } = data
  if (passages) texts.set(uid, passages)
  return rest
}

export async function textOf(uid) {
  return (await request(database.transaction('texts').objectStore('texts').get(uid))) ?? []
}

function write(changed, keys) {
  return new Promise((resolve, reject) => {
    const writing = database.transaction(['records', 'meta', 'texts'], 'readwrite')
    for (const record of changed) {
      writing.objectStore('records').put(record)
      if (record.deleted && record.kind === 'source') writing.objectStore('texts').delete(record.uid)
      else if (texts.has(record.uid)) writing.objectStore('texts').put(texts.get(record.uid), record.uid)
      texts.delete(record.uid)
    }
    for (const key of keys) writing.objectStore('meta').put(meta.get(key), key)
    writing.oncomplete = () => resolve()
    writing.onerror = writing.onabort = () => reject(writing.error)
  })
}

export function onChange(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

const tell = (source) => listeners.forEach((listener) => listener(source))

function tick() {
  let [moment, counter] = get('clock', '0000000000000-0000').split('-').map(Number)
  const now = Date.now()
  if (moment > now + MOST_AHEAD) moment = 0 // Veio de um aparelho com o relógio errado, em uma versão antiga.
  let next = now > moment ? [now, 0] : [moment, counter + 1]
  if (next[1] > 9999) next = [next[0] + 1, 0]
  const clock = `${String(next[0]).padStart(13, '0')}-${String(next[1]).padStart(4, '0')}`
  meta.set('clock', clock)
  return `${clock}-${get('device')}`
}

function remember(record) {
  records.set(record.uid, record)
  if (!kinds.has(record.kind)) kinds.set(record.kind, new Map())
  kinds.get(record.kind).set(record.uid, record)
  lists.delete(record.kind)
}

function put(record) {
  const seq = get('seq', 0) + 1
  meta.set('seq', seq)
  const saved = { ...record, seq }
  remember(saved)
  return saved
}

/** Grava vários registros de uma vez. Cada um é [uid ou null, tipo, mudanças]. */
export async function saveAll(items) {
  const now = utcNow()
  const changed = items.map(([uid, kind, changes]) => {
    const old = uid ? records.get(uid) : null
    const before = old?.deleted ? null : old
    const { uid: _uid, ...values } = changes
    const data = { ...(before ? before.data : { created_at: now }), updated_at: now, ...values }
    const id = uid ?? hex(16)
    return put({ uid: id, kind, data: takeText(id, data), version: tick(), deleted: false })
  })
  await write(changed, ['seq', 'clock'])
  tell('here')
  return changed.map((record) => record.uid)
}

export const save = async (uid, kind, changes) => (await saveAll([[uid, kind, changes]]))[0]

export async function erase(...uids) {
  const changed = uids
    .map((uid) => records.get(uid))
    .filter((record) => record && !record.deleted)
    .map((record) => put({ ...record, version: tick(), deleted: true, data: {} }))
  await write(changed, ['seq', 'clock'])
  tell('here')
}

export function find(uid) {
  const record = uid ? records.get(uid) : null
  return record && !record.deleted ? { uid, ...record.data } : null
}

/** A versão de um registro, ou vazio se ele não existe aqui. */
export const versionOf = (uid) => records.get(uid)?.version ?? ''

export const has = (uid) => records.get(uid)?.deleted === false

/** Os registros de um tipo. A lista é de quem pediu, mas os itens são de todos: não mude nenhum. */
export function list(kind) {
  if (!lists.has(kind)) {
    const found = []
    for (const record of kinds.get(kind)?.values() ?? []) {
      if (!record.deleted) found.push({ uid: record.uid, ...record.data })
    }
    lists.set(kind, found)
  }
  return [...lists.get(kind)]
}

const VERSION = /^\d{13}-\d{4}-[0-9a-f]{32}$/
// Quanto os relógios de dois aparelhos podem discordar. Um registro do futuro venceria toda edição feita depois.
const MOST_AHEAD = 24 * 60 * 60 * 1000
const ahead = (version) => Number(version.slice(0, 13)) > Date.now() + MOST_AHEAD

export async function apply(incoming) {
  if (!Array.isArray(incoming)) throw new Error('O outro aparelho enviou dados inválidos.')
  for (const item of incoming) {
    const valid = /^[0-9a-f]{32}$/.test(item?.uid) && VERSION.test(item.version) && /^[a-z_]{1,40}$/.test(item.kind)
    if (!valid || typeof item.data !== 'object' || !item.data || typeof item.deleted !== 'boolean') {
      throw new Error('O outro aparelho enviou dados que o Taskfy não reconhece.')
    }
  }
  const changed = new Map()
  const lost = []
  for (const { uid, kind, version, data, deleted } of incoming) {
    const before = records.get(uid)
    if (ahead(version) || (before && before.version >= version && !ahead(before.version))) continue
    if (before && before.kind !== kind) continue
    if (kind === 'note' && before && !before.deleted && wouldLose(before.data, data)) lost.push(before.data)
    if (version.slice(0, 18) > get('clock', '')) meta.set('clock', version.slice(0, 18))
    changed.set(uid, put({ uid, kind, version, data: deleted ? {} : takeText(uid, data), deleted }))
  }
  if (!changed.size) return false
  // Uma nota escrita aqui sem conhecer a que chegou vira outra nota. Nada do que foi escrito se perde.
  for (const old of lost) {
    const path = copyPath(old.path, old.hash)
    const uid = await uidOf('note', '', keyOf(path))
    if (records.has(uid)) continue
    changed.set(uid, put({ uid, kind: 'note', version: tick(), deleted: false, data: { ...old, key: keyOf(path), path, before: [], deleted_at: null } }))
  }
  await write([...changed.values()], ['seq', 'clock'])
  tell('other')
  return true
}

export async function changesSince(position, limit = 1000, size = 4_000_000) {
  if (get('seq', 0) <= position) return { records: [], position, more: false }
  const rows = [...records.values()].filter((record) => record.seq > position).sort((a, b) => a.seq - b.seq)
  const batch = []
  let total = 0
  for (const { uid, kind, version, deleted, data } of rows.slice(0, limit)) {
    const passages = kind === 'source' && !deleted ? await textOf(uid) : null
    total += passages?.reduce((sum, [text]) => sum + text.length, 0) ?? data.text?.length ?? data.image?.length ?? 0
    if (batch.length && total > size) break
    batch.push({ uid, kind, version, deleted, data: passages ? { ...data, passages } : data })
  }
  return { records: batch, position: batch.length ? rows[batch.length - 1].seq : position, more: rows.length > batch.length }
}

export const utcNow = () => new Date().toISOString().slice(0, 19) + '+00:00'

// Nomes iguais recebem o mesmo identificador em qualquer aparelho, como make_uid no PC.
const NAMESPACE = '6f1f3a0e6a5b4d0f9a430c5f6f0d7a11'

export async function uidOf(...parts) {
  const name = new TextEncoder().encode(parts.join('|'))
  const bytes = new Uint8Array(16 + name.length)
  bytes.set(NAMESPACE.match(/../g).map((pair) => parseInt(pair, 16)))
  bytes.set(name, 16)
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-1', bytes)).slice(0, 16)
  digest[6] = (digest[6] & 0x0f) | 0x50
  digest[8] = (digest[8] & 0x3f) | 0x80
  return [...digest].map((byte) => byte.toString(16).padStart(2, '0')).join('')
}
