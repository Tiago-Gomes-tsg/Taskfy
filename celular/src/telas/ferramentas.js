import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import { ponte } from '../ponte.js'
import * as saude from '../saude.js'
import { button, chips, h, icon, row, sheet, toast } from '../tela.js'
import { formatMoment } from '../tempo.js'
import * as testes from '../testes.js'

export const [title, tab, parent, still] = ['Ferramentas', 'mais', 'mais', true]
let part = 'health'
let device = 'here'

export function render(place) {
  const body = h('div', {})
  const pick = (key) => { part = key; draw() }
  const draw = () => {
    body.replaceChildren(chips('Parte das ferramentas', [['health', 'Saúde'], ['tests', 'Testes']], part, pick), part === 'health' ? health(draw) : tests())
  }
  draw()
  place.append(body)
}

// Saúde

const STATES = { bad: ['Problema', 'atrasada'], warn: ['Atenção', 'atencao'], ok: ['Certo', 'certo'], unknown: ['Sem dados', 'text-secondary'] }

function health(redraw) {
  const computers = conexao.peers().filter((peer) => peer.port)
  if (device !== 'here' && !computers.some((peer) => peer.id === device)) device = 'here'
  const box = h('div', { 'aria-live': 'polite' })
  const load = async () => {
    const wanted = device
    if (wanted === 'here' && !ponte.native) {
      box.replaceChildren(h('p', { class: 'text-secondary' }, 'A bateria, a memória e o espaço do celular só podem ser lidos no aplicativo instalado.'))
      return
    }
    box.replaceChildren(h('p', { class: 'text-secondary' }, 'Analisando…'))
    let shown
    try {
      const report = wanted === 'here' ? await saude.ofPhone() : await saude.ofComputer(wanted)
      shown = [
        h('h2', {}, report.summary), report.old && h('p', { class: 'text-secondary' }, `O aparelho não respondeu. Esta análise é de ${formatMoment(report.at)}.`),
        h('div', { class: 'lista' }, report.checks.map((check) => row({
          title: check.title, detail: [check.value, check.advice].filter(Boolean).join('. '),
          end: h('span', { class: `estado ${STATES[check.state]?.[1] ?? ''}` }, STATES[check.state]?.[0] ?? '') }))),
      ]
    } catch (error) {
      shown = [h('p', { role: 'alert' }, error.message)]
    }
    if (wanted === device) box.replaceChildren(...shown.filter(Boolean), button('Analisar de novo', load, { icon: 'restore', class: 'btn btn-secondary w-100' }))
  }
  load()
  return h('div', {}, computers.length > 0 && chips('Aparelho', [['here', 'Este celular'], ...computers.map((peer) => [peer.id, peer.name])], device, (key) => { device = key; redraw() }), box)
}

// Testes

const MEASURES = [
  ['cpu', 'Processador', 'Velocidade de cálculo com um núcleo e com todos. Leva 4 segundos.', 'timer', testes.cpu],
  ['storage', 'Armazenamento', 'Grava e lê um arquivo de 64 MB, que é apagado no fim.', 'drive', testes.storage],
  ['network', 'Internet', 'Usa o serviço público da Cloudflare. Pode gastar mais de 100 MB do seu plano.', 'download', testes.network],
]
const SENSES = [
  ['Tela', 'Cores cheias para achar pontos mortos e manchas.', 'image', testes.screen],
  ['Toque', 'Pinte a tela toda para achar partes que não respondem.', 'check', testes.touch],
  ['Som', 'Toca de um lado e do outro.', 'music', testes.sound],
  ['Microfone', 'Mostra o volume que ele capta. Nada é gravado.', 'notification', testes.microphone],
  ['Câmera', 'Mostra a imagem ao vivo, na frente e atrás. Nada é gravado.', 'profile', testes.camera],
  ['Vibração', 'Vibra três vezes.', 'devices', testes.vibration],
  ['Movimento', 'Mostra se o celular percebe quando você o inclina.', 'restore', testes.motion],
]

function tests() {
  const saved = dados.get('tests', {})
  return h('div', {}, h('h2', { class: 'secao' }, 'Medir'),
    h('div', { class: 'lista' }, MEASURES.map(([key, name, about, image, run]) => {
      const detail = h('span', {}, saved[key] ? `${saved[key].text} (${formatMoment(saved[key].at)})` : about)
      return row({ name: image, title: name, detail, onclick: async () => {
        const before = detail.textContent
        detail.textContent = 'Testando…'
        try {
          const text = await run()
          await dados.set('tests', { ...dados.get('tests', {}), [key]: { text, at: dados.utcNow() } })
          detail.textContent = `${text} (agora)`
        } catch (error) {
          detail.textContent = before
          throw error
        }
      } })
    })),
    h('h2', { class: 'secao' }, 'Ver, ouvir e tocar'),
    h('div', { class: 'lista' }, SENSES.map(([name, about, image, run]) => row({ name: image, title: name, detail: about, onclick: () => run({ sheet, toast, button, h, icon }) }))))
}
