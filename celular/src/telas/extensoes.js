// As extensões do Mihon que rodam no computador: os links, o que instalar e o que tirar.
import * as dados from '../dados.js'
import * as extensoes from '../extensoes.js'
import { button, confirm, empty, h, iconButton, input, longList, row, select, toast, warn } from '../tela.js'
import { addRepository } from './ler.js'

export const [title, tab, still] = ['Extensões', 'mais', true]
export const parent = (uid) => (dados.find(uid) ? `ler/${uid}` : 'ler')
export const actions = () => iconButton('Adicionar repositório', 'plus', () => addRepository())

const plain = (text) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
const DONE = { install: 'Extensão instalada', update: 'Extensão atualizada', uninstall: 'Extensão removida' }

export async function render(place, uid) {
  const repository = dados.find(uid)
  if (!repository) return void place.append(empty('book', 'Nenhum repositório do Mihon', 'Adicione o link de um repositório.', button('Adicionar repositório', () => addRepository(), { kind: 'primary', icon: 'plus' })))
  const wait = h('p', { class: 'dica', role: 'status' }, 'Lendo as extensões no computador. Na primeira vez leva alguns segundos…')
  const body = h('div', {})
  place.append(wait, body)
  let closed = false
  let computer
  const working = new Set()

  const load = async () => {
    try {
      computer ??= await extensoes.computerOf(repository.url)
      const found = await extensoes.work(computer.id, 'list')
      if (closed) return
      wait.remove()
      draw(found)
    } catch (error) {
      wait.remove()
      body.replaceChildren(empty('notification', 'Não consegui ler as extensões', error.message, button('Tentar de novo', () => { body.replaceChildren(wait); return load() })))
    }
  }

  const removeLink = async (link) => {
    if (!(await confirm('Remover este link?', `${link.name}. As extensões já instaladas continuam.`, 'Remover'))) return
    await extensoes.work(computer.id, 'remove_link', link.url)
    await load()
  }

  let [language, words] = [null, '']
  const draw = ({ links, extensions }) => {
    const codes = [...new Set(extensions.map((item) => item.language))].sort()
    language ??= ['pt-BR', 'pt'].find((code) => codes.includes(code)) ?? ''
    const filter = select([['', 'Todos os idiomas'], ['instaladas', 'Instaladas'], ...codes.map((code) => [code, code === 'all' ? 'Vários idiomas' : code])], language)
    const search = input({ type: 'search', placeholder: 'Procurar extensão', 'aria-label': 'Procurar extensão', value: words })
    filter.setAttribute('aria-label', 'Idioma das extensões')
    const list = h('div', {})
    const show = () => {
      const wanted = plain(words).split(/\s+/).filter(Boolean)
      const items = extensions.filter((item) => (!language || item.installed || item.language === language) && (language !== 'instaladas' || item.installed) && wanted.every((word) => plain(item.name).includes(word)))
      list.replaceChildren(items.length ? longList(items, line) : h('p', { class: 'dica' }, extensions.length ? 'Nenhuma extensão com este filtro.' : 'Os links adicionados não têm nenhuma extensão.'))
    }
    const change = async (item, action) => {
      working.add(item.package)
      show()
      try {
        await extensoes.work(computer.id, action, item.package)
        toast(`${DONE[action]}: ${item.name}`)
      } catch (error) {
        warn(error.message)
      }
      working.delete(item.package)
      if (!closed) await load()
    }
    const line = (item) => row({
      title: item.name, detail: [item.language, item.version, item.adult && 'conteúdo adulto'].filter(Boolean).join(', '),
      end: working.has(item.package) ? h('span', { class: 'girando', role: 'status', 'aria-label': 'Aguarde' }) : h('span', { class: 'acoes mt-0' },
        item.installed && item.has_update && button('Atualizar', () => change(item, 'update'), { kind: 'primary' }),
        item.installed ? button('Remover', () => change(item, 'uninstall')) : button('Instalar', () => change(item, 'install'), { kind: 'primary' })) })
    filter.addEventListener('change', () => { language = filter.value; show() })
    search.addEventListener('input', () => { words = search.value; show() })
    show()
    body.replaceChildren(
      h('h2', { class: 'secao' }, 'Links'), h('div', { class: 'lista' }, links.map((link) => row({ title: link.name, detail: link.url, end: iconButton('Remover este link', 'delete', () => removeLink(link)) }))),
      h('h2', { class: 'secao' }, 'Extensões'), h('div', { class: 'mb-3' }, search), h('div', { class: 'mb-3' }, filter), list,
      button('Ver as fontes instaladas', () => { location.hash = `#/ler/${uid}` }, { class: 'btn btn-secondary w-100 mt-3' }))
  }
  load()
  return () => { closed = true }
}
