// Markdown das respostas do agente, montado com elementos. Nada vira HTML e nenhum endereço abre sozinho.
import { blocks } from './blocos.js'
import { h } from './tela.js'

const INLINE = /(`+)(.+?)\1|\*\*(.+?)\*\*|(?<![\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?!\w)|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g

export function inline(text) {
  const parts = []
  let last = 0
  for (const match of text.matchAll(INLINE)) {
    const [whole, , code, bold, italic, name, address] = match
    if (match.index > last) parts.push(text.slice(last, match.index))
    if (code !== undefined) parts.push(h('code', {}, code.trim()))
    else if (bold !== undefined) parts.push(h('strong', {}, ...inline(bold)))
    else if (italic !== undefined) parts.push(h('em', {}, ...inline(italic)))
    else parts.push(h('a', { href: address, target: '_blank', rel: 'noopener noreferrer' }, name))
    last = match.index + whole.length
  }
  if (last < text.length) parts.push(text.slice(last))
  return parts
}

export function marcacao(text) {
  return blocks(text).map((block) => {
    if (block.kind === 'code') return h('pre', { tabindex: 0 }, h('code', {}, block.text))
    if (block.kind === 'heading') return h('h3', {}, ...inline(block.text))
    if (block.kind === 'list') {
      return h(block.ordered ? 'ol' : 'ul', { start: block.ordered && block.start !== 1 && block.start },
        block.items.map((item) => h('li', {}, ...inline(item))))
    }
    if (block.kind === 'table') {
      const [head, ...rows] = block.rows
      return h('div', { class: 'tabela', tabindex: 0 }, h('table', {},
        h('thead', {}, h('tr', {}, head.map((cell) => h('th', {}, ...inline(cell))))),
        h('tbody', {}, rows.map((line) => h('tr', {}, line.map((cell) => h('td', {}, ...inline(cell))))))))
    }
    return h('p', {}, ...inline(block.text))
  })
}
