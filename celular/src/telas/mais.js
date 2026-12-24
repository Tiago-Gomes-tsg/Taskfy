import * as aparencia from '../aparencia.js'
import * as companhia from '../companhia.js'
import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as persona from '../persona.js'
import { ponte } from '../ponte.js'
import { button, count, field, h, input, row, select, sheet, warn } from '../tela.js'

export const title = 'Mais'

export function render(place) {
  const go = (page) => () => { location.hash = `#/${page}` }
  const linked = conexao.peers().length
  place.append(...[
    h('div', { class: 'lista' },
      row({ name: 'agent', title: 'Agente', detail: `Converse com a ${persona.name()}, daqui ou do computador`, onclick: go('agente') }),
      row({ name: 'devices', title: 'Controlar o computador', detail: 'Janelas, tela, programas, som e desligar', onclick: go('controle') })),
    linked > 0 && h('h2', { class: 'secao' }, 'No computador'),
    linked > 0 && h('div', { class: 'lista' },
      row({ name: 'routine', title: 'Rotinas', detail: 'Um toque prepara o computador para jogar ou estudar', onclick: go('rotinas') }),
      row({ name: 'gamepad', title: 'Jogos da Steam', detail: 'Abrem no computador', onclick: go('jogos') }),
      row({ name: 'image', title: 'Papel de parede', detail: 'Wallpaper Engine', onclick: go('papeis') })),
    h('h2', { class: 'secao' }, 'Lazer'),
    h('div', { class: 'lista' },
      row({ name: 'globe', title: 'Mundo', detail: 'Aviões, navios, satélites e tempo ao vivo', onclick: go('mundo') }),
      row({ name: 'book', title: 'Leitura', detail: 'Repositórios de livros, mangás e quadrinhos', onclick: go('ler') }),
      row({ name: 'music', title: 'Música', onclick: go('musica') }),
      row({ name: 'headphones', title: 'Spotify', onclick: go('spotify') }),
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
      row({ name: 'image', title: 'Aparência', detail: aparencia.options.find(([key]) => key === aparencia.current())[1], onclick: themes }),
      row({ name: 'agent', title: 'Sua IA', detail: `${persona.name()}: nome, voz e olho`, onclick: character })),
  ].filter(Boolean))
}

function themes() {
  const control = select(aparencia.options, aparencia.current())
  control.setAttribute('aria-label', 'Tema')
  control.addEventListener('change', async () => {
    aparencia.apply(control.value, true)
    companhia.settings.review()
    await dados.set('theme', control.value)
  })
  const { dialog } = sheet('Aparência', control)
  dialog.addEventListener('close', () => window.dispatchEvent(new HashChangeEvent('hashchange')))
}

/** O nome, a voz e o olho de quem responde. */
function character() {
  const name = input({ value: persona.name(), maxlength: persona.LONGEST, placeholder: persona.DEFAULT, autocomplete: 'off' })
  const eye = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked: companhia.visible(), 'aria-label': 'Olho em todas as telas' })
  eye.addEventListener('change', () => companhia.settings.show(eye.checked).catch((error) => warn(error.message)))
  const voices = h('div', {})
  const save = async () => {
    if (name.value !== persona.name()) await persona.rename(name.value)
    companhia.settings.review()
    panel.close()
  }
  const panel = sheet('Sua IA', field('Nome', name, 'Vale nas próximas conversas deste celular. No computador, o nome fica em Configurações, Sua IA.'), voices,
    h('div', { class: 'lista' }, row({ title: 'Olho em todas as telas', detail: 'Arraste para onde preferir. Ele desvia dos botões.', end: h('span', { class: 'form-switch' }, eye) })),
    h('div', { class: 'acoes' }, button('Voltar o olho para o canto', () => companhia.settings.goHome()), button('Salvar', save, { kind: 'primary' })))
  panel.dialog.addEventListener('close', () => {
    ponte.voice && ponte.hush().catch(() => {})
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  })
  if (ponte.voice) ponte.voices().then((all) => all.length > 1 && voices.append(voiceChoice(all))).catch(() => {})
}

/** O Android não conta se uma voz é feminina, então a pessoa escolhe ouvindo. */
function voiceChoice(all) {
  const control = select([['', 'Automática'], ...all.map(({ name, female }, index) => [name, `Voz ${index + 1}${female ? ', feminina' : ''}`])], dados.get('voice') ?? '')
  control.addEventListener('change', async () => {
    await dados.set('voice', control.value)
    ponte.say(`Oi, eu sou a ${persona.name()}.`, control.value).catch(() => {})
  })
  return field('Voz', control, 'Ao escolher, ela fala uma frase para você ouvir.')
}
