import * as ameaca from '../ameaca/modo.js'
import { volume } from '../ameaca/som.js'
import * as aparencia from '../aparencia.js'
import * as avisos from '../avisos.js'
import * as chamada from '../chamada.js'
import * as companhia from '../companhia.js'
import * as conexao from '../conexao.js'
import * as contas from '../contas.js'
import * as dados from '../dados.js'
import * as google from '../google.js'
import * as perfil from '../perfil.js'
import * as persona from '../persona.js'
import * as ligacao from '../ligacao.js'
import { ponte } from '../ponte.js'
import { button, count, field, h, icon, input, row, select, sheet, warn } from '../tela.js'
import { isPublic, PHONE_APP, RELEASES, version } from '../versao.js'
import * as voz from '../voz/voz.js'
import * as conta from './conta.js'

export const title = 'Mais'
export const actions = () => version && button(`Versão ${version}`, about)

function about() {
  const visit = (url) => () => window.open(url, '_blank', 'noopener')
  sheet(`Taskfy ${version}`,
    h('p', {}, 'Esta é a versão deste celular. A do computador tem outro número e aparece no pé da barra lateral dele. Atualize os dois juntos.'),
    h('p', { class: 'dica' }, isPublic ? 'O arquivo novo instala por cima deste e mantém os seus dados.'
      : 'Este aplicativo foi gerado à parte. O da página do projeto só instala por cima se tiver a mesma assinatura.'),
    h('div', { class: 'acoes' }, button('Ver o que mudou', visit(RELEASES)), button('Baixar a mais nova', visit(PHONE_APP), { kind: 'primary' })))
}

export function render(place) {
  const go = (page) => () => { location.hash = `#/${page}` }
  const newOffer = contas.offers().find((offer) => offer.wanted === null)
  const linked = conexao.peers().length
  const computers = conexao.peers().filter((peer) => peer.port)
  // Com mais de um computador, a página de controle deixa escolher.
  const remote = go(computers.length === 1 ? `aovivo/${computers[0].id}` : 'controle')
  place.append(...[
    h('div', { class: 'lista' }, row({ picture: conta.avatar(), title: perfil.name() || 'Sua conta', detail: newOffer ? `${newOffer.peer.name} pode passar as suas contas` : conta.describe(), onclick: go('conta') })),
    h('div', { class: 'lista' },
      row({ name: 'agent', title: 'Agente', detail: `Converse com a ${persona.name()}, daqui ou do computador`, onclick: go('agente') }),
      row({ name: 'tv', title: 'Tela do computador', detail: 'Veja e use com o dedo, o mouse e o teclado', onclick: remote }),
      row({ name: 'devices', title: 'Controlar o computador', detail: 'Janelas, programas, som e desligar', onclick: go('controle') })),
    linked > 0 && h('h2', { class: 'secao' }, 'No computador'),
    linked > 0 && h('div', { class: 'lista' },
      row({ name: 'phone', title: 'Celular e computador', detail: ligacao.on() ? 'Ligados mesmo com o aplicativo fechado' : 'Ligação, copiar e colar e achar o celular', onclick: go('ligacao') }),
      row({ name: 'routine', title: 'Rotinas', detail: 'Um toque prepara o computador e a casa', onclick: go('rotinas') }),
      row({ name: 'broadcast', title: 'Discord e OBS', detail: 'Microfone, cenas e gravação', onclick: go('transmissao') }),
      row({ name: 'lamp', title: 'Casa', detail: 'Luzes, tomadas e TV', onclick: go('casa') }),
      row({ name: 'gamepad', title: 'Jogos da Steam', detail: 'Abrem no computador', onclick: go('jogos') }),
      row({ name: 'image', title: 'Papel de parede', detail: 'Wallpaper Engine', onclick: go('papeis') })),
    h('h2', { class: 'secao' }, 'Lazer'),
    h('div', { class: 'lista' },
      row({ name: 'globe', title: 'Mundo', detail: 'Aviões, navios, satélites e tempo ao vivo', onclick: go('mundo') }),
      row({ name: 'book', title: 'Estante', detail: 'Livros, mangás e quadrinhos em pastas', onclick: go('estante') }),
      row({ name: 'search', title: 'Repositórios de leitura', detail: 'Procurar e ler mais títulos', onclick: go('ler') }),
      row({ name: 'music', title: 'Música', onclick: go('musica') }),
      row({ name: 'headphones', title: 'Spotify', onclick: go('spotify') }),
      row({ name: 'play', title: 'Anime', onclick: go('anime') }),
      row({ name: 'camera', title: 'Câmera', detail: 'Fotos e vídeos com filtros', onclick: go('camera') })),
    h('h2', { class: 'secao' }, 'Organização'),
    h('div', { class: 'lista' },
      row({ name: 'google', title: 'Agenda e e-mails', detail: google.connected() ? 'Google conectado' : 'Os compromissos e os e-mails importantes do Google', onclick: go('agenda') }),
      row({ name: 'schedule', title: 'Cronograma', detail: 'Rotina, estudos e sequências', onclick: go('cronograma') }),
      row({ name: 'dumbbell', title: 'Academia', detail: 'Treinos, séries e evolução', onclick: go('academia') }),
      row({ name: 'wallet', title: 'Finanças', detail: 'Gastos, contas, metas e patrimônio', onclick: go('financas') }),
      row({ name: 'branch', title: 'GitHub', detail: 'Projetos, tarefas e avisos', onclick: go('github') }),
      row({ name: 'timer', title: 'Foco', detail: dados.get('focus') && 'Sessão aberta', onclick: go('foco') }),
      row({ name: 'calendar', title: 'Calendário', onclick: go('calendario') }),
      row({ name: 'reports', title: 'Relatório', onclick: go('relatorio') }),
      row({ name: 'category', title: 'Categorias e prioridades', onclick: go('categorias') }),
      row({ name: 'delete', title: 'Lixeira', onclick: go('lixeira') })),
    h('h2', { class: 'secao' }, 'Este celular'),
    h('div', { class: 'lista' },
      row({ name: 'notification', title: 'Avisos de prazo', detail: avisos.choices().on ? `${avisos.choices().lead} minutos antes, mesmo com o Taskfy fechado` : 'Desligados', onclick: go('avisos') }),
      row({ name: 'home', title: 'Widgets', detail: 'O seu dia e os foguinhos na tela inicial do celular', onclick: go('widgets') }),
      row({ name: 'tools', title: 'Ferramentas', detail: 'Saúde dos aparelhos e testes', onclick: go('ferramentas') }),
      row({ name: 'shield', title: 'Segurança', detail: 'Proteção, senhas e trilha de estudo', onclick: go('seguranca') }),
      row({ name: 'devices', title: 'Aparelhos', detail: linked ? count(linked, 'aparelho conectado', 'aparelhos conectados') : 'Nenhum conectado', onclick: go('aparelhos') }),
      row({ name: 'image', title: 'Aparência', detail: aparencia.options.find(([key]) => key === aparencia.current())[1], onclick: themes }),
      row({ name: 'agent', title: 'Sua IA', detail: `${persona.name()}: nome, voz e olho`, onclick: character }),
      ponte.voice && row({ name: 'mic', title: 'Chamar por voz', detail: 'Dizer “Irmã Olho” com o Taskfy fora da tela', onclick: calling }),
      row({ name: 'gamepad', title: 'Modo ameaça', detail: ameaca.on() ? 'Ela se vira contra você de vez em quando' : 'Só quando você chama', onclick: threat })),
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
  const save = async () => {
    if (name.value !== persona.name()) await persona.rename(name.value)
    companhia.settings.review()
    panel.close()
  }
  const panel = sheet('Sua IA', field('Nome', name, 'Vale nas próximas conversas deste celular. No computador, o nome fica em Configurações, Sua IA.'),
    h('h3', { class: 'secao' }, 'Voz'), voiceControls(),
    h('p', { class: 'text-secondary' }, 'Feita dentro do Taskfy, sem internet e sem a voz do Android. Vale também no computador conectado.'),
    h('div', { class: 'lista' }, row({ title: 'Olho em todas as telas', detail: 'Arraste para onde preferir. Ele desvia dos botões.', end: h('span', { class: 'form-switch' }, eye) })),
    h('div', { class: 'acoes' }, button('Voltar o olho para o canto', () => companhia.settings.goHome()), button('Salvar', save, { kind: 'primary' })))
  panel.dialog.addEventListener('close', () => {
    voz.hush()
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  })
}

/** Ligar e desligar o microfone que espera a chamada. */
async function calling() {
  const state = await ponte.wakeState()
  const box = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked: state.on, 'aria-label': 'Esperar a chamada' })
  const progress = h('p', { class: 'dica', role: 'status' }, state.ready ? '' : `Ao ligar, o celular baixa o detector uma vez só: ${state.megabytes} MB. Prefira o Wi-Fi.`)
  const when = select(chamada.WHEN, state.when)
  when.addEventListener('change', () => ponte.wakeWhen(when.value).catch((error) => warn(error.message)))
  const spent = state.on ? chamada.spentText(await ponte.wakeSpent().catch(() => ({}))) : 'Aparece depois que você ligar.'
  const panel = sheet('Chamar por voz',
    h('p', {}, 'Diga “Irmã Olho”, espere ela abrir e faça a pergunta.'),
    h('div', { class: 'lista' }, row({ title: 'Esperar a chamada', detail: state.on && !state.running ? state.problem || 'Desligada agora. Abra o Taskfy de novo.' : state.on && state.resting ? `Descansando agora: ${state.resting.toLowerCase()}` : 'Um aviso fixo mostra que o microfone está ligado', end: h('span', { class: 'form-switch' }, box) }),
      row({ name: 'timer', title: 'Quanto gastou', detail: spent, onclick: () => ponte.settings('taskfy') }),
      !state.overlay && row({ name: 'devices', title: 'Deixar ela abrir sozinha', detail: 'Permita “Aparecer sobre outros aplicativos”. Sem isso, chega um aviso para você tocar', onclick: () => ponte.settings('overlay') }),
      row({ name: 'timer', title: 'Tirar o limite de bateria', detail: 'Para o Android não fechar a escuta', onclick: () => ponte.settings('battery') })),
    field('Quando ouvir', when, 'Com a tela apagada, a chamada só mostraria um aviso para tocar.'), progress, ...chamada.FACTS.map((text) => h('p', { class: 'text-secondary' }, text)))
  box.addEventListener('change', async () => {
    box.disabled = true
    if (box.checked && !state.ready) progress.textContent = await ponte.metered() ? 'Baixando o detector pelos dados do celular…' : 'Baixando o detector…'
    try {
      await ponte.wakeSet(box.checked)
      state.ready ||= box.checked
      progress.textContent = box.checked ? 'Pronto. Saia do Taskfy e chame.' : 'Desligada. O microfone não está ligado.'
    } catch (error) {
      box.checked = !box.checked
      progress.textContent = ''
      warn(error.message)
    }
    box.disabled = false
  })
  return panel
}

/** O jogo em que ela se vira contra a pessoa. */
function threat() {
  const wanted = h('input', { type: 'checkbox', role: 'switch', class: 'form-check-input', checked: ameaca.on(), 'aria-label': 'Aparecer sem avisar' })
  wanted.addEventListener('change', () => dados.set('threat', wanted.checked))
  const pace = select(Object.entries(ameaca.PACES).map(([key, [text]]) => [key, text]), ameaca.pace())
  pace.addEventListener('change', () => dados.set('threatPace', pace.value))
  const game = select([['', 'Sortear'], ...Object.entries(ameaca.GAMES).map(([key, [text]]) => [key, text])], ameaca.game())
  game.addEventListener('change', () => dados.set('threatGame', game.value))
  const loud = h('input', { type: 'range', class: 'form-range', min: 0, max: 100, step: 5, value: volume() })
  loud.addEventListener('change', () => dados.set('threatVolume', Number(loud.value)))
  const { close } = sheet('Modo ameaça',
    h('p', {}, 'De vez em quando ela se vira contra você e a tela vira um jogo de nave ou de música. O botão Voltar sai na hora, e nada do que você fazia se perde.'),
    h('div', { class: 'lista' }, row({ title: 'Aparecer sem avisar', end: h('span', { class: 'form-switch' }, wanted) })),
    field('Frequência', pace), field('Jogo', game), field('Volume dos sons', loud, 'Tem sons assustadores. Não muda o volume do celular.'),
    h('p', { class: 'text-secondary' }, 'Fica desativado durante foco, revisão, leitura, vídeo, treino, conversa e outras tarefas, com um aviso no canto. Com as animações do celular desligadas, só aparece quando você chama.'),
    h('div', { class: 'acoes' }, button('Provocar agora', () => {
      close()
      return ameaca.call(true)
    }, { kind: 'primary', icon: 'gamepad' })))
}

const TONES = [
  ['speed', 'Velocidade', 50, 200, (value) => `${value}%`],
  ['pitch', 'Tom', 0, 100, (value) => (value < 35 ? 'grave' : value > 65 ? 'agudo' : 'médio')],
  ['robot', 'Nível de robô', 0, 100, (value) => `${value}%`],
]

/** Velocidade, tom e nível de robô da voz dela, com o botão para ouvir. */
function voiceControls() {
  const now = voz.settings()
  const place = h('div', { class: 'controles-voz' })
  const lines = TONES.map(([key, name, min, max, shown]) => {
    const value = h('span', { class: 'text-secondary' }, shown(now[key]))
    const control = h('input', { type: 'range', class: 'form-range', min, max, step: 5, value: now[key], 'aria-label': `${name} da voz` })
    control.addEventListener('input', () => { value.textContent = shown(Number(control.value)) })
    control.addEventListener('change', () => voz.save({ [key]: Number(control.value) }).catch((error) => warn(error.message)))
    return { key, control, show: () => { value.textContent = shown(Number(control.value)) }, line: h('div', {}, h('div', { class: 'd-flex justify-content-between' }, h('span', {}, name), value), control) }
  })
  let speaking = ''
  const hear = h('button', { type: 'button', class: 'btn btn-secondary', onclick: () => play('usual') })
  const scare = h('button', { type: 'button', class: 'btn btn-secondary', onclick: () => play('threat') })
  const draw = () => {
    hear.replaceChildren(icon(speaking === 'usual' ? 'stop' : 'play', 20), speaking === 'usual' ? 'Calar' : 'Ouvir')
    scare.replaceChildren(icon(speaking === 'threat' ? 'stop' : 'gamepad', 20), speaking === 'threat' ? 'Calar' : 'No modo ameaça')
  }
  async function play(which) {
    if (speaking) {
      voz.hush()
      return
    }
    speaking = which
    draw()
    try {
      if (which === 'usual') await voz.say(`Olá. Eu sou a ${persona.name()}. Estou pronta para ajudar você.`)
      else await voz.say('Eu vejo tudo o que você faz. Você não vai escapar.', { threat: true, volume: (volume() || 45) / 100 })
    } catch (error) {
      warn(error.message)
    } finally {
      speaking = ''
      draw()
    }
  }
  draw()
  place.append(...lines.map(({ line }) => line), h('div', { class: 'acoes' }, hear, scare),
    button('Voltar ao normal', async () => {
      await voz.save(voz.USUAL)
      for (const { key, control, show } of lines) {
        control.value = voz.USUAL[key]
        show()
      }
    }))
  return place
}
