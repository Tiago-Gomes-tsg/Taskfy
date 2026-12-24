import { fold } from '../adicionar.js'
import * as conexao from '../conexao.js'
import { ponte } from '../ponte.js'
import { store } from '../receber.js'
import { button, chips, confirm, empty, formatSize, h, iconButton, input, longList, row, sheet, toast, warn } from '../tela.js'
import { play } from './musica.js'

export const title = 'Arquivos'
export const actions = () => [
  conexao.peers().length > 0 && iconButton('Atualizar', 'restore', () => conexao.sync()),
  iconButton('Adicionar arquivos deste celular', 'plus', add),
]
const KINDS = { book: ['Livros', 'book'], music: ['Músicas', 'music'], video: ['Vídeos', 'play'], image: ['Imagens', 'image'], document: ['Documentos', 'copy'], other: ['Outros', 'folder'] }
let kind = 'all'
let search = ''

/** Copia para o Taskfy arquivos escolhidos na memória do celular. Os originais ficam onde estão. */
function add() {
  const chosen = h('input', { type: 'file', multiple: true })
  chosen.addEventListener('change', async () => {
    const files = [...chosen.files]
    if (!files.length) return
    const status = h('p', { role: 'status' })
    const panel = sheet('Adicionar arquivos', status)
    let done = 0
    try {
      for (const file of files) {
        const tell = (percent) => { status.textContent = `${file.name}, ${percent}%` }
        tell(0)
        await store(file, file.name, tell)
        done += 1
      }
      toast(done === 1 ? 'Arquivo adicionado.' : `${done} arquivos adicionados.`)
    } catch (error) { warn(error.message) }
    panel.close()
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  })
  chosen.click()
}

export async function render(place) {
  const items = await conexao.library()
  if (!items.length) {
    const linked = conexao.peers().length > 0
    return void place.append(empty('folder', 'Nenhum arquivo ainda',
      linked ? 'No computador, abra Arquivos e escolha as pastas que quer ver aqui.' : 'Conecte este celular ao computador para ver os arquivos dele.',
      !linked && button('Conectar', () => { location.hash = '#/aparelhos' }, { kind: 'primary', icon: 'devices' })))
  }
  const list = h('div', {})
  const draw = () => {
    const words = fold(search).split(/\s+/).filter(Boolean)
    const found = items.filter((item) => (kind === 'all' || (kind === 'here' ? conexao.isHere(item) : item.kind === kind)) && words.every((word) => fold(item.title).includes(word)))
    list.replaceChildren(found.length
      ? longList(found, (item) => row({
        name: KINDS[item.kind]?.[1] ?? 'folder', title: item.title, detail: `${conexao.places(item).join(' e ')} · ${formatSize(item.size)}`, onclick: () => details(item, items) }))
      : empty('search', 'Nada encontrado', 'Tente outras palavras ou outro tipo de arquivo.'))
  }
  const present = new Set(items.map((item) => item.kind))
  const choices = [['all', 'Todos'], ['here', 'Neste celular'], ...Object.entries(KINDS).filter(([key]) => present.has(key)).map(([key, [name]]) => [key, name])]
  const pick = (key) => {
    kind = key
    const next = chips('Tipo de arquivo', choices, kind, pick)
    bar.replaceWith(next)
    bar = next
    draw()
  }
  let bar = chips('Tipo de arquivo', choices, kind, pick)
  place.append(h('div', { class: 'mb-2' }, input({ type: 'search', placeholder: 'Procurar arquivo', 'aria-label': 'Procurar arquivo', value: search, oninput: (event) => { search = event.target.value; draw() } })), bar, list)
  draw()
}

const READABLE = /\.(epub|pdf|cbz|txt|md)$/i
const VIEWABLE = /\.(mp4|webm|m4v|jpe?g|png|webp|gif|bmp)$/i

export function details(item, items, changed = () => {}) {
  const here = conexao.isHere(item)
  const available = conexao.reachable(item)
  const opens = item.kind === 'music' || READABLE.test(item.name) || VIEWABLE.test(item.name)
  const open = async () => {
    if (item.kind === 'music') await play(items.filter((other) => other.kind === 'music'), item)
    else if (READABLE.test(item.name)) location.hash = `#/leitor/${item.sha256}`
    else await view(item)
    panel.close()
  }
  /** Faz uma cópia entre aparelhos contando quanto já foi. Fechar o painel não a interrompe. */
  const copy = async (doing, run, done) => {
    status.textContent = `${doing}…`
    const listening = await ponte.onProgress((step) => { if (step.id === item.sha256 && step.percent >= 0) status.textContent = `${doing}, ${step.percent}%` })
    try {
      await run()
      panel.close()
      toast(done)
    } catch (error) {
      throw new Error(`${error.message.replace(/\.$/, '')}. O que já passou é aproveitado na próxima tentativa.`, { cause: error })
    } finally {
      status.textContent = ''
      listening?.remove()
    }
  }
  const download = () => copy('Baixando', () => conexao.download(item), 'Arquivo baixado para este celular.')
  const send = (peer) => copy(`Enviando para ${peer.name}`, () => conexao.send(item, peer.id), `Enviado. Está em Arquivos, na pasta Baixados de ${peer.name}.`)
  const remove = async () => {
    if (!elsewhere && !(await confirm('Excluir a única cópia?', 'Nenhum outro aparelho seu tem este arquivo no Taskfy. O que estiver na galeria do celular continua lá.', 'Excluir'))) return
    await conexao.removeDownload(item)
    changed()
    panel.close()
    toast('Removido deste celular.')
  }
  const elsewhere = item.copies.some((copy) => copy.device !== 'here')
  const computers = conexao.peers().filter((peer) => peer.port && !item.copies.some((copy) => copy.device === peer.id))
  const status = h('p', { class: 'dica', role: 'status' })
  const panel = sheet(item.title,
    h('p', { class: 'mb-1' }, `Está em: ${conexao.places(item).join(' e ')}.`), h('p', { class: 'text-secondary' }, formatSize(item.size)),
    !available && h('p', {}, 'O aparelho que tem este arquivo está desligado ou fora de alcance.'),
    !opens && h('p', {}, here ? 'O Taskfy não abre este tipo de arquivo. Use outro aplicativo.' : 'O Taskfy não abre este tipo de arquivo. Baixe para abrir em outro aplicativo.'),
    status,
    h('div', { class: 'acoes mt-0' },
      opens && button(here ? 'Abrir' : 'Usar sem baixar', open, { kind: 'primary', icon: 'play', disabled: !available }),
      !here && button('Baixar para o celular', download, { icon: 'download', disabled: !available }),
      here && computers.map((peer) => button(`Enviar para ${peer.name}`, () => send(peer), { icon: 'upload' })),
      here && button('Abrir em outro aplicativo', () => ponte.deliver(item.sha256, 'view'), { icon: 'right' }),
      here && button('Compartilhar', () => ponte.deliver(item.sha256, 'share'), { icon: 'devices' }),
      here && button(elsewhere ? 'Remover do celular' : 'Excluir', remove, { kind: 'danger', icon: 'delete' })))
}

async function view(item) {
  const url = await conexao.urlOf(item)
  const media = item.kind === 'video' ? h('video', { src: url, controls: true, autoplay: true, playsinline: true }) : h('img', { src: url, class: 'imagem', alt: item.title })
  media.addEventListener('error', () => toast('Este celular não consegue mostrar este formato.'))
  const { dialog } = sheet(item.title, media)
  dialog.addEventListener('close', () => media.pause?.())
}
