import * as conexao from '../conexao.js'
import * as dados from '../dados.js'
import * as estudos from '../estudos.js'
import { button, count, empty, h, icon, iconButton, longList, row, sheet, toast } from '../tela.js'
import { ask } from './deveres.js'
import { details } from './arquivos.js'

export const tab = 'estudar'
export const parent = (course) => (course === undefined ? 'cadernos' : 'materiais')
export const title = (...course) => (course.length ? course.join(' › ') || 'Sem curso' : 'Materiais')
const ICONS = { video: 'play', music: 'music', image: 'image', book: 'book', document: 'copy' }

export function render(place, ...course) {
  const all = estudos.courses()
  if (!all.length) {
    return void place.append(empty('folder', 'Nenhum material ainda',
      'No computador, abra Cadernos, Materiais e escolha uma pasta para vídeos, fotos, prints e documentos. As aulas aparecem aqui em ordem.',
      !conexao.peers().length && button('Conectar o computador', () => { location.hash = '#/aparelhos' }, { icon: 'devices' })))
  }
  if (!course.length) {
    return void place.append(h('div', { class: 'lista' }, all.map(([name, items]) => {
      const lessons = items.filter((item) => item.kind === 'video')
      const seen = lessons.filter((item) => item.seen_at).length
      return row({ name: 'folder', title: name.replaceAll('/', ' › ') || 'Sem curso', end: icon('right', 20),
        detail: lessons.length ? `${seen} de ${count(lessons.length, 'aula vista', 'aulas vistas')}` : count(items.length, 'arquivo', 'arquivos'),
        onclick: () => { location.hash = `#/materiais/${encodeURIComponent(name)}` } })
    })))
  }
  const items = all.find(([name]) => name === course.join('/'))?.[1] ?? []
  place.append(longList(items, (item) => h('div', { class: 'd-flex align-items-center' },
    row({ name: item.seen_at ? 'check' : ICONS[item.kind] ?? 'folder', title: estudos.titleOf(item), detail: about(item), onclick: () => open(item) }),
    iconButton(`Opções de ${estudos.titleOf(item)}`, 'more', () => options(item)))))
}

function about(item) {
  const notebook = dados.find(item.notebook_id)
  return [item.seen_at ? 'Visto' : item.stopped_at > 0 && `Parou em ${estudos.momentText(item.stopped_at)}`, notebook && `Caderno ${notebook.name}`,
    !estudos.forAi(item) && 'Só para mim'].filter(Boolean).join(' · ')
}

export const fileOf = async (item) => (item.sha256 ? (await conexao.library()).find((file) => file.sha256 === item.sha256) : undefined)

async function open(item) {
  if (item.kind === 'video') return void (location.hash = `#/aula/${item.uid}`)
  const file = await fileOf(item)
  if (!file) return toast('Este arquivo está em um aparelho que ainda não mandou a lista. Atualize em Arquivos.')
  details(file, [file])
}

function options(item) {
  const act = (run) => async () => {
    panel.close()
    await run()
  }
  const allowed = estudos.forAi(item)
  const file = async () => {
    const found = await fileOf(item)
    if (found) details(found, [found])
    else toast('Este arquivo está em um aparelho que ainda não mandou a lista. Atualize em Arquivos.')
  }
  const panel = sheet(estudos.titleOf(item), h('div', { class: 'lista' },
    row({ name: 'check', title: item.seen_at ? 'Marcar como não visto' : 'Marcar como visto', onclick: act(() => estudos.markSeen(item.uid, !item.seen_at)) }),
    row({ name: 'calendar', title: 'Marcar dever de casa', onclick: act(() => ask({ notebook: item.notebook_id, material: item.kind === 'video' ? item : null })) }),
    row({ name: allowed ? 'lock' : 'agent', title: allowed ? 'Deixar só para mim' : 'Liberar para a IA',
      detail: allowed ? 'A IA deixa de usar este material' : 'A IA pode usar o texto deste material', onclick: act(() => estudos.setForAi(item, !allowed)) }),
    row({ name: 'download', title: 'Ver o arquivo', detail: 'Baixar para assistir sem o computador', onclick: act(file) })),
  h('p', { class: 'dica mt-3' }, 'Para a IA entender a fala de uma aula, use a opção Usar em um caderno, no computador.'))
}
