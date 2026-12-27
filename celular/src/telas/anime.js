import * as anime from '../anime.js'
import * as dados from '../dados.js'
import { byName } from '../ordem.js'
import ready from '../sugestoes.json'
import { button, confirm, count, cover, empty, field, h, iconButton, input, longList, row, sheet, toast } from '../tela.js'

export const tab = 'mais'
export const parent = (uid) => (dados.find(uid) ? 'anime' : 'mais')
export const title = (uid) => dados.find(uid)?.title ?? 'Anime'
export const actions = (uid) => {
  const series = dados.find(uid)
  return series ? iconButton('Opções da série', 'more', () => options(series)) : iconButton('Adicionar série', 'plus', () => add())
}
// Cada série procura episódios novos uma vez por abertura do aplicativo.
const checked = new Set()

export function render(place, uid) {
  const series = dados.find(uid)
  if (series) return renderEpisodes(place, series)
  const all = dados.list('anime').sort((a, b) => byName(a.title, b.title))
  if (!all.length) place.append(empty('play', 'Nenhuma série', 'Cole o link de uma playlist, de um serviço oficial ou do seu servidor Jellyfin.', button('Colar um link', () => add(), { kind: 'primary', icon: 'plus' })))
  else {
    const waiting = new Map()
    for (const { series_id, watched_at } of dados.list('episode')) {
      const [total, left] = waiting.get(series_id) ?? [0, 0]
      waiting.set(series_id, [total + 1, left + !watched_at])
    }
    place.append(h('div', { class: 'lista' }, all.map((item) => {
      const [total, left] = waiting.get(item.uid) ?? [0, 0]
      return row({ picture: cover(item.cover_url, undefined, 'book', item.kind === 'jellyfin' ? item.url : 'https://nenhum.invalid'), title: item.title, detail: total ? `${count(total, 'episódio', 'episódios')}, ${left} para ver` : 'Toque para buscar os episódios', onclick: () => { location.hash = `#/anime/${item.uid}` } })
    })))
  }
  const present = new Set(all.map((item) => item.url))
  const missing = ready.playlists.filter(([, id]) => !present.has(`youtube:playlist:${id}`))
  if (missing.length) {
    place.append(h('h2', { class: 'secao' }, 'Séries grátis e oficiais no YouTube'), h('div', { class: 'lista' }, missing.map(([name, id, about]) =>
      row({ name: 'plus', title: name, detail: about, onclick: async () => {
        const [added] = await anime.add(`https://www.youtube.com/playlist?list=${id}`)
        location.hash = `#/anime/${added}`
      } }))))
  }
  place.append(h('h2', { class: 'secao' }, 'Onde assistir'), h('div', { class: 'lista' }, ready.services.map(([name, url, about]) =>
    row({ name: 'right', title: name, detail: about, onclick: () => { window.open(url, '_blank', 'noopener') } }))))
}

function add() {
  const address = input({ inputmode: 'url', autocapitalize: 'none', autocomplete: 'off', placeholder: 'https://' })
  const username = input({ autocapitalize: 'none', autocomplete: 'off' })
  const password = input({ type: 'password', autocomplete: 'off' })
  const save = async () => {
    const added = await anime.add(address.value, username.value, password.value)
    panel.close()
    if (!added.length) toast('Tudo deste servidor já está na sua lista.')
    else if (added.length === 1) location.hash = `#/anime/${added[0]}`
    else toast(`${added.length} títulos adicionados.`)
  }
  const panel = sheet('Adicionar série', field('Link', address, 'Playlist ou vídeo do YouTube, página da série em um serviço oficial ou endereço do seu Jellyfin.'),
    h('details', { class: 'mb-3' }, h('summary', { class: 'py-2' }, 'É o meu servidor Jellyfin'), field('Usuário', username), field('Senha', password, 'O Taskfy usa a senha uma vez para entrar e não a guarda.')),
    button('Adicionar', save, { kind: 'primary', class: 'btn btn-primary w-100' }))
}

function options(series) {
  const name = input({ value: series.title, maxlength: 200 })
  const total = series.kind === 'service' && input({ type: 'number', min: 1, max: 2000, inputmode: 'numeric', value: anime.episodesOf(series.uid).length })
  const save = async () => {
    if (!name.value.trim()) throw new Error('Informe o título.')
    if (total) await anime.setEpisodeCount(series, Number(total.value))
    if (name.value.trim() !== series.title) await dados.save(series.uid, 'anime', { title: name.value.trim() })
    panel.close()
  }
  const remove = async () => {
    if (!(await confirm('Remover série?', 'Ela sai da lista em todos os aparelhos, com o que você já viu.', 'Remover'))) return
    panel.close()
    location.hash = '#/anime'
    await anime.remove(series)
  }
  const panel = sheet('Opções da série', field('Título', name), total && field('Quantos episódios há', total, 'O serviço não informa esse número.'),
    h('div', { class: 'acoes' }, button('Remover', remove, { kind: 'danger', icon: 'delete' }), button('Salvar', save, { kind: 'primary' })))
}

export function signIn(server) {
  const username = input({ autocapitalize: 'none', autocomplete: 'off' })
  const password = input({ type: 'password', autocomplete: 'off' })
  const panel = sheet('Entrar no Jellyfin', h('p', { class: 'text-break text-secondary' }, server), field('Usuário', username), field('Senha', password, 'O Taskfy usa a senha uma vez para entrar e não a guarda.'),
    button('Entrar', async () => {
      await anime.signIn(server, username.value.trim(), password.value)
      panel.close()
      checked.clear()
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    }, { kind: 'primary', class: 'btn btn-primary w-100' }))
}

function renderEpisodes(place, series) {
  const episodes = anime.episodesOf(series.uid)
  const status = h('p', { class: 'dica', role: 'status' })
  const open = (episode) => {
    const address = anime.outside(series, episode)
    if (address) window.open(address, '_blank', 'noopener')
    else location.hash = `#/assistir/${episode.uid}`
  }
  const next = episodes.find((episode) => !episode.watched_at)
  if (next) place.append(button(`Assistir: ${next.title}`, () => open(next), { kind: 'primary', icon: 'play', class: 'btn btn-primary w-100 mb-2 text-break' }))
  place.append(status, longList(episodes, (episode) => h('div', { class: `tarefa${episode.watched_at ? ' feita' : ''}` },
    h('input', { type: 'checkbox', class: 'form-check-input m-0 ms-3 me-3', style: 'width:28px;height:28px;flex:none', checked: Boolean(episode.watched_at), 'aria-label': `Visto: ${episode.title}`, onchange: (event) => anime.mark(episode.uid, event.target.checked) }),
    row({ title: episode.title, detail: `Episódio ${episode.number}${episode.position_ms ? ', começado' : ''}`, onclick: () => open(episode) }))))
  if (checked.has(series.uid) || series.kind === 'service') return
  checked.add(series.uid)
  status.textContent = 'Procurando episódios novos…'
  anime.refresh(series).then(() => { status.textContent = '' }, (error) => {
    status.textContent = error.message
    if (error.server) status.after(button('Entrar no Jellyfin', () => signIn(error.server), { class: 'btn btn-secondary w-100 mb-3' }))
  })
}
