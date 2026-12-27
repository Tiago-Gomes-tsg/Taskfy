// Divide o Markdown do agente em blocos. Fica longe da tela para poder ser testado sem ela.
const LIST = /^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$/
const cells = (line) => line.trim().replace(/^\||\|$/g, '').split('|').map((cell) => cell.trim())

export function blocks(text) {
  const lines = text.replace(/\r\n/g, '\n').split('\n')
  const found = []
  let index = 0
  while (index < lines.length) {
    const line = lines[index]
    const fence = /^\s*(```+|~~~+)/.exec(line)
    if (fence) {
      const code = []
      for (index += 1; index < lines.length && !lines[index].trim().startsWith(fence[1]); index += 1) code.push(lines[index])
      index += 1
      found.push({ kind: 'code', text: code.join('\n') })
      continue
    }
    const heading = /^\s{0,3}(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      found.push({ kind: 'heading', text: heading[2] })
      index += 1
      continue
    }
    if (line.includes('|') && /^[\s|:-]*-[\s|:-]*$/.test(lines[index + 1] ?? '') && lines[index + 1].includes('|')) {
      const rows = [cells(line)]
      for (index += 2; index < lines.length && lines[index].includes('|'); index += 1) rows.push(cells(lines[index]))
      found.push({ kind: 'table', rows })
      continue
    }
    const item = LIST.exec(line)
    if (item) {
      const ordered = item[1] !== undefined
      const last = found.at(-1)
      if (last?.kind === 'list' && last.ordered === ordered && last.open) last.items.push(item[2])
      else found.push({ kind: 'list', ordered, start: Number(item[1] ?? 1), items: [item[2]], open: true })
      index += 1
      continue
    }
    if (!line.trim()) {
      index += 1
      continue
    }
    // A primeira linha entra sempre, mesmo parecendo o começo de outra coisa. Sem isso a leitura não andaria.
    const paragraph = [line.trim()]
    index += 1
    while (index < lines.length && lines[index].trim() && !/^\s*(```|~~~|#{1,6}\s)/.test(lines[index]) && !LIST.test(lines[index])) {
      paragraph.push(lines[index].trim())
      index += 1
    }
    found.forEach((block) => { block.open = false })
    found.push({ kind: 'text', text: paragraph.join('\n') })
  }
  return found
}
