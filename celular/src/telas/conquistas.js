// O que qualquer área precisa para mostrar as conquistas dela: a lista, o aviso de uma nova e o desfazer.
import * as conquistas from '../conquistas.js'
import { parse } from '../tempo.js'
import { button, card, confirm, field, h, icon, iconButton, input, row, select, sheet, textarea, toast } from '../tela.js'

const star = (won) => h('span', { style: `color:var(--${won ? 'primary' : 'muted'})` }, icon(won ? 'star_full' : 'star'))
const dayText = (moment) => parse(moment)?.toLocaleDateString('pt-BR') ?? ''
const number = (text) => (String(text).trim() ? Number(String(text).trim().replace(',', '.')) : 0)
const decimal = (value = '') => input({ type: 'text', inputmode: 'decimal', value: value === '' ? '' : String(value).replace('.', ',') })

/** Pede o número certo quando a conquista veio de um errado. `done` roda depois. */
export async function askUndo(item, done) {
  const finish = async (value) => {
    await conquistas.undo(item, value)
    toast('Conquista desfeita.')
    await done()
  }
  if (!item.fix) return (await confirm(`Desfazer ${item.title}?`, item.undo, 'Desfazer')) && finish()
  const right = decimal(item.fix.value)
  const panel = sheet('Desfazer conquista', form('Desfazer', async () => { await finish(number(right.value)); panel.close() },
    h('p', {}, h('strong', {}, item.title)), h('p', {}, item.undo), field(item.fix.label, right)))
}

/** O aviso do que acabou de ser ganho, com o desfazer à mão. */
export const newsCard = (items, done, close) => h('section', { class: 'cartao', role: 'status' },
  h('div', { class: 'd-flex align-items-center gap-2' }, star(true),
    h('h2', { class: 'flex-fill m-0' }, items.length === 1 ? 'Conquista nova' : `${items.length} conquistas novas`), iconButton('Fechar o aviso', 'close', close)),
  items.map((item) => h('div', { class: 'd-flex align-items-center gap-2 mt-2' },
    h('div', { class: 'flex-fill' }, h('strong', { class: 'd-block' }, item.title), h('span', { class: 'text-secondary' }, item.detail)),
    item.undo && button('Desfazer', () => askUndo(item, done)))))

/** As metas e as conquistas de uma área. `done` roda depois de cada mudança e redesenha a tela. */
export function achievementList(area, done) {
  const [earned, waiting] = [conquistas.earned(area), conquistas.waiting(area)]
  return [
    card(h('h2', {}, 'Metas'),
      !waiting.length && h('p', { class: 'text-secondary' }, 'Crie uma meta e ela vira conquista quando você chegar lá.'),
      waiting.map((item) => row({
        picture: star(false), title: item.title, end: icon('right', 20), onclick: () => openGoal(item, done),
        detail: [item.detail && h('span', { class: 'd-block' }, item.detail),
          !item.byHand && h('progress', { class: 'progresso', max: 1, value: item.progress, 'aria-label': item.progressText }), item.progressText],
      })),
      button('Nova meta', () => newGoal(area, done), { icon: 'plus', class: 'btn btn-secondary w-100 mt-2' })),
    h('h2', { class: 'secao' }, `Conquistas  ${earned.length}`),
    earned.length ? h('div', { class: 'lista' }, earned.slice(0, 60).map((item) => row({
      picture: star(true), title: item.title, detail: `${item.detail}${item.detail ? '. ' : ''}${dayText(item.earned_at)}`,
      ...((item.undo || item.uid) && { end: icon('right', 20), onclick: () => openWon(item, done) }),
    }))) : h('p', { class: 'text-secondary' }, 'Nenhuma ainda.'),
  ]
}

const removal = (item, done, close) => button('Excluir', async () => {
  if (!(await confirm(`Excluir ${item.title}?`, 'Ela sai da lista em todos os seus aparelhos.', 'Excluir'))) return
  await conquistas.remove(item.uid)
  close()
  await done()
}, { kind: 'danger', icon: 'delete' })

function openGoal(item, done) {
  const panel = sheet(item.title, h('p', {}, item.detail), h('p', { class: 'text-secondary' }, item.progressText),
    h('div', { class: 'acoes' }, removal(item, done, () => panel.close()),
      item.byHand && button('Consegui', async () => { await conquistas.give(item.uid); panel.close(); await done() }, { kind: 'primary', icon: 'check' })))
}

function openWon(item, done) {
  const panel = sheet(item.title, h('p', {}, item.detail), h('p', { class: 'text-secondary' }, dayText(item.earned_at)),
    h('div', { class: 'acoes' }, item.uid && removal(item, done, () => panel.close()),
      item.undo && button('Desfazer', () => { panel.close(); return askUndo(item, done) }, { icon: 'restore' })))
}

function newGoal(area, done) {
  const measures = conquistas.measures(area)
  const what = select([...measures.map((item) => [item.key, item.title]), ['', 'Outra, que eu mesmo marco']], measures[0]?.key ?? '')
  const place = h('div', {})
  const title = input({ maxlength: 80 })
  let [subject, target, detail] = []
  const ask = () => {
    const measure = measures.find((item) => item.key === what.value)
    const subjects = measure?.subjects?.()
    subject = subjects && select(subjects.map((name) => [name, name]), subjects[0])
    target = measure && decimal()
    detail = !measure && textarea({ maxlength: 300 })
    const now = h('p', { class: 'text-secondary' })
    const tell = () => { now.textContent = `Hoje: ${conquistas.numberText(measure.value(subject?.value ?? ''))} ${measure.unit}` }
    if (measure) tell()
    subject?.addEventListener('change', tell)
    title.placeholder = measure ? 'Vazio usa a própria meta' : 'Ex.: Primeira barra fixa'
    place.replaceChildren(...[subject && field('De qual', subject), measure && field(`Chegar a${measure.unit ? `, em ${measure.unit}` : ''}`, target),
      measure && now, detail && field('O que fazer para ganhar', detail)].filter(Boolean))
  }
  what.addEventListener('change', ask)
  ask()
  const panel = sheet('Nova meta', form('Criar', async () => {
    const measure = measures.find((item) => item.key === what.value)
    const amount = measure ? number(target.value) : 1
    await conquistas.create({
      area, measure: what.value, target: amount, subject: subject?.value ?? '', detail: detail?.value ?? '',
      title: title.value.trim() || (measure ? `${subject?.value || measure.title}: ${conquistas.numberText(amount)} ${measure.unit}` : ''),
    })
    panel.close()
    await done()
  }, field('O que contar', what), place, field('Nome', title)))
}

const form = (text, save, ...content) => h('form', { onsubmit: (event) => event.preventDefault() }, content,
  h('div', { class: 'acoes' }, button(text, save, { kind: 'primary', type: 'submit' })))
