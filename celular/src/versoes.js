// As versões de uma nota entre os aparelhos. As mesmas contas de taskfy/core/shared_notes.py: mude nos dois.
const MOST = 200
const BAD = /[<>:"|?*\\\x00-\x1f]/ // eslint-disable-line no-control-regex
const RESERVED = /^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$/i

export async function hashOf(text) {
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)))
  return [...digest.slice(0, 6)].map((byte) => byte.toString(16).padStart(2, '0')).join('')
}

/** O Windows não diferencia maiúsculas nos nomes, então os aparelhos também não. */
export const keyOf = (path) => path.toLowerCase()

/** Onde fica a outra versão de uma nota. Todo aparelho dá o mesmo nome, para ela ser guardada uma vez só. */
export const copyPath = (path, mark) => path.replace(/\.[^.]*$/, (kind) => ` (outra versão ${mark.slice(0, 6)})${kind}`)

export const goodPath = (path) => typeof path === 'string' && /\.(?:md|base)$/.test(path) && path.length <= 240 && !BAD.test(path)
  && path.split('/').every((part) => part && !/^[. ]|[. ]$/.test(part) && !RESERVED.test(part))

export const older = (before, ...marks) => [...before.filter((item) => !marks.includes(item)), ...marks.filter(Boolean)].slice(-MOST)

/** Se o texto que está aqui foi escrito sem conhecer o que chegou, e por isso sumiria. */
export const wouldLose = (old, fresh) => typeof old.text === 'string' && Boolean(old.text.trim()) && goodPath(old.path)
  && fresh.text !== old.text && !(Array.isArray(fresh.before) && fresh.before.includes(old.hash))
