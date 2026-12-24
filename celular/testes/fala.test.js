import assert from 'node:assert/strict'
import { test } from 'node:test'
import { dizivel } from '../src/dizivel.js'

// Os mesmos casos de tests/test_voice.py.
test('a resposta é lida sem as marcas do Markdown', () => {
  const text = '## Pronto\n\nCriei a **tarefa** `Prova` em [Hoje](https://x.y).\n\n- uma\n- duas\n\n```py\nx = 1\n```\n'
  assert.equal(dizivel(text), 'Pronto. Criei a tarefa Prova em Hoje. uma. duas. O código está na tela.')
  assert.equal(dizivel('| a | b |\n|---|---|\n| 1 | 2 |'), 'A tabela está na tela.')
  assert.equal(dizivel('Veja https://exemplo.com/a?b=c agora'), 'Veja o link na tela agora.')
  assert.equal(dizivel('arquivo nome_do_arquivo.txt'), 'arquivo nome_do_arquivo.txt.')
  assert.equal(dizivel('```\ncódigo sem fim'), 'O código está na tela.')
  const long = dizivel('Uma frase curta. '.repeat(200))
  assert.ok(long.length < 1300 && long.endsWith('curta. O resto está na tela.'))
  assert.equal(dizivel('---\n'), '')
})
