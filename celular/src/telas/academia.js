import '../academia.css'
import ready from '../../../taskfy/resources/academia.json'
import * as academia from '../academia.js'
import * as dados from '../dados.js'
import { button, card, chips, confirm, count, empty, field, h, icon, iconButton, input, row, select, sheet, toast } from '../tela.js'
import { dayKey, formatDay } from '../tempo.js'

const VIEWS = [['treinar', 'Treinar'], ['treinos', 'Treinos'], ['exercicios', 'Exercícios'], ['evolucao', 'Evolução']]
export const [title, tab, still] = ['Academia', 'mais', true]
export const parent = (view = 'treinar') => (view === 'treinar' ? 'mais' : 'academia')

// O que a pessoa escolheu vale até o dia mudar, mesmo saindo da tela.
let day = ''
let picked = null // Treino escolhido à mão. Nulo segue o dia da semana.
let opened = null // Exercício aberto. Nulo abre o primeiro que falta.
let extras = []
let rest = null // { ends, name }

const see = (view, uid = '') => { location.hash = `#/academia/${view}${uid && `/${uid}`}` }
const dayText = (key) => formatDay(new Date(`${key}T12:00`))

export function render(place, view = 'treinar', chosen = '') {
  let ticking
  let awake
  const body = h('div', {})
  const draw = () => {
    clearInterval(ticking)
    body.replaceChildren(...{ treinar, treinos, exercicios, evolucao }[view in names ? view : 'treinar']().filter(Boolean))
  }
  const names = Object.fromEntries(VIEWS)
  const parts = chips('Partes da academia', VIEWS, view, see)
  parts.classList.add('partes')
  place.append(parts, body)
  // O que chega do computador aparece, menos enquanto a pessoa digita.
  const stop = dados.onChange((source) => source === 'other' && !body.querySelector('input:focus, select:focus') && draw())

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
      resting(),
      ...shown.map((item) => (item.exercise_id === open ? openCard(item, workout, all) : closedRow(item))),
      !shown.length && h('p', { class: 'text-secondary' }, 'Nenhum exercício aqui ainda.'),
      button('Outro exercício', addExtra, { icon: 'plus', class: 'btn btn-secondary w-100' }),
      h('p', { class: 'text-secondary text-center mt-3' }, week.sets
        ? `Esta semana: ${count(week.days, 'dia', 'dias')} e ${count(week.sets, 'série', 'séries')}` : 'Nenhuma série nesta semana ainda'),
    ]
  }

  const progress = (item) => (item.sets ? `${item.done.length} de ${count(item.sets, 'série', 'séries')}` : item.done.length ? count(item.done.length, 'série', 'séries') : 'Nenhuma série')

  const closedRow = (item) => h('div', { class: 'lista mb-2' }, row({
    title: item.exercise.name, detail: progress(item),
    end: icon(item.sets && item.done.length >= item.sets ? 'check' : 'down'),
    onclick: () => { opened = item.exercise_id; draw() },
  }))

  function openCard({ exercise, exercise_id: uid, sets, reps, done }, workout, all) {
    const last = academia.lastTime(uid, all)
    // A última série de hoje, ou a primeira da vez anterior, é o melhor palpite para a próxima.
    const guess = done.at(-1) ?? last?.sets[0] ?? { weight: 0, reps: reps ?? 0 }
    const entry = setEntry(exercise.kind, guess)
    const save = async () => {
      await academia.log(uid, ...entry.values(), workout?.uid ?? null)
      // Ao completar o planejado, o próximo exercício abre sozinho.
      opened = sets && done.length + 1 === sets ? null : uid
      startRest(exercise)
      draw()
    }
    return card(
      h('div', { class: 'd-flex align-items-center' },
        h('h2', { class: 'flex-fill m-0' }, exercise.name),
        iconButton(`Evolução de ${exercise.name}`, 'reports', () => see('evolucao', uid))),
      h('p', { class: 'text-secondary mb-1' }, progress({ sets, done }) + (sets ? `, meta de ${academia.goalText(exercise.kind, reps)}` : '')),
      h('p', { class: 'mb-3' }, last ? `Última vez, ${dayText(last.day)}: ${academia.setsText(exercise.kind, last.sets)}` : 'Primeira vez'),
      done.length > 0 && h('div', { class: 'd-flex flex-wrap gap-2 mb-3' }, done.map((item, index) =>
        h('button', { type: 'button', class: 'opcao', 'aria-label': `Corrigir a ${index + 1}ª série: ${academia.setText(exercise.kind, item)}`, onclick: () => editSet(exercise, item) },
          `${index + 1}ª  ${academia.setText(exercise.kind, item)}`))),
      entry.element,
      button('Registrar série', save, { kind: 'primary', icon: 'check', class: 'btn btn-primary w-100 mt-3' }))
  }

  function editSet(exercise, item) {
    const entry = setEntry(exercise.kind, item)
    const panel = sheet(exercise.name, entry.element, h('div', { class: 'acoes' },
      button('Apagar série', async () => { await academia.removeSet(item.uid); panel.close(); draw() }, { kind: 'danger', icon: 'delete' }),
      button('Salvar', async () => { await academia.changeSet(item, ...entry.values()); panel.close(); draw() }, { kind: 'primary' })))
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
    rest = exercise.rest_seconds ? { ends: Date.now() + exercise.rest_seconds * 1000 } : null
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
    const update = () => {
      const left = Math.ceil((rest.ends - Date.now()) / 1000)
      clock.textContent = `${Math.floor(Math.max(0, left) / 60)}:${String(Math.max(0, left) % 60).padStart(2, '0')}`
      if (left > 0) return
      // Quem volta à tela muito depois não precisa do aviso.
      if (left > -5) {
        navigator.vibrate?.([200, 100, 200])
        toast('Descanso terminado. Próxima série!')
      }
      clearInterval(ticking)
      setTimeout(endRest)
    }
    update()
    ticking = setInterval(update, 250)
    return h('section', { class: 'cartao d-flex align-items-center gap-2 py-2', 'aria-label': 'Descanso' },
      icon('timer'), h('span', { class: 'flex-fill' }, 'Descanso ', clock),
      button('+30 s', () => { rest.ends += 30_000; update() }), button('Pular', endRest))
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
        inside.map((item, index) => row({
          title: `${index + 1}. ${item.exercise.name}`, detail: `${item.sets} × ${academia.goalText(item.exercise.kind, item.reps)}`,
          end: icon('edit', 20), onclick: () => editItem(workout, item, index, inside.length),
        })),
        button('Exercício', () => addToWorkout(workout), { icon: 'plus', class: 'btn btn-secondary w-100 mt-2' }))
    }), add]
  }

  function editWorkout(workout) {
    const name = input({ value: workout?.name ?? '', maxlength: 60, required: true, placeholder: 'Ex.: Treino A' })
    const days = new Set(workout ? academia.daysOf(workout) : [])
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
      await academia.saveWorkout(name.value, days, workout?.uid)
      panel.close()
      draw()
    }
    const panel = sheet(workout ? 'Editar treino' : 'Novo treino', form(save, field('Nome', name),
      h('div', { class: 'form-label', id: 'dias-do-treino' }, 'Dias'),
      h('div', { class: 'd-flex flex-wrap gap-2', role: 'group', 'aria-labelledby': 'dias-do-treino' }, buttons),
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
    const number = (value) => input({ type: 'text', inputmode: 'numeric', value })
    const timed = item.exercise.kind === 'time'
    const [sets, reps] = [number(item.sets), number(item.reps)]
    const run = (action) => async () => { await action(); panel.close(); draw() }
    const move = (text, name, step) => button(text, run(() => academia.moveItem(workout.uid, item.uid, step)), { icon: name, disabled: index + step < 0 || index + step >= total })
    const panel = sheet(item.exercise.name, form(run(() => academia.planItem(item.uid, academia.toNumber(sets.value), academia.toNumber(reps.value))),
      field('Séries', sets), field(timed ? 'Segundos em cada série' : 'Repetições em cada série', reps),
      h('div', { class: 'acoes' }, move('Subir', 'up', -1), move('Descer', 'down', 1)),
      button('Tirar do treino', run(() => academia.removeItem(item.uid)), { kind: 'danger', icon: 'close' })))
  }

  // Exercícios

  function exercicios() {
    const mine = academia.exercises()
    const buttons = h('div', { class: 'acoes mt-0 mb-3' }, button('Lista pronta', () => pickReady(draw), { icon: 'tasks' }), button('Criar o meu', () => editExercise(), { icon: 'plus' }))
    const groups = academia.MUSCLES.map((muscle) => [muscle, mine.filter((item) => item.muscle === muscle)]).filter(([, group]) => group.length)
    const kinds = Object.fromEntries(academia.KINDS)
    return [buttons, !mine.length && h('p', { class: 'text-secondary' }, 'Nenhum exercício ainda.'),
      ...groups.flatMap(([muscle, group]) => [h('h2', { class: 'secao' }, muscle), h('div', { class: 'lista' }, group.map((item) =>
        row({ title: item.name, detail: kinds[item.kind] + (item.rest_seconds ? `, descanso de ${academia.timeText(item.rest_seconds)}` : ''), end: icon('edit', 20), onclick: () => editExercise(item) })))])]
  }

  function editExercise(exercise) {
    const name = input({ value: exercise?.name ?? '', maxlength: 60, required: true })
    const muscle = select(academia.MUSCLES.map((text) => [text, text]), exercise?.muscle ?? academia.MUSCLES[0])
    const kind = select(academia.KINDS, exercise?.kind ?? 'weight')
    const pause = input({ type: 'text', inputmode: 'numeric', value: exercise?.rest_seconds ?? 90 })
    const save = async () => {
      await academia.saveExercise({ name: name.value, muscle: muscle.value, kind: kind.value, rest_seconds: academia.toNumber(pause.value) }, exercise?.uid)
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
      field('Nome', name), field('Grupo muscular', muscle), field('O que anotar', kind),
      field('Descanso, em segundos', pause, 'A contagem começa depois de cada série. Use 0 para não contar.'),
      exercise && button('Excluir', remove, { kind: 'danger', icon: 'delete' })))
  }

  // Evolução

  function evolucao() {
    const all = academia.sets()
    const trained = [...academia.exercises(), ...academia.exercises(true)].filter((item) => item.uid === chosen || all.some((set) => set.exercise_id === item.uid))
    if (!all.length) return [empty('reports', 'A evolução aparece depois do primeiro treino', 'Registre as séries e acompanhe a carga de cada exercício.', button('Treinar', () => see('treinar'), { kind: 'primary' }))]
    const latest = trained.find((item) => item.uid === all.at(-1).exercise_id)
    const exercise = trained.find((item) => item.uid === chosen) ?? latest ?? trained[0]
    if (!exercise) return []
    const picker = select(trained.map((item) => [item.uid, item.name]), exercise.uid)
    picker.setAttribute('aria-label', 'Exercício')
    picker.addEventListener('change', () => see('evolucao', picker.value))
    const { kind } = exercise
    const days = academia.history(exercise.uid, all)
    if (!days.length) return [h('div', { class: 'mb-3' }, picker), h('p', { class: 'text-secondary' }, 'Nenhuma série deste exercício ainda.')]
    const best = Math.max(...days.map((item) => item.best))
    const estimate = Math.max(...days.map((item) => item.estimate))
    const name = { weight: 'maior carga', reps: 'mais repetições', time: 'maior tempo' }[kind]
    const recent = days.slice(-20)
    return [h('div', { class: 'mb-3' }, picker),
      card(h('div', { class: 'numeros recordes' }, [
        [academia.bestText(kind, best), name],
        estimate && [academia.weightText(Math.round(estimate * 10) / 10), 'máximo estimado'],
        [String(days.length), days.length === 1 ? 'dia treinado' : 'dias treinados'],
      ].filter(Boolean).map(([value, text]) => h('div', {}, h('strong', {}, value), h('span', {}, text))))),
      recent.length > 1 && card(h('h2', {}, `${name[0].toUpperCase()}${name.slice(1)} por dia`), line(recent.map((item) => item.best)),
        h('div', { class: 'd-flex justify-content-between text-secondary' }, [recent[0], recent.at(-1)].map((item) =>
          h('span', {}, `${dayText(item.day)}: ${academia.bestText(kind, item.best)}`)))),
      h('h2', { class: 'secao' }, 'Últimos treinos'),
      h('div', { class: 'lista' }, days.slice(-10).reverse().map((item) => row({ title: dayText(item.day), detail: academia.setsText(kind, item.sets) })))]
  }

  draw()
  return () => {
    clearInterval(ticking)
    awake?.release()
    stop()
  }
}

/** Uma linha com os valores. Ela não começa no zero, para que um ganho pequeno apareça. */
function line(values) {
  const [low, high] = [Math.min(...values), Math.max(...values)]
  const points = values.map((value, index) => `${(index * 300) / (values.length - 1)},${high > low ? 92 - ((value - low) * 84) / (high - low) : 50}`)
  const place = h('div', { style: 'color:var(--primary);height:120px;padding:4px', 'aria-hidden': 'true' })
  place.innerHTML = `<svg viewBox="0 0 300 100" width="100%" height="100%" preserveAspectRatio="none" style="overflow:visible"><polyline points="${points.join(' ')}" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`
  return place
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
    /** Repetições (ou segundos) e carga, na ordem que as regras recebem. */
    values() {
      const numbers = fields.map(({ control }) => academia.toNumber(control.value))
      return kind === 'weight' ? [numbers[1], numbers[0]] : kind === 'reps' ? [numbers[0], 0] : [numbers[0] * 60 + numbers[1], 0]
    },
  }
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
