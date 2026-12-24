// Um texto do agente pronto para ser lido em voz alta.
const LONGEST = 1200 // Mais ou menos um minuto e meio.

/** Uma resposta em Markdown do jeito que deve ser lida. As regras são as de taskfy/core/speakable.py. */
export function dizivel(text) {
  const lines = text
    .replace(/```[^]*?(```|$)/g, '\nO código está na tela.\n')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/https?:\/\/\S+/g, 'o link na tela')
    .replace(/(^[ \t]*\|.*\|[ \t]*$\n?)+/gm, 'A tabela está na tela.\n')
    .replace(/^[ \t]*(#{1,6}|[-*+]|>|\d+[.)])[ \t]+/gm, '')
    .replace(/[*`~]|(?<![\p{L}\p{N}_])_|_(?![\p{L}\p{N}_])/gu, '')
    .split('\n').map((line) => line.trim().replace(/\s+/g, ' ')).filter((line) => /[\p{L}\p{N}]/u.test(line))
  const all = lines.map((line) => (/[.,:;!?…]$/.test(line) ? line : `${line}.`)).join(' ')
  if (all.length <= LONGEST) return all
  const cut = all.slice(0, LONGEST)
  const end = Math.max(...['. ', '! ', '? '].map((mark) => cut.lastIndexOf(mark)))
  return `${end > 0 ? cut.slice(0, end + 1) : cut.slice(0, cut.lastIndexOf(' '))} O resto está na tela.`
}
