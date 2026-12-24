import * as aparencia from '../aparencia.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import { count, h, row, select, sheet } from '../tela.js'

export const title = 'Mais'

export function render(place) {
  const go = (page) => () => { location.hash = `#/${page}` }
  const linked = conexao.peers().length
  place.append(...[
    h('div', { class: 'lista' },
      row({ name: 'agent', title: 'Agente', detail: 'Converse com a IA do seu computador', onclick: go('agente') }),
      row({ name: 'devices', title: 'Controlar o computador', detail: 'Janelas, tela, programas, som e desligar', onclick: go('controle') })),
    linked > 0 && h('h2', { class: 'secao' }, 'No computador'),
    linked > 0 && h('div', { class: 'lista' },
      row({ name: 'gamepad', title: 'Jogos da Steam', detail: 'Abrem no computador', onclick: go('jogos') }),
      row({ name: 'headphones', title: 'Spotify', onclick: go('spotify') }),
      row({ name: 'image', title: 'Papel de parede', detail: 'Wallpaper Engine', onclick: go('papeis') })),
    h('h2', { class: 'secao' }, 'Lazer'),
    h('div', { class: 'lista' },
      row({ name: 'globe', title: 'Mundo', detail: 'Aviões, navios, satélites e tempo ao vivo', onclick: go('mundo') }),
      row({ name: 'book', title: 'Leitura', detail: 'Repositórios de livros, mangás e quadrinhos', onclick: go('ler') }),
      row({ name: 'music', title: 'Música', onclick: go('musica') }),
      row({ name: 'play', title: 'Anime', onclick: go('anime') }),
      row({ name: 'camera', title: 'Câmera', detail: 'Fotos e vídeos com filtros', onclick: go('camera') })),
    h('h2', { class: 'secao' }, 'Organização'),
    h('div', { class: 'lista' },
      row({ name: 'dumbbell', title: 'Academia', detail: 'Treinos, séries e evolução', onclick: go('academia') }),
      row({ name: 'timer', title: 'Foco', detail: dados.get('focus') && 'Sessão aberta', onclick: go('foco') }),
      row({ name: 'calendar', title: 'Calendário', onclick: go('calendario') }),
      row({ name: 'reports', title: 'Relatório', onclick: go('relatorio') }),
      row({ name: 'category', title: 'Categorias e prioridades', onclick: go('categorias') }),
      row({ name: 'delete', title: 'Lixeira', onclick: go('lixeira') })),
    h('h2', { class: 'secao' }, 'Este celular'),
    h('div', { class: 'lista' },
      row({ name: 'tools', title: 'Ferramentas', detail: 'Saúde dos aparelhos e testes', onclick: go('ferramentas') }),
      row({ name: 'shield', title: 'Segurança', detail: 'Proteção, senhas e trilha de estudo', onclick: go('seguranca') }),
      row({ name: 'devices', title: 'Aparelhos', detail: linked ? count(linked, 'aparelho conectado', 'aparelhos conectados') : 'Nenhum conectado', onclick: go('aparelhos') }),
      row({ name: 'image', title: 'Aparência', detail: aparencia.options.find(([key]) => key === aparencia.current())[1], onclick: themes })),
  ].filter(Boolean))
}

function themes() {
  const control = select(aparencia.options, aparencia.current())
  control.setAttribute('aria-label', 'Tema')
  control.addEventListener('change', async () => {
    aparencia.apply(control.value)
    await dados.set('theme', control.value)
  })
  const { dialog } = sheet('Aparência', control)
  dialog.addEventListener('close', () => window.dispatchEvent(new HashChangeEvent('hashchange')))
}
