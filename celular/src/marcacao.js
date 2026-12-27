// Markdown das respostas do agente, montado com elementos. Nada vira HTML e nenhum endereço abre sozinho.
import { blocks } from './blocos.js'
import { confirm, h } from './tela.js'

const INLINE = /(`+)(.+?)\1|\*\*(.+?)\*\*|(?<![\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?!\w)|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g

/** Quem escreveu a resposta escolhe o nome do link, e o endereço pode levar para fora algo da conversa. */
function link(name, address) {
  let site = ''
  try { site = new URL(address).host } catch { return h('span', {}, name) }
  const open = async (event) => {
    event.preventDefault()
    if (await confirm(`Abrir ${site}?`, address, 'Abrir')) window.open(address, '_blank', 'noopener')
  }
  return h('a', { href: address, target: '_blank', rel: 'noopener noreferrer', onclick: open }, name.includes(site) ? name : `${name} (${site})`)
}

const same = (text) => [text]
/** `leaf` recebe o texto que sobrou e devolve as partes dele, para quem tem outras marcas. */
export function inline(text, leaf = same) {
  const parts = []
  let last = 0
  for (const match of text.matchAll(INLINE)) {
    const [whole, , code, bold, italic, name, address] = match
    if (match.index > last) parts.push(...leaf(text.slice(last, match.index)))
    if (code !== undefined) parts.push(h('code', {}, code.trim()))
    else if (bold !== undefined) parts.push(h('strong', {}, ...inline(bold, leaf)))
    else if (italic !== undefined) parts.push(h('em', {}, ...inline(italic, leaf)))
    else parts.push(link(name, address))
    last = match.index + whole.length
  }
  if (last < text.length) parts.push(...leaf(text.slice(last)))
  return parts
}

/** `item` desenha cada item de uma lista. */
export function marcacao(text, { leaf, item: draw = (item) => inline(item, leaf) } = {}) {
  return blocks(text).map((block) => {
    if (block.kind === 'code') return h('pre', { tabindex: 0 }, h('code', {}, block.text))
    if (block.kind === 'heading') return h('h3', {}, ...inline(block.text, leaf))
    if (block.kind === 'list') {
      return h(block.ordered ? 'ol' : 'ul', { start: block.ordered && block.start !== 1 && block.start },
        block.items.map((item) => h('li', {}, draw(item))))
    }
    if (block.kind === 'table') {
      const [head, ...rows] = block.rows
      return h('div', { class: 'tabela', tabindex: 0 }, h('table', {},
        h('thead', {}, h('tr', {}, head.map((cell) => h('th', {}, ...inline(cell, leaf))))),
        h('tbody', {}, rows.map((line) => h('tr', {}, line.map((cell) => h('td', {}, ...inline(cell, leaf))))))))
    }
    return h('p', {}, ...inline(block.text, leaf))
  })
}
