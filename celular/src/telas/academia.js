import '../academia.css'
import ready from '../../../taskfy/resources/academia.json'
import * as academia from '../academia.js'
import * as conquistas from '../conquistas.js'
import * as dados from '../dados.js'
import { button, card, chips, confirm, count, empty, field, h, icon, iconButton, input, row, select, sheet, textarea, toast, warn } from '../tela.js'
import { dayKey, formatDay } from '../tempo.js'
import { achievementList, newsCard } from './conquistas.js'
import { body as bodyParts, line } from './corpo.js'
import * as desenhos from './desenhos.js'

const VIEWS = [['treinar', 'Treinar'], ['treinos', 'Treinos'], ['exercicios', 'Exercícios'], ['evolucao', 'Evolução'], ['corpo', 'Corpo'], ['conquistas', 'Conquistas']]
export const [title, tab, still] = ['Academia', 'mais', true]
export const parent = (view = 'treinar') => (view === 'treinar' ? 'mais' : 'academia')

// O que a pessoa escolheu vale até o dia mudar, mesmo saindo da tela.
let day = ''
let picked = null // Treino escolhido à mão. Nulo segue o dia da semana.
let opened = null // Exercício aberto. Nulo abre o primeiro que falta.
let extras = []
let rest = null // { ends, most }: quando já dá para começar e, em uma faixa, até quando.
let won = [] // Conquistas no aviso do alto da tela.

const see = (view, uid = '') => { location.hash = `#/academia/${view}${uid && `/${uid}`}` }
const dayText = (key) => formatDay(new Date(`${key}T12:00`))

export function render(place, view = 'treinar', chosen = '') {
  let ticking
  let awake
  const body = h('div', {})
  const draw = () => {
    clearInterval(ticking)
    const parts = { treinar, treinos, exercicios, evolucao, corpo: () => bodyParts(draw), conquistas: () => achievementList('gym', done) }
    body.replaceChildren(...[news(), ...parts[view in names ? view : 'treinar']()].filter(Boolean))
  }
  /** Depois de registrar algo que pode dar uma conquista. */
  const done = async () => {
    const found = await conquistas.fresh('gym')
    if (found.length) won = found
    draw()
  }
  const news = () => {
    const still = won.length ? conquistas.earned('gym') : []
    won = won.map((item) => still.find(({ mark }) => mark === item.mark)).filter(Boolean)
    return won.length > 0 && newsCard(won, done, () => { won = []; draw() })
  }
  const names = Object.fromEntries(VIEWS)
  const parts = chips('Partes da academia', VIEWS, view, see)
  parts.classList.add('partes')
  place.append(parts, body)
  // O que chega do computador aparece, menos enquanto a pessoa digita.
  const stop = dados.onChange((source) => source === 'other' && !body.querySelector('input:focus, select:focus') && draw())
  // A parte escolhida pode estar fora da tela, à direita.
  requestAnimationFrame(() => parts.querySelector('[aria-pressed=true]')?.scrollIntoView({ block: 'nearest', inline: 'center' }))
  // O que veio de outro aparelho não é novidade aqui.
  conquistas.fresh('gym').then(() => view === 'conquistas' && draw())

  // Treinar

  function treinar() {
    if (day !== dayKey(new Date())) [day, picked, opened, extras] = [dayKey(new Date()), null, null, []]
    const mine = academia.exercises()
    if (!mine.length) {
      return [empty('dumbbell', 'Comece pelos seus exercícios', 'Escolha em uma lista pronta ou crie os seus. Depois monte os treinos da semana.',
        button('Escolher exercícios', () => pickReady(draw), { kind: 'primary', icon: 'plus' }))]
    }
    const all = academia.sets()
    const today = academia.today(all)
    const suggested = academia.workoutFor()
    const workout = picked === '' ? null : dados.find(picked) ?? suggested
    const planned = workout ? academia.items(workout.uid) : []
    const others = [...new Set([...today.map((item) => item.exercise_id), ...extras])]
      .filter((uid) => !planned.some((item) => item.exercise_id === uid))
      .map((uid) => ({ exercise_id: uid, exercise: dados.find(uid) })).filter((item) => item.exercise)
    const shown = [...planned, ...others].map((item) => ({ ...item, done: today.filter((set) => set.exercise_id === item.exercise_id) }))
    const missing = shown.find((item) => item.sets && item.done.length < item.sets)
    const open = shown.some((item) => item.exercise_id === opened) ? opened : (missing ?? shown.at(-1))?.exercise_id

    const picker = select([...academia.workouts().map((item) => [item.uid, item.name + (item.uid === suggested?.uid ? ' (hoje)' : '')]), ['', 'Treino livre']], workout?.uid ?? '')
    picker.setAttribute('aria-label', 'Treino')
    picker.addEventListener('change', () => { [picked, opened] = [picker.value, null]; picker.blur(); draw() })
    const week = academia.week(all)
    return [
      h('div', { class: 'mb-3' }, picker),
      ...(workout ? about(workout) : []),
      resting(),
      ...shown.map((item) => (item.exercise_id === open ? openCard(item, workout, all) : closedRow(item))),
      !shown.length && h('p', { class: 'text-secondary' }, 'Nenhum exercício aqui ainda.'),
      button('Outro exercício', addExtra, { icon: 'plus', class: 'btn btn-secondary w-100' }),
      h('p', { class: 'text-secondary text-center mt-3' }, week.sets
        ? `Esta semana: ${count(week.days, 'dia', 'dias')} e ${count(week.sets, 'série', 'séries')}` : 'Nenhuma série nesta semana ainda'),
    ]
  }

  const about = (workout) => [workout.about && h('p', { class: 'mb-2 text-break texto-livre' }, workout.about),
    academia.planText(workout) && h('p', { class: 'text-secondary mb-3' }, academia.planText(workout))]
  const restText = (exercise) => (exercise.rest_seconds ? `, descanso de ${academia.restText(exercise)}` : '')

  const progress = (item) => (item.sets ? `${item.done.length} de ${count(item.sets, 'série', 'séries')}` : item.done.length ? count(item.done.length, 'série', 'séries') : 'Nenhuma série')

  const closedRow = (item) => h('div', { class: 'lista mb-2' }, row({
    title: item.exercise.name, detail: progress(item),
    end: icon(item.sets && item.done.length >= item.sets ? 'check' : 'down'),
    onclick: () => { opened = item.exercise_id; draw() },
  }))

  function openCard({ exercise, exercise_id: uid, sets, reps, reps_max, done: made }, workout, all) {
    const last = academia.lastTime(uid, all)
    const entry = setEntry(exercise.kind, academia.guess(uid, reps ?? 0, all))
    const more = sets && !made.length ? academia.suggestion({ exercise_id: uid, sets, reps, reps_max }, all) : null
    const drawing = academia.drawingOf(exercise)
    const save = async () => {
      await academia.log(uid, ...entry.values(), workout?.uid ?? null)
      // Ao completar o planejado, o próximo exercício abre sozinho.
      opened = sets && made.length + 1 === sets ? null : uid
      startRest(exercise)
      await done()
    }
    return card(
      h('div', { class: 'd-flex align-items-center gap-2' }, photo(exercise),
        h('h2', { class: 'flex-fill m-0' }, exercise.name),
        iconButton(`Evolução de ${exercise.name}`, 'reports', () => see('evolucao', uid))),
      drawing && desenhos.strip(drawing, exercise.name),
      h('p', { class: 'text-secondary mb-1' }, progress({ sets, done: made }) + (sets ? `, meta de ${academia.goalText(exercise.kind, reps, reps_max)}` : '') + restText(exercise)),
      h('p', { class: 'mb-3' }, last ? `Última vez, ${dayText(last.day)}: ${academia.setsText(exercise.kind, last.sets)}` : 'Primeira vez'),
      exercise.notes && h('p', { class: 'mb-3 text-break texto-livre' }, exercise.notes),
      more && button(`Você completou tudo da última vez. Usar ${academia.weightText(more)}`, () => entry.setWeight(more), { icon: 'up', class: 'btn btn-secondary w-100 mb-3' }),
      made.length > 0 && h('div', { class: 'd-flex flex-wrap gap-2 mb-3' }, made.map((item, index) =>
        h('button', { type: 'button', class: 'opcao', 'aria-label': `Corrigir a ${index + 1}ª série: ${academia.setText(exercise.kind, item)}`, onclick: () => editSet(exercise, item) },
          `${index + 1}ª  ${academia.setText(exercise.kind, item)}`))),
      entry.element,
      button('Registrar série', save, { kind: 'primary', icon: 'check', class: 'btn btn-primary w-100 mt-3' }))
  }

  /** A foto pequena. Tocar mostra grande. */
  function photo(exercise) {
    const picture = academia.photoOf(exercise.uid)
    return picture && h('button', { type: 'button', class: 'foto', 'aria-label': `Ver a foto de ${exercise.name}`, onclick: () => sheet(exercise.name, h('img', { class: 'foto-grande', src: picture, alt: `Foto de ${exercise.name}` })) },
      h('img', { src: picture, alt: '' }))
  }

  function editLoad(exercise, now) {
    const weight = input({ type: 'text', inputmode: 'decimal', value: now ? academia.numberText(now) : '' })
    const panel = sheet(`Carga de ${exercise.name}`, h('form', { onsubmit: (event) => event.preventDefault() },
      field('Carga de hoje, em kg', weight, 'Ela entra na evolução. Se subir, vira conquista, e dá para desfazer.'),
      h('div', { class: 'acoes' }, button('Salvar', async () => { await academia.setLoad(exercise.uid, academia.toNumber(weight.value)); panel.close(); await done() }, { kind: 'primary', type: 'submit' }))))
  }

  function editSet(exercise, item) {
    const entry = setEntry(exercise.kind, item)
    const panel = sheet(exercise.name, entry.element, h('div', { class: 'acoes' },
      button('Apagar série', async () => { await academia.removeSet(item.uid); panel.close(); await done() }, { kind: 'danger', icon: 'delete' }),
      button('Salvar', async () => { await academia.changeSet(item, ...entry.values()); panel.close(); await done() }, { kind: 'primary' })))
  }

  function addExtra() {
    pickExercise('Outro exercício hoje', academia.exercises(), (uid) => {
      extras.push(uid)
      opened = uid
      draw()
    })
  }

  // Descanso

  function startRest(exercise) {
    const [least, most] = [exercise.rest_seconds, Math.max(exercise.rest_seconds, exercise.rest_max || 0)]
    rest = least ? { ends: Date.now() + least * 1000, most: Date.now() + most * 1000 } : null
    // Com a tela acesa a contagem não para e o aviso chega.
    if (rest && !awake) navigator.wakeLock?.request('screen').then((lock) => (rest ? (awake = lock) : lock.release())).catch(() => {})
  }

  function endRest() {
    rest = null
    awake?.release()
    awake = null
    draw()
  }

  function resting() {
    if (!rest) return null
    const clock = h('strong', { class: 'fs-3', role: 'timer' })
    const title = h('span', {}, 'Descanso ')
    const alarm = (text) => { navigator.vibrate?.([200, 100, 200]); toast(text) }
    const update = () => {
      // Em uma faixa, conta primeiro até o menor tempo e depois até o maior.
      if (rest.ends < rest.most && Date.now() >= rest.ends) {
        if (Date.now() - rest.ends < 5000) alarm('Já pode começar, se estiver pronto.')
        rest.ends = rest.most
        rest.ready = true
      }
      title.textContent = rest.ready ? 'Já pode começar. Até ' : 'Descanso '
      const left = Math.ceil((rest.ends - Date.now()) / 1000)
      clock.textContent = `${Math.floor(Math.max(0, left) / 60)}:${String(Math.max(0, left) % 60).padStart(2, '0')}`
      if (left > 0) return
      // Quem volta à tela muito depois não precisa do aviso.
      if (left > -5) alarm('Descanso terminado. Próxima série!')
      clearInterval(ticking)
      setTimeout(endRest)
    }
    update()
    ticking = setInterval(update, 250)
    return h('section', { class: 'cartao d-flex align-items-center gap-2 py-2', 'aria-label': 'Descanso' },
      icon('timer'), h('span', { class: 'flex-fill' }, title, clock),
      button('+30 s', () => { rest.ends += 30_000; rest.most += 30_000; update() }), button('Pular', endRest))
  }

  // Treinos

  function treinos() {
    const mine = academia.workouts()
    const add = button('Novo treino', () => editWorkout(), { icon: 'plus', kind: mine.length ? 'secondary' : 'primary', class: `btn btn-${mine.length ? 'secondary' : 'primary'} w-100` })
    if (!mine.length) return [empty('calendar', 'Monte os treinos da semana', 'Dê um nome, escolha os dias e coloque os exercícios. No dia certo ele já abre sozinho.', add)]
    return [...mine.map((workout) => {
      const inside = academia.items(workout.uid)
      return card(
        h('div', { class: 'd-flex align-items-center' }, h('div', { class: 'flex-fill' }, h('h2', { class: 'm-0' }, workout.name),
          h('span', { class: 'text-secondary' }, academia.daysOf(workout).map((number) => academia.WEEKDAYS[number]).join(', ') || 'Sem dia marcado')),
        iconButton(`Editar ${workout.name}`, 'edit', () => editWorkout(workout))),
        ...about(workout),
        inside.map((item, index) => row({
          title: `${index + 1}. ${item.exercise.name}`, detail: `${item.sets} × ${academia.goalText(item.exercise.kind, item.reps, item.reps_max)}${restText(item.exercise)}${item.exercise.notes ? `. ${item.exercise.notes}` : ''}`,
          end: icon('edit', 20), onclick: () => editItem(workout, item, index, inside.length),
        })),
        button('Exercício', () => addToWorkout(workout), { icon: 'plus', class: 'btn btn-secondary w-100 mt-2' }))
    }), add]
  }

  function editWorkout(workout) {
    const name = input({ value: workout?.name ?? '', maxlength: 60, required: true, placeholder: 'Ex.: Treino A' })
    const days = new Set(workout ? academia.daysOf(workout) : [])
    const text = textarea({ value: workout?.about ?? '', maxlength: academia.MAX_TEXT, placeholder: 'Ex.: foco em peito, com ombros leves' })
    const plans = academia.PLANS.map(([key, title, unit]) => [key, rangeEntry(`${title}, em ${unit}`, workout?.[key], workout?.[`${key}_max`])])
    const buttons = academia.WEEKDAYS.map((text, number) => h('button', {
      type: 'button', class: 'opcao', 'aria-pressed': String(days.has(number)),
      onclick: ({ currentTarget }) => {
        if (!days.delete(number)) days.add(number)
        currentTarget.setAttribute('aria-pressed', String(days.has(number)))
      },
    }, text))
    const remove = async () => {
      if (!(await confirm(`Excluir ${workout.name}?`, 'As séries que você já registrou continuam na evolução.', 'Excluir'))) return
      await academia.removeWorkout(workout.uid)
      panel.close()
      draw()
    }
    const save = async () => {
      await academia.saveWorkout(name.value, days, workout?.uid, { about: text.value, ...Object.fromEntries(plans.map(([key, entry]) => [key, entry.ends()])) })
      panel.close()
      draw()
    }
    const panel = sheet(workout ? 'Editar treino' : 'Novo treino', form(save, field('Nome', name),
      h('div', { class: 'form-label', id: 'dias-do-treino' }, 'Dias'),
      h('div', { class: 'd-flex flex-wrap gap-2 mb-3', role: 'group', 'aria-labelledby': 'dias-do-treino' }, buttons),
      field('Descrição', text), plans.map(([, entry]) => entry.element),
      workout && button('Excluir', remove, { kind: 'danger', icon: 'delete' })))
  }

  function addToWorkout(workout) {
    const inside = new Set(academia.items(workout.uid).map((item) => item.exercise_id))
    pickExercise(`Exercício em ${workout.name}`, academia.exercises().filter((item) => !inside.has(item.uid)), async (uid) => {
      const timed = dados.find(uid).kind === 'time'
      await academia.addItem(workout.uid, uid, 3, timed ? 60 : 10)
      draw()
      const added = academia.items(workout.uid)
      editItem(workout, added.at(-1), added.length - 1, added.length)
    })
  }

  function editItem(workout, item, index, total) {
    const timed = item.exercise.kind === 'time'
    const sets = input({ type: 'text', inputmode: 'numeric', value: item.sets })
    const reps = rangeEntry(timed ? 'Segundos em cada série' : 'Repetições em cada série', item.reps, item.reps_max)
    const run = (action) => async () => { await action(); panel.close(); draw() }
    const move = (text, name, step) => button(text, run(() => academia.moveItem(workout.uid, item.uid, step)), { icon: name, disabled: index + step < 0 || index + step >= total })
    const panel = sheet(item.exercise.name, form(run(() => academia.planItem(item.uid, academia.toNumber(sets.value), ...reps.ends())),
      field('Séries', sets), reps.element,
      h('div', { class: 'acoes' }, move('Subir', 'up', -1), move('Descer', 'down', 1)),
      button('Tirar do treino', run(() => academia.removeItem(item.uid)), { kind: 'danger', icon: 'close' })))
  }

  // Exercícios

  function exercicios() {
    const mine = academia.exercises()
    const buttons = h('div', { class: 'acoes mt-0 mb-3' }, button('Lista pronta', () => pickReady(draw), { icon: 'tasks' }), button('Criar o meu', () => editExercise(), { icon: 'plus' }),
      academia.misplaced().length > 0 && button('Arrumar grupos', () => fixGroups(draw), { icon: 'category' }))
    // Um grupo de uma versão mais nova do computador ainda aparece aqui.
    const groups = [...new Set([...academia.MUSCLES, ...mine.map((item) => item.muscle)])].map((muscle) => [muscle, mine.filter((item) => item.muscle === muscle)]).filter(([, group]) => group.length)
    const kinds = Object.fromEntries(academia.KINDS)
    const best = academia.bests()
    return [buttons, !mine.length && h('p', { class: 'text-secondary' }, 'Nenhum exercício ainda.'),
      ...groups.flatMap(([muscle, group]) => [h('h2', { class: 'secao' }, muscle), h('div', { class: 'lista' }, group.map((item) =>
        row({
          picture: listPicture(item), title: item.name,
          detail: (best.has(item.uid) ? academia.bestText(item.kind, best.get(item.uid).at(-1).value) : kinds[item.kind]) + (item.rest_seconds ? `, descanso de ${academia.restText(item)}` : ''),
          end: icon('edit', 20), onclick: () => editExercise(item, best.get(item.uid)?.at(-1).value),
        })))])]
  }

  function listPicture(item) {
    const [photo, drawing] = [academia.photoOf(item.uid), academia.drawingOf(item)]
    return photo ? h('span', { class: 'foto' }, h('img', { src: photo, alt: '' })) : drawing && desenhos.small(drawing)
  }

  function editExercise(exercise, now) {
    const name = input({ value: exercise?.name ?? '', maxlength: 60, required: true })
    const muscle = select(academia.MUSCLES.map((text) => [text, text]), exercise?.muscle ?? academia.MUSCLES[0])
    const kind = select(academia.KINDS, exercise?.kind ?? 'weight')
    const pause = rangeEntry('Descanso, em segundos', exercise?.rest_seconds ?? 90, exercise?.rest_max)
    const drawing = desenhos.drawingPicker(exercise, name)
    const notes = textarea({ value: exercise?.notes ?? '', maxlength: academia.MAX_TEXT, placeholder: 'Ex.: banco na posição 4, ou na máquina' })
    const before = exercise && academia.photoOf(exercise.uid)
    const picture = photoPicker(before)
    const save = async () => {
      const [rest_seconds, rest_max] = pause.ends()
      const uid = await academia.saveExercise({ name: name.value, muscle: muscle.value, kind: kind.value, rest_seconds, rest_max, notes: notes.value, drawing: drawing.value() }, exercise?.uid)
      if (picture.value() !== before) await academia.setPhoto(uid, picture.value())
      panel.close()
      draw()
    }
    const remove = async () => {
      if (!(await confirm(`Excluir ${exercise.name}?`, 'Ele também sai dos seus treinos.', 'Excluir'))) return
      if (await academia.removeExercise(exercise.uid)) toast('Guardado com o histórico. Crie outro com o mesmo nome para ele voltar.')
      panel.close()
      draw()
    }
    const panel = sheet(exercise ? 'Editar exercício' : 'Novo exercício', form(save,
      exercise && h('div', { class: 'acoes mt-0 mb-3' },
        exercise.kind === 'weight' && button('Atualizar carga', () => { panel.close(); editLoad(exercise, now) }, { icon: 'dumbbell' }),
        button('Evolução', () => { panel.close(); see('evolucao', exercise.uid) }, { icon: 'reports' })),
      picture.element, field('Nome', name), field('Grupo muscular', muscle), field('O que anotar', kind),
      pause.element, h('p', { class: 'text-secondary' }, 'A contagem começa depois de cada série. Vazio não conta.'), field('Observações', notes),
      field('Desenho do movimento', drawing.element), drawing.preview,
      exercise && button('Excluir', remove, { kind: 'danger', icon: 'delete' })))
  }

  // Evolução

  function evolucao() {
    const all = academia.sets()
    const bests = academia.bests()
    const trained = [...academia.exercises(), ...academia.exercises(true)].filter((item) => item.uid === chosen || bests.has(item.uid))
    if (!bests.size) return [empty('reports', 'A evolução aparece depois do primeiro treino', 'Registre as séries e acompanhe a carga de cada exercício.', button('Treinar', () => see('treinar'), { kind: 'primary' }))]
    const latest = [...bests].sort(([, a], [, b]) => b.at(-1).moment.localeCompare(a.at(-1).moment))[0][0]
    const exercise = trained.find((item) => item.uid === chosen) ?? trained.find((item) => item.uid === latest) ?? trained[0]
    if (!exercise) return []
    const picker = select(trained.map((item) => [item.uid, item.name]), exercise.uid)
    picker.setAttribute('aria-label', 'Exercício')
    picker.addEventListener('change', () => see('evolucao', picker.value))
    const { kind } = exercise
    const values = bests.get(exercise.uid) ?? []
    const now = values.at(-1)?.value
    const top = [h('div', { class: 'mb-3' }, picker), kind === 'weight' && !exercise.archived_at
      && button('Atualizar carga', () => editLoad(exercise, now), { icon: 'dumbbell', class: 'btn btn-secondary w-100 mb-3' })]
    if (!values.length) return [...top, h('p', { class: 'text-secondary' }, 'Nenhuma série deste exercício ainda.')]
    const days = academia.history(exercise.uid, all)
    const estimate = Math.max(0, ...days.map((item) => item.estimate))
    const name = { weight: 'maior carga', reps: 'mais repetições', time: 'maior tempo' }[kind]
    const recent = values.slice(-30)
    return [...top,
      card(h('div', { class: 'numeros recordes' }, [
        [academia.bestText(kind, now), kind === 'weight' ? 'carga atual' : 'última vez'],
        [academia.bestText(kind, Math.max(...values.map((item) => item.value))), name],
        estimate && [academia.weightText(Math.round(estimate * 10) / 10), 'máximo estimado'],
        [String(days.length), days.length === 1 ? 'dia treinado' : 'dias treinados'],
      ].filter(Boolean).map(([value, text]) => h('div', {}, h('strong', {}, value), h('span', {}, text))))),
      recent.length > 1 && card(h('h2', {}, `${name[0].toUpperCase()}${name.slice(1)} por dia`), line(recent.map((item) => item.value)),
        h('div', { class: 'd-flex justify-content-between text-secondary' }, [recent[0], recent.at(-1)].map((item) =>
          h('span', {}, `${dayText(item.day)}: ${academia.bestText(kind, item.value)}`)))),
      days.length > 0 && h('h2', { class: 'secao' }, 'Últimos treinos'),
      days.length > 0 && h('div', { class: 'lista' }, days.slice(-10).reverse().map((item) => row({ title: dayText(item.day), detail: academia.setsText(kind, item.sets) })))]
  }

  draw()
  return () => {
    clearInterval(ticking)
    awake?.release()
    stop()
  }
}

/** Escolhe uma foto da galeria ou tira uma agora. */
function photoPicker(picture) {
  let current = picture
  const element = h('div', { class: 'd-flex align-items-center gap-3 mb-3' })
  const file = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: async () => {
    const [chosen] = file.files
    file.value = ''
    if (!chosen) return
    try {
      show(await small(chosen))
    } catch {
      warn('Não foi possível abrir esta imagem.')
    }
  } })
  const show = (next) => {
    current = next
    element.replaceChildren(...[file, next && h('span', { class: 'foto' }, h('img', { src: next, alt: 'Foto do exercício' })),
      button(next ? 'Trocar foto' : 'Adicionar foto', () => file.click(), { icon: 'camera', class: 'btn btn-secondary flex-fill' }),
      next && iconButton('Tirar a foto', 'delete', () => show(null))].filter(Boolean))
  }
  show(picture)
  return { element, value: () => current }
}

/** Um JPEG pequeno, que reconhece o aparelho e viaja rápido para o computador. */
async function small(file) {
  const picture = await createImageBitmap(file)
  const scale = Math.min(1, 720 / Math.max(picture.width, picture.height))
  const canvas = h('canvas', { width: Math.max(1, Math.round(picture.width * scale)), height: Math.max(1, Math.round(picture.height * scale)) })
  const context = canvas.getContext('2d')
  context.fillStyle = '#fff' // Onde a imagem era transparente.
  context.fillRect(0, 0, canvas.width, canvas.height)
  context.drawImage(picture, 0, 0, canvas.width, canvas.height)
  picture.close()
  return [0.8, 0.6, 0.4].map((quality) => canvas.toDataURL('image/jpeg', quality)).find((text) => text.length < 400_000) ?? null
}

/** Os campos de uma série, com botões grandes para ajustar sem abrir o teclado. */
function setEntry(kind, { weight, reps }) {
  const stepper = (text, value, step, mode = 'numeric') => {
    const control = input({ type: 'text', inputmode: mode, value: academia.numberText(value), class: 'form-control text-center px-1 fw-semibold', onfocus: () => control.select() })
    const change = (amount) => () => { control.value = academia.numberText(Math.max(0, (academia.toNumber(control.value) || 0) + amount)) }
    const minus = iconButton(`Diminuir ${text}`, 'minus', change(-step))
    const plus = iconButton(`Aumentar ${text}`, 'plus', change(step))
    const holder = field(text, control)
    holder.className = 'passo'
    const group = h('div', { class: 'd-flex align-items-center' })
    control.replaceWith(group)
    group.append(minus, control, plus)
    return { control, holder }
  }
  const fields = kind === 'weight' ? [stepper('Carga (kg)', weight, 2.5, 'decimal'), stepper('Repetições', reps, 1)]
    : kind === 'reps' ? [stepper('Repetições', reps, 1)]
      : [stepper('Minutos', Math.floor(reps / 60), 1), stepper('Segundos', reps % 60, 5)]
  return {
    element: h('div', { class: 'passos' }, fields.map(({ holder }) => holder)),
    setWeight(value) { fields[0].control.value = academia.numberText(value) },
    /** Repetições (ou segundos) e carga, na ordem que as regras recebem. */
    values() {
      const numbers = fields.map(({ control }) => academia.toNumber(control.value))
      return kind === 'weight' ? [numbers[1], numbers[0]] : kind === 'reps' ? [numbers[0], 0] : [numbers[0] * 60 + numbers[1], 0]
    },
  }
}

/** Um número, ou uma faixa quando o segundo também é preenchido. */
function rangeEntry(title, low, high) {
  const [from, to] = [[low, 'de'], [high, 'até']].map(([value, name]) => input({ type: 'text', inputmode: 'numeric', value: value || '', 'aria-label': `${title}, ${name}` }))
  to.placeholder = 'só em faixa'
  return {
    element: h('div', { class: 'mb-3', role: 'group', 'aria-label': title }, h('div', { class: 'form-label' }, title),
      h('div', { class: 'd-flex align-items-center gap-2' }, from, 'até', to)),
    ends() {
      const ends = [from, to].map(({ value }) => academia.toNumber(value))
      if (ends.some(Number.isNaN)) throw new Error(`${title}: use só números.`)
      return ends
    },
  }
}

/** Exercícios feitos antes de o grupo deles existir vão para ele. A pessoa escolhe quais. */
function fixGroups(done) {
  const boxes = academia.misplaced().map(([item, muscle]) => [h('input', { type: 'checkbox', checked: true, class: 'form-check-input m-0', style: 'width:24px;height:24px;flex:none' }), item, muscle])
  const save = async () => {
    for (const [box, item, muscle] of boxes) if (box.checked) await academia.setMuscle(item.uid, muscle)
    panel.close()
    done()
  }
  const panel = sheet('Arrumar grupos', h('p', {}, 'Agora há grupos próprios para estes exercícios. O histórico continua igual.'),
    h('div', { class: 'lista' }, boxes.map(([box, item, muscle]) => h('label', { class: 'linha' }, box,
      h('span', { class: 'linha-texto' }, item.name, h('small', {}, `De ${item.muscle} para ${muscle}`))))),
    h('div', { class: 'acoes' }, button('Mudar', save, { kind: 'primary', icon: 'check' })))
}

/** Os campos e, no fim, a outra ação ao lado de Salvar. A tecla Enter também salva. */
function form(save, ...content) {
  const other = content.pop()
  return h('form', { onsubmit: (event) => event.preventDefault() }, content,
    h('div', { class: 'acoes' }, other, button('Salvar', save, { kind: 'primary', type: 'submit' })))
}

function pickExercise(title, options, chosen) {
  if (!options.length) return toast('Não há outro exercício. Crie um na parte Exercícios.')
  const panel = sheet(title, h('div', { class: 'lista' }, options.map((item) =>
    row({ title: item.name, detail: item.muscle, onclick: () => { panel.close(); return chosen(item.uid) } }))))
}

function pickReady(done) {
  const options = academia.missing(ready)
  if (!options.length) return toast('Você já tem todos os exercícios da lista pronta.')
  const boxes = options.map((item) => [h('input', { type: 'checkbox', class: 'form-check-input m-0', style: 'width:24px;height:24px;flex:none' }), item])
  const muscles = [...new Set(options.map((item) => item.muscle))]
  const save = async () => {
    for (const [box, item] of boxes) if (box.checked) await academia.saveExercise(item)
    panel.close()
    done()
  }
  const panel = sheet('Escolher exercícios',
    muscles.map((muscle) => [h('h3', { class: 'secao' }, muscle), h('div', { class: 'lista' }, boxes.filter(([, item]) => item.muscle === muscle).map(([box, item]) =>
      h('label', { class: 'linha' }, box, h('span', { class: 'linha-texto' }, item.name))))]).flat(),
    h('div', { class: 'acoes acoes-fixas' }, button('Adicionar', save, { kind: 'primary', icon: 'check' })))
}
