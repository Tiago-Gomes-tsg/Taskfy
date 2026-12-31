import '../academia.css'
import ready from '../../../taskfy/resources/academia.json'
import * as academia from '../academia.js'
import * as cardio from '../cardio.js'
import * as conquistas from '../conquistas.js'
import * as cronograma from '../cronograma.js'
import * as dados from '../dados.js'
import * as descanso from '../descanso.js'
import * as reposicao from '../reposicao.js'
import * as feito from '../treino_feito.js'
import { small } from '../foto.js'
import { button, card, chips, confirm, count, empty, field, h, icon, iconButton, input, move, row, select, sheet, textarea, toast, warn } from '../tela.js'
import { dayKey, formatDay } from '../tempo.js'
import { going, taskOf } from '../treinos.js'
import { achievementList, newsCard } from './conquistas.js'
import { body as bodyParts, line } from './corpo.js'
import * as desenhos from './desenhos.js'
import { report } from './relatorio_academia.js'

const VIEWS = [['treinar', 'Treinar'], ['treinos', 'Treinos'], ['exercicios', 'Exercícios'], ['evolucao', 'Evolução'], ['relatorio', 'Relatório'], ['corpo', 'Corpo'], ['conquistas', 'Conquistas']]
export const [title, tab, still] = ['Academia', 'mais', true]
export const parent = (view = 'treinar') => (view === 'treinar' ? 'mais' : 'academia')

// O que a pessoa escolheu vale até o dia mudar, mesmo saindo da tela.
let day = ''
let picked = null // Treino escolhido à mão. Nulo segue o dia da semana.
let opened = null // Exercício aberto. Nulo abre o primeiro que falta.
let typing = null // A série que está sendo escrita, com o exercício dela.
let extras = []
let instead = new Map() // A opção escolhida no lugar de um exercício planejado.
let won = [] // Conquistas no aviso do alto da tela.

const see = (view, uid = '') => { location.hash = `#/academia/${view}${uid && `/${uid}`}` }
const dayText = (key) => formatDay(new Date(`${key}T12:00`))

export function render(place, view = 'treinar', chosen = '') {
  const tickers = []
  const stopTicking = () => tickers.splice(0).forEach((one) => clearInterval(one))
  let awake
  const body = h('div', { class: 'academia' })
  const draw = () => {
    stopTicking()
    const parts = { treinar, treinos, exercicios, evolucao, relatorio: () => report(draw, () => see('corpo')), corpo: () => bodyParts(draw), conquistas: () => achievementList('gym', done) }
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
    if (day !== dayKey(new Date())) [day, picked, opened, extras, instead] = [dayKey(new Date()), null, null, [], new Map()]
    if (going.workout) [picked, opened, going.workout] = [going.workout, null, null]
    const mine = academia.exercises()
    if (!mine.length) {
      return [empty('dumbbell', 'Comece pelos seus exercícios', 'Escolha em uma lista pronta ou crie os seus. Depois monte os treinos da semana.',
        button('Escolher exercícios', () => pickReady(draw), { kind: 'primary', icon: 'plus' })), cardioCard(null)]
    }
    const all = academia.sets()
    const today = academia.today(all)
    const suggested = academia.workoutFor()
    const workout = picked === '' ? null : dados.find(picked) ?? suggested
    const planned = workout ? academia.items(workout.uid) : []
    const options = workout ? academia.options(workout.uid) : new Map()
    /** O exercício planejado e as opções dele ocupam um lugar só, e as séries de qualquer um contam nele. */
    const placeOf = (item) => {
      const choices = [item.exercise, ...options.get(item.exercise_id) ?? []]
      const made = today.filter((set) => choices.some((one) => one.uid === set.exercise_id))
      const chosen = choices.find((one) => one.uid === (instead.get(item.exercise_id) ?? made.at(-1)?.exercise_id)) ?? item.exercise
      return { ...(chosen === item.exercise ? item : academia.asOption(item, chosen)), key: item.exercise_id, choices, done: made }
    }
    const taken = new Set(planned.flatMap((item) => [item.exercise_id, ...(options.get(item.exercise_id) ?? []).map((one) => one.uid)]))
    const others = [...new Set([...today.map((item) => item.exercise_id), ...extras])]
      .filter((uid) => !taken.has(uid))
      .map((uid) => ({ exercise_id: uid, exercise: dados.find(uid) })).filter((item) => item.exercise)
    const shown = [...planned, ...others].map(placeOf)
    const missing = shown.find((item) => item.sets && item.done.length < item.sets)
    const open = shown.some((item) => item.key === opened) ? opened : (missing ?? shown.at(-1))?.key

    const picker = select([...academia.workouts().map((item) => [item.uid, item.name + (item.uid === suggested?.uid ? ' (hoje)' : '')]), ['', 'Treino livre']], workout?.uid ?? '')
    picker.setAttribute('aria-label', 'Treino')
    picker.addEventListener('change', () => { [picked, opened] = [picker.value, null]; picker.blur(); draw() })
    const week = academia.week(all)
    const weekText = h('p', { class: 'text-secondary text-center mt-3' }, week.sets
      ? `Esta semana: ${count(week.days, 'dia', 'dias')} e ${count(week.sets, 'série', 'séries')}` : 'Nenhuma série nesta semana ainda')
    const change = academia.workouts().length > 0 && button('Trocar hoje', () => changeDay(cronograma.today()), { class: 'btn btn-secondary text-nowrap' })
    const training = feito.training(day, workout?.uid ?? null)
    if (training?.said) return [timing(), pending(), finishedCard(training), cardioCard(workout), reposicao.mark() && h('p', { class: 'text-secondary mb-2' }, reposicao.mark()), change, weekText]
    const before = !training && feito.training(cronograma.shift(day, -1))
    /** O que fazer depois de mais uma série deste exercício, ou nada quando era a última do treino. */
    const next = (item) => {
      const made = item.done.length + 1
      const following = !item.sets || made < item.sets ? [item, made] : shown.filter((one) => one !== item && one.sets > one.done.length).map((one) => [one, one.done.length])[0]
      if (!following) return ''
      const [{ exercise, sets, reps, reps_max }, count] = following
      return `${count + 1}ª série de ${exercise.name}${sets && reps ? `, meta de ${academia.goalText(exercise.kind, reps, reps_max)}` : ''}`
    }
    return [
      timing(),
      resting(),
      pending(),
      h('div', { class: 'd-flex gap-2 mb-3' }, h('div', { class: 'flex-fill' }, picker),
        change),
      before && !before.said && h('div', { class: 'lista mb-2' }, row({ title: `${before.title} de ontem está salvo`, detail: `${count(before.sets, 'série', 'séries')}. Toque para ver`, end: icon('reports', 20), onclick: () => seeTraining(before.day) })),
      reposicao.mark() && h('p', { class: 'text-secondary mb-2' }, reposicao.mark()),
      workout && taskLine(workout),
      ...(workout ? about(workout) : []),
      ...shown.map((item) => (item.key === open ? openCard(item, workout, all, next(item)) : closedRow(item))),
      !shown.length && h('p', { class: 'text-secondary' }, 'Nenhum exercício aqui ainda.'),
      button('Outro exercício', addExtra, { icon: 'plus', class: 'btn btn-secondary w-100' }),
      cardioCard(workout),
      training && h('p', { class: 'text-secondary mt-3 mb-2' }, feito.missingText(training) ? `Ainda falta: ${feito.missingText(training)}.`
        : training.workout ? 'Você completou tudo o que estava planejado.' : 'As séries já estão salvas.'),
      training && button('Finalizar treino', () => finish(workout?.uid ?? null), { icon: 'check', class: `btn btn-${feito.missingText(training) ? 'secondary' : 'primary'} w-100` }),
      weekText,
    ]
  }

  // O fim do treino

  function finish(workout) {
    if (cardio.current()) throw new Error('Termine ou descarte o cronômetro antes de finalizar o treino.')
    const panel = sheet(`Finalizar ${feito.training(day, workout).title}?`, ...trainingParts(feito.training(day, workout), () => panel.close()),
      h('p', { class: 'text-secondary mt-3' }, 'A tarefa de hoje deste treino é concluída junto. Dá para reabrir depois.'),
      h('div', { class: 'acoes acoes-fixas' }, button('Finalizar', async () => {
        await feito.finish(workout)
        await descanso.stop()
        awake?.release()
        awake = null
        panel.close()
        await done()
        document.querySelector('#app').scrollTop = 0
      }, { kind: 'primary', icon: 'check' })))
  }

  const finishedCard = (training) => card(h('h2', {}, `${training.title} finalizado`), ...trainingParts(training),
    button('Ver relatório', () => see('relatorio'), { icon: 'reports', class: 'btn btn-secondary w-100 mt-3' }),
    button('Reabrir treino', async () => { await feito.reopen(); draw() }, { icon: 'restore', class: 'btn btn-secondary w-100 mt-2' }))

  function seeTraining(date) {
    const training = feito.training(date)
    const panel = sheet(`${training.title}, ${reposicao.brief(date)}`, ...trainingParts(training, () => panel.close()))
  }

  /** Os números, os recordes, o que faltou e cada série, para corrigir. */
  const trainingParts = (training, before = () => {}) => [
    h('div', { class: 'numeros recordes' }, feito.numbers(training).map(([value, text]) => h('div', {}, h('strong', {}, value), h('span', {}, text)))),
    training.records.length > 0 && h('p', { class: 'mt-3 mb-0' }, `Recordes: ${training.records.map((item) => item.title).join('; ')}`),
    feito.missingText(training) && h('p', { class: 'text-secondary mt-3 mb-0' }, `Ficou faltando: ${feito.missingText(training)}`),
    ...training.done.map(({ exercise, items }) => h('div', { class: 'mt-3' }, h('p', { class: 'mb-2' }, exercise.name),
      h('div', { class: 'd-flex flex-wrap gap-2' }, items.map((item, index) => h('button', {
        type: 'button', class: 'opcao', 'aria-label': `Corrigir a ${index + 1}ª série de ${exercise.name}: ${academia.setText(exercise.kind, item)}`, onclick: () => { before(); editSet(exercise, item) },
      }, `${index + 1}ª  ${academia.setText(exercise.kind, item)}`))))),
  ].filter(Boolean)

  /** Os treinos que perderam o dia, para fazer em outra data ou dispensar. */
  function pending() {
    const [missing, today] = [reposicao.missing(), cronograma.today()]
    const owed = cronograma.streaks().find((item) => item.key === 'gym')?.owed
    if (!missing.length) return owed ? h('p', { class: 'text-secondary' }, 'Um treino em um dia livre até domingo ainda cobre a falta desta semana na sequência.') : null
    const soon = [['Repor hoje', today], ['Repor amanhã', cronograma.shift(today, 1)]]
    return card(missing.map((item, index) => h('div', { class: index ? 'mt-3' : '' }, h('h2', { class: 'mb-2' }, item.title),
      h('div', { class: 'acoes flex-wrap mt-0' },
        ...soon.filter(([, date]) => [academia.workoutOn(date), academia.usualWorkout(date)].every((one) => one?.uid !== item.workout.uid))
          .map(([text, date]) => button(text, () => changed(reposicao.makeUp(item.workout.uid, item.day, date)))),
        button('Outra data', () => chooseDate(item)),
        button('Dispensar', async () => {
          if (await confirm(`Dispensar ${item.workout.name}?`, 'Ele não será reposto, e a falta conta na sequência.', 'Dispensar')) await changed(reposicao.dismiss(item.day))
        })))),
    owed && h('p', { class: 'text-secondary mt-2 mb-0' }, 'Repondo até domingo, a falta não conta na sequência.'))
  }

  /** Depois de mudar uma data, a tela mostra o treino de hoje, mesmo que outro estivesse escolhido à mão. */
  async function changed(work) {
    await work
    ;[picked, opened] = [null, null]
    await done()
    if (reposicao.told().length) toast(reposicao.told().join('. '))
  }

  const dateInput = (value) => input({ type: 'date', required: true, value })

  function chooseDate(item) {
    const when = dateInput(cronograma.shift(cronograma.today(), 1))
    const save = async () => {
      await changed(reposicao.makeUp(item.workout.uid, item.day, when.value))
      panel.close()
    }
    const panel = sheet(`Repor ${item.workout.name}`, form(save, field('Fazer em', when), null))
  }

  /** Outro treino em uma data, ou o treino dela em outra. */
  function changeDay(date) {
    const [now, mark] = [academia.workoutOn(date), reposicao.mark(date)]
    const choice = select([...academia.workouts().map((item) => [item.uid, item.name]), ['', 'Descanso']], now?.uid ?? '')
    const when = dateInput(cronograma.shift(date, 1))
    const act = (work) => async () => { await changed(work()); panel.close() }
    const panel = sheet(`Treino de ${date === cronograma.today() ? 'hoje' : `${reposicao.dayName(date)}, ${reposicao.brief(date)}`}`,
      h('p', { class: 'text-secondary' }, `${mark ? `${mark}. ` : ''}A divisão da semana e os exercícios não mudam.`),
      academia.setsOn(date).length > 0 && button('Ver o que foi feito', () => { panel.close(); seeTraining(date) }, { icon: 'reports', class: 'btn btn-secondary w-100 mb-3' }),
      field('Neste dia, fazer', choice),
      button('Trocar', act(() => reposicao.swap(date, choice.value || null)), { kind: 'primary', icon: 'check', class: 'btn btn-primary w-100' }),
      now && h('div', { class: 'mt-4' }, field(`Fazer ${now.name} em outra data`, when),
        button('Passar para essa data', act(() => reposicao.move(date, when.value)), { icon: 'calendar', class: 'btn btn-secondary w-100' })),
      mark && button('Voltar ao normal', act(() => reposicao.undo(date)), { icon: 'restore', class: 'btn btn-secondary w-100 mt-4' }))
  }

  /** Cada dia desta semana, com o que mudou e o que está pendente. */
  const weekCard = () => card(h('h2', {}, 'Esta semana'), reposicao.week().map((item) => row({
    title: `${item.when}: ${item.title}${item.day === cronograma.today() ? ' (hoje)' : ''}`,
    detail: item.notes.map((note) => note[0].toUpperCase() + note.slice(1)).join('. '),
    end: icon('edit', 20), onclick: () => changeDay(item.day),
  })))

  /** A tarefa que este treino cumpre. */
  function taskLine(workout) {
    const found = taskOf(workout.uid)
    if (!found) return null
    const { title, status, subtasks: steps } = found.task
    const state = status === 'done' ? 'concluída' : steps?.length ? `${steps.filter(([, finished]) => finished).length} de ${steps.length} etapas` : 'conclui com o último exercício'
    return h('p', { class: 'text-secondary mb-2 text-break' }, `Tarefa ${title}: ${state}`)
  }

  const about = (workout) => [workout.about && h('p', { class: 'mb-2 text-break texto-livre' }, workout.about),
    academia.planText(workout) && h('p', { class: 'text-secondary mb-3' }, academia.planText(workout))]
  const restText = (exercise) => (exercise.rest_seconds ? `, descanso de ${academia.restText(exercise)}` : '')

  const progress = (item) => (item.sets ? `${item.done.length} de ${count(item.sets, 'série', 'séries')}` : item.done.length ? count(item.done.length, 'série', 'séries') : 'Nenhuma série')

  const closedRow = (item) => h('div', { class: 'lista mb-2' }, row({
    title: item.exercise.name, detail: progress(item),
    end: icon(item.sets && item.done.length >= item.sets ? 'check' : 'down'),
    onclick: () => { opened = item.key; draw() },
  }))

  function openCard(item, workout, all, next) {
    const { exercise, exercise_id: uid, sets, reps, reps_max, done: made, key, choices } = item
    const last = academia.lastTime(uid, all)
    const way = academia.wayOf(exercise)
    // Uma série com o peso já baixado não se perde quando a tela muda sozinha, como no fim do descanso.
    const kept = typing?.uid === uid && typing.way === way && typing.entry.lowered() ? typing.entry.all() : null
    const entry = setEntry(exercise.kind, kept ?? [academia.guess(uid, reps ?? 0, all)], { way, goal: reps ?? 0 })
    typing = { uid, way, entry }
    const more = sets && !made.length ? academia.suggestion({ exercise_id: uid, sets, reps, reps_max }, all) : null
    const drawing = academia.drawingOf(exercise)
    const save = async () => {
      const { reps: count, weight, drops } = entry.values()
      await academia.log(uid, count, weight, workout?.uid ?? null, drops)
      typing = null
      // Ao completar o planejado, o próximo exercício abre sozinho.
      opened = sets && made.length + 1 === sets ? null : key
      try {
        // Depois da última série do treino não há o que esperar.
        await (next ? descanso.start(exercise, next) : descanso.stop())
        keepAwake()
      } finally {
        await done()
      }
    }
    const shown = card(
      choices.length > 1 && choiceBar(item, workout),
      h('div', { class: 'd-flex align-items-center gap-2' }, photo(exercise),
        h('h2', { class: 'flex-fill m-0' }, exercise.name),
        iconButton(`Evolução de ${exercise.name}`, 'reports', () => see('evolucao', uid))),
      drawing && desenhos.strip(drawing, exercise.name),
      h('p', { class: 'text-secondary mb-1' }, progress({ sets, done: made }) + (sets && reps ? `, meta de ${academia.goalText(exercise.kind, reps, reps_max)}` : '') + restText(exercise)),
      h('p', { class: 'mb-3' }, last ? `Última vez, ${dayText(last.day)}: ${academia.setsText(exercise.kind, last.sets)}` : 'Primeira vez'),
      exercise.notes && h('p', { class: 'mb-3 text-break texto-livre' }, exercise.notes),
      exercise.kind === 'weight' && button(way ? countsText(way) : 'Peso total ou de cada lado?', () => editCounts(exercise), { icon: 'dumbbell', class: 'btn btn-secondary w-100 mb-3' }),
      more && button(`Você completou tudo da última vez. Usar ${academia.weightText(more, way)}`, () => entry.setWeight(more), { icon: way === academia.ASSIST ? 'down' : 'up', class: 'btn btn-secondary w-100 mb-3' }),
      made.length > 0 && h('div', { class: 'd-flex flex-wrap gap-2 mb-3' }, made.map((done, index) => {
        const own = dados.find(done.exercise_id)
        const text = `${index + 1}ª  ${own.uid === uid ? '' : `${own.name}: `}${academia.setText(own.kind, done)}`
        return h('button', { type: 'button', class: 'opcao feita-assim', 'aria-label': `Corrigir a série ${text}`, onclick: () => editSet(own, done) }, text)
      })),
      exercise.kind === 'time' && !cardio.current() && button('Contar com o cronômetro', () => startTimer(uid, reps ?? 0, workout), { icon: 'timer', class: 'btn btn-secondary w-100 mb-3' }),
      entry.element,
      button('Registrar série', save, { kind: 'primary', icon: 'check', class: 'btn btn-primary w-100 mt-3' }),
      sets > 0 && choices.length === 1 && button('Adicionar opção B', () => addOption(workout, item), { icon: 'plus', class: 'btn btn-link w-100 mt-2' }))
    if (choices.length > 1) swipe(shown, item)
    return shown
  }

  // Opções de um exercício

  const letter = (index) => (index ? `Opção ${'ABCDEF'[index]}` : 'Principal')

  function choose(item, step) {
    const next = item.choices[item.choices.indexOf(item.exercise) + step]
    if (!next) return
    instead.set(item.key, next.uid)
    opened = item.key
    draw()
    const now = body.querySelector('.com-opcoes')
    if (now) move(now, [{ transform: `translateX(${step * 60}px)`, opacity: 0.3 }, { transform: 'none', opacity: 1 }], 180)
  }

  function choiceBar(item, workout) {
    const here = item.choices.indexOf(item.exercise)
    return h('div', { class: 'escolha', role: 'group', 'aria-label': 'Opções deste exercício' },
      iconButton('Opção anterior', 'left', () => choose(item, -1), { disabled: here === 0 }),
      h('div', { class: 'flex-fill text-center', role: 'status' }, h('span', {}, `${letter(here)}, ${here + 1} de ${item.choices.length}`),
        h('span', { class: 'pontos', 'aria-hidden': 'true' }, item.choices.map((_one, index) => h('i', { class: index === here ? 'aqui' : '' })))),
      iconButton('Próxima opção', 'right', () => choose(item, 1), { disabled: here === item.choices.length - 1 }),
      iconButton('Mudar as opções', 'edit', () => editOptions(workout, item)))
  }

  /** O cartão segue o dedo para os lados, e passar de um tanto troca a opção. Para cima e para baixo a tela rola. */
  function swipe(shown, item) {
    shown.classList.add('com-opcoes')
    let from = null
    let moving = false
    const reach = (distance) => (item.choices[item.choices.indexOf(item.exercise) + (distance < 0 ? 1 : -1)] ? distance : distance / 4)
    const back = () => { from = null; moving = false; shown.style.transform = '' }
    shown.addEventListener('pointerdown', (event) => { if (event.isPrimary && !event.target.closest('input, .escolha')) from = [event.clientX, event.clientY] })
    shown.addEventListener('pointermove', (event) => {
      if (!from) return
      const [x, y] = [event.clientX - from[0], event.clientY - from[1]]
      if (!moving && Math.abs(y) > 12 && Math.abs(y) > Math.abs(x)) return back()
      if (!moving && Math.abs(x) > 12) { moving = true; shown.setPointerCapture(event.pointerId) }
      if (moving) shown.style.transform = `translateX(${reach(x)}px)`
    })
    shown.addEventListener('pointerup', (event) => {
      const far = moving && event.clientX - from[0]
      back()
      if (Math.abs(far) > 70) choose(item, far < 0 ? 1 : -1)
    })
    shown.addEventListener('pointercancel', back)
  }

  /** `item` é o do treino, ou o que está no lugar dele: os dois têm o mesmo identificador. */
  function addOption(workout, item, after = draw) {
    const main = dados.find(item.key ?? item.exercise_id)
    const taken = new Set([...academia.items(workout.uid).map((one) => one.exercise_id), ...academia.places(workout.uid).keys()])
    const free = academia.exercises().filter((one) => !taken.has(one.uid)).sort((one, other) => Number(other.muscle === main.muscle) - Number(one.muscle === main.muscle))
    pickExercise(`No lugar de ${main.name}`, free, async (uid) => {
      await academia.setOptions(item.uid, [...(academia.options(workout.uid).get(main.uid) ?? []).map((one) => one.uid), uid])
      after()
    })
  }

  function editOptions(workout, item) {
    const main = dados.find(item.key ?? item.exercise_id)
    const mine = academia.options(workout.uid).get(main.uid) ?? []
    const again = () => { panel.close(); draw(); editOptions(workout, item) }
    const put = (list) => async () => { await academia.setOptions(item.uid, list.map((one) => one.uid)); again() }
    const panel = sheet(`Opções de ${main.name}`, h('p', { class: 'text-secondary' }, 'Para quando a máquina estiver ocupada. As séries de uma opção contam no lugar deste exercício, e o treino não aumenta.'),
      mine.length > 0 && h('div', { class: 'lista' }, mine.map((one, index) => h('div', { class: 'linha' }, h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, one.name), h('span', { class: 'linha-detalhe' }, `${letter(index + 1)}, ${one.muscle}`)),
        index > 0 && iconButton(`Subir ${one.name}`, 'up', put([...mine.slice(0, index - 1), one, mine[index - 1], ...mine.slice(index + 1)])),
        iconButton(`Tirar ${one.name}`, 'close', put(mine.filter((other) => other !== one)))))),
      mine.length < academia.MAX_OPTIONS && button(`Adicionar ${letter(mine.length + 1).toLowerCase().replace(/.$/, (last) => last.toUpperCase())}`, () => addOption(workout, item, again), { icon: 'plus', class: 'btn btn-secondary w-100' }))
  }

  // Cardio e cronômetro

  const minutesText = (seconds) => `${Math.floor(seconds / 60)} min`

  /** O cardio de hoje, sempre à vista no fim do treino. */
  function cardioCard(workout) {
    if (cardio.current()) return null
    const made = academia.cardioOn(day)
    const planned = workout?.cardio ? `${academia.goalText('reps', workout.cardio, workout.cardio_max).replace(' rep.', '')} min` : ''
    return h('section', { class: 'cartao mt-3' }, h('h2', {}, 'Cardio'),
      h('p', { class: 'text-secondary' }, planned ? `${minutesText(made)} feitos, meta de ${planned}` : made ? `${minutesText(made)} hoje` : 'Esteira, bicicleta ou outro, com cronômetro.'),
      button('Começar cardio', () => chooseCardio(workout, made), { icon: 'timer', class: 'btn btn-secondary w-100' }))
  }

  function chooseCardio(workout, made) {
    const mine = academia.exercises().filter(academia.isCardio)
    const more = academia.missing(ready).filter(academia.isCardio)
    const last = academia.sets().findLast((item) => mine.some((one) => one.uid === item.exercise_id))?.exercise_id
    const which = select([...mine.map((item) => [item.uid, item.name]), ...more.map((item) => [item.name, item.name])], last ?? mine[0]?.uid ?? more[0]?.name)
    const left = workout?.cardio ? Math.max(0, workout.cardio - Math.floor(made / 60)) : 20
    const minutes = input({ type: 'text', inputmode: 'numeric', value: left || '' })
    const exercise = async () => {
      const found = more.find((item) => item.name === which.value)
      return found ? academia.saveExercise({ ...found, rest_seconds: 0 }) : which.value
    }
    const time = () => {
      const value = academia.toNumber(minutes.value)
      if (!(value >= 0)) throw new Error('Nos minutos, use só números.')
      return Math.round(value * 60)
    }
    const panel = sheet('Cardio', field('O que você vai fazer', which), field('Minutos', minutes, 'Avisa quando chegar lá. Vazio conta sem meta.'),
      h('div', { class: 'acoes' },
        button('Só anotar', async () => {
          const seconds = time()
          if (!seconds) throw new Error('Diga quantos minutos você fez.')
          await academia.log(await exercise(), seconds, 0, workout?.uid ?? null)
          panel.close()
          await done()
        }, { icon: 'check' }),
        button('Começar', async () => { const goal = time(); await startTimer(await exercise(), goal, workout); panel.close() }, { kind: 'primary', icon: 'play' })))
  }

  async function startTimer(uid, goal, workout) {
    await cardio.start(uid, goal, workout?.uid ?? null)
    await descanso.stop()
    keepAwake()
    draw()
    fullTimer()
  }

  const timerNote = (timer, seconds) => (timer.paused_at ? 'Em pausa' : !timer.goal ? 'Sem meta' : seconds < timer.goal ? `Faltam ${cardio.clock(timer.goal - seconds)}` : `Meta de ${academia.timeText(timer.goal)} alcançada`)

  /** O cronômetro no alto da tela. */
  function timing() {
    const timer = cardio.current()
    if (!timer) return null
    const time = h('strong', { class: 'fs-2', role: 'timer' })
    const note = h('span', { class: 'text-secondary' })
    let before = cardio.elapsed(timer)
    const update = () => {
      const seconds = cardio.elapsed(timer)
      time.textContent = cardio.clock(seconds)
      note.textContent = timerNote(timer, seconds)
      // Quem volta à tela muito depois não precisa do aviso, e o Android já tocou o dele.
      if (timer.goal && before < timer.goal && seconds >= timer.goal && seconds - timer.goal < 5) {
        if (!cardio.androidWarns()) navigator.vibrate?.([200, 100, 200])
        toast(`Meta alcançada: ${academia.timeText(timer.goal)} de ${dados.find(timer.exercise).name}.`)
      }
      before = seconds
    }
    update()
    if (!timer.paused_at) tickers.push(setInterval(update, 250))
    return h('section', { class: 'cartao', 'aria-label': 'Cronômetro' }, h('h2', { class: 'm-0' }, dados.find(timer.exercise).name),
      h('div', { class: 'd-flex align-items-baseline flex-wrap gap-2' }, time, note),
      h('div', { class: 'acoes mt-2' }, button('Tela cheia', fullTimer, { icon: 'timer' }), pauseButton(timer), button('Terminar', endTimer, { kind: 'primary', icon: 'check' })))
  }

  const pauseButton = (timer, after = () => {}) => button(timer.paused_at ? 'Continuar' : 'Pausar', async () => { await cardio.pause(); keepAwake(); draw(); after() }, { icon: timer.paused_at ? 'play' : 'pause' })

  async function endTimer() {
    const exercise = dados.find(cardio.current()?.exercise)
    const seconds = await cardio.finish()
    if (exercise.rest_seconds && !academia.isCardio(exercise)) await descanso.start(exercise, '')
    letSleep()
    keepAwake()
    opened = null
    toast(`${academia.timeText(seconds)} de ${exercise.name} registrados.`)
    await done()
  }

  /** Só o tempo, sem mais nada na tela. Fechar não para a contagem. */
  function fullTimer() {
    const dialog = h('dialog', { class: 'tempo-cheio', 'aria-label': 'Cronômetro em tela cheia' })
    let counting
    const close = () => dialog.open && dialog.close()
    const show = () => {
      clearInterval(counting)
      const timer = cardio.current()
      if (!timer) return close()
      const [time, note, bar] = [h('div', { class: 'relogio', role: 'timer' }), h('p', { class: 'fs-5' }), h('div', {})]
      const update = () => {
        const seconds = cardio.elapsed(timer)
        time.textContent = cardio.clock(seconds)
        note.textContent = timerNote(timer, seconds)
        bar.style.width = `${Math.min(100, (seconds * 100) / (timer.goal || 1))}%`
      }
      update()
      if (!timer.paused_at) counting = setInterval(update, 250)
      dialog.replaceChildren(...[h('div', { class: 'd-flex align-items-center' }, h('h2', { class: 'flex-fill m-0' }, dados.find(timer.exercise).name), iconButton('Sair da tela cheia', 'close', close)),
        h('div', { class: 'meio' }, time, note, timer.goal > 0 && h('div', { class: 'barra', 'aria-hidden': 'true' }, bar)),
        h('div', { class: 'acoes' }, pauseButton(timer, show), button('Terminar', async () => { await endTimer(); close() }, { kind: 'primary', icon: 'check' })),
        button('Descartar', async () => {
          if (!(await confirm('Descartar este tempo?', 'Ele não entra na academia.', 'Descartar'))) return
          await cardio.discard()
          letSleep()
          close()
          draw()
        }, { kind: 'link', class: 'btn btn-link w-100 mt-2' })])
    }
    dialog.addEventListener('close', () => { clearInterval(counting); dialog.remove() })
    document.getElementById('sheet').append(dialog)
    show()
    dialog.showModal()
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
      field(exercise.counts ? `Hoje. ${WEIGHTS[exercise.counts] ?? 'Carga (kg)'}` : 'Carga de hoje, em kg', weight, `Ela entra na evolução. Se ${exercise.counts === academia.ASSIST ? 'diminuir' : 'subir'}, vira conquista, e dá para desfazer.`),
      h('div', { class: 'acoes' }, button('Salvar', async () => { await academia.setLoad(exercise.uid, academia.toNumber(weight.value)); panel.close(); await done() }, { kind: 'primary', type: 'submit' }))))
  }

  /** Como o peso é contado. Os números já anotados ficam, e a pessoa diz como eles foram contados. */
  function editCounts(exercise) {
    const counts = select(COUNT_OPTIONS, exercise.counts ?? '')
    const earlier = select([['yes', 'Já era assim'], ['no', 'Era do jeito anterior']], exercise.counts ? 'no' : 'yes')
    const written = academia.hasWeights(exercise.uid)
    const save = async () => {
      await academia.setCounts(exercise.uid, counts.value, written ? earlier.value === 'yes' : undefined)
      panel.close()
      await done()
    }
    const panel = sheet(`Peso de ${exercise.name}`, form(save, field('O número é', counts),
      written && field('O que já anotei', earlier, 'Nenhum número muda. Cada jeito de contar tem o próprio recorde, e o volume soma os dois lados.'),
      h('ul', { class: 'text-secondary ps-3' }, academia.COUNTS.filter(([, , about]) => about).map(([, title, about]) => h('li', {}, `${title}. ${about}.`))), null))
  }

  function editSet(exercise, item) {
    const entry = setEntry(exercise.kind, academia.partsOf(item), { way: exercise.kind === 'weight' ? academia.countedOf(item) : '' })
    const panel = sheet(exercise.name, entry.element, h('div', { class: 'acoes' },
      button('Apagar série', async () => { await academia.removeSet(item.uid); panel.close(); await done() }, { kind: 'danger', icon: 'delete' }),
      button('Salvar', async () => {
        const { reps, weight, drops } = entry.values()
        await academia.changeSet(item, reps, weight, drops)
        panel.close()
        await done()
      }, { kind: 'primary' })))
  }

  function addExtra() {
    pickExercise('Outro exercício hoje', academia.exercises(), (uid) => {
      extras.push(uid)
      opened = uid
      draw()
    })
  }

  // Descanso

  /** Com a tela acesa a contagem fica à vista. */
  function keepAwake() {
    const needed = () => descanso.current() || (cardio.current() && !cardio.current().paused_at)
    if (!awake && needed()) navigator.wakeLock?.request('screen').then((lock) => (needed() ? (awake = lock) : lock.release())).catch(() => {})
  }

  function letSleep() {
    awake?.release()
    awake = null
  }

  function endRest() {
    letSleep()
    keepAwake()
    draw()
  }

  function resting() {
    let rest = descanso.current()
    if (!rest) return null
    const clock = h('strong', { class: 'fs-3', role: 'timer' })
    const title = h('span', {}, 'Descanso ')
    // Quem volta à tela muito depois não precisa do aviso, e o Android já tocou o dele.
    const alarm = (text, late) => { if (late < 5000) { if (!descanso.androidWarns()) navigator.vibrate?.([200, 100, 200]); toast(text) } }
    let ready = rest.least <= Date.now()
    let counting
    const update = () => {
      const now = Date.now()
      // Em uma faixa, conta primeiro até o menor tempo e depois até o maior.
      if (!ready && rest.least < rest.most && now >= rest.least) {
        ready = true
        alarm('Já pode começar, se estiver pronto.', now - rest.least)
      }
      title.textContent = ready ? 'Já pode começar. Até ' : 'Descanso '
      const left = Math.max(0, Math.ceil(((ready ? rest.most : rest.least) - now) / 1000))
      clock.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`
      if (now < rest.most) return
      alarm('Descanso terminado. Próxima série!', now - rest.most)
      clearInterval(counting)
      setTimeout(endRest)
    }
    const more = async () => { await descanso.add(30); rest = descanso.current() ?? rest; update() }
    update()
    counting = setInterval(update, 250)
    tickers.push(counting)
    return h('section', { class: 'cartao py-2', 'aria-label': 'Descanso' },
      h('div', { class: 'd-flex align-items-center gap-2' }, icon('timer'), h('span', { class: 'flex-fill' }, title, clock),
        button('+30 s', more, { class: 'btn btn-secondary text-nowrap' }), button('Pular', async () => { await descanso.stop(); endRest() })),
      rest.next && h('p', { class: 'text-secondary m-0' }, `A seguir: ${rest.next}`))
  }

  // Treinos

  function treinos() {
    const mine = academia.workouts()
    const add = button('Novo treino', () => editWorkout(), { icon: 'plus', kind: mine.length ? 'secondary' : 'primary', class: `btn btn-${mine.length ? 'secondary' : 'primary'} w-100` })
    if (!mine.length) return [empty('calendar', 'Monte os treinos da semana', 'Dê um nome, escolha os dias e coloque os exercícios. No dia certo ele já abre sozinho.', add)]
    return [weekCard(), ...mine.map((workout) => {
      const inside = academia.items(workout.uid)
      const options = academia.options(workout.uid)
      return card(
        h('div', { class: 'd-flex align-items-center' }, h('div', { class: 'flex-fill' }, h('h2', { class: 'm-0' }, workout.name),
          h('span', { class: 'text-secondary' }, academia.daysOf(workout).map((number) => academia.WEEKDAYS[number]).join(', ') || 'Sem dia marcado')),
        iconButton(`Editar ${workout.name}`, 'edit', () => editWorkout(workout))),
        ...about(workout),
        inside.map((item, index) => row({
          title: `${index + 1}. ${item.exercise.name}`, detail: `${item.sets} × ${academia.goalText(item.exercise.kind, item.reps, item.reps_max)}${restText(item.exercise)}${item.exercise.notes ? `. ${item.exercise.notes}` : ''}${options.has(item.exercise_id) ? `. ${options.get(item.exercise_id).map((one, place) => `${letter(place + 1)}: ${one.name}`).join('; ')}` : ''}`,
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
    const inside = new Set([...academia.items(workout.uid).map((item) => item.exercise_id), ...academia.places(workout.uid).keys()])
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
    const shift = (text, name, step) => button(text, run(() => academia.moveItem(workout.uid, item.uid, step)), { icon: name, disabled: index + step < 0 || index + step >= total })
    const panel = sheet(item.exercise.name, form(run(() => academia.planItem(item.uid, academia.toNumber(sets.value), ...reps.ends())),
      field('Séries', sets), reps.element,
      h('div', { class: 'acoes' }, shift('Subir', 'up', -1), shift('Descer', 'down', 1)),
      button('Opções no lugar deste', () => { panel.close(); editOptions(workout, item) }, { icon: 'restore', class: 'btn btn-secondary w-100 mt-3' }),
      button('Tirar do treino', run(() => academia.removeItem(item.uid)), { kind: 'danger', icon: 'close' })))
  }

  // Exercícios

  function exercicios() {
    const mine = academia.exercises()
    const buttons = h('div', { class: 'acoes mt-0 mb-3' }, button('Lista pronta', () => pickReady(draw), { icon: 'tasks' }), button('Criar o meu', () => editExercise(), { icon: 'plus' }),
      academia.untold().length > 0 && button('Como o peso é contado', () => tellCounts(draw), { icon: 'dumbbell' }),
      academia.misplaced().length > 0 && button('Arrumar grupos', () => fixGroups(draw), { icon: 'category' }))
    // Um grupo de uma versão mais nova do computador ainda aparece aqui.
    const groups = [...new Set([...academia.MUSCLES, ...mine.map((item) => item.muscle)])].map((muscle) => [muscle, mine.filter((item) => item.muscle === muscle)]).filter(([, group]) => group.length)
    const kinds = Object.fromEntries(academia.KINDS)
    const best = academia.bests()
    return [buttons, !mine.length && h('p', { class: 'text-secondary' }, 'Nenhum exercício ainda.'),
      ...groups.flatMap(([muscle, group]) => [h('h2', { class: 'secao' }, muscle), h('div', { class: 'lista' }, group.map((item) =>
        row({
          picture: listPicture(item), title: item.name,
          detail: (best.has(item.uid) ? academia.bestText(item.kind, best.get(item.uid).at(-1).value, best.get(item.uid).at(-1).counted) : kinds[item.kind]) + (item.rest_seconds ? `, descanso de ${academia.restText(item)}` : ''),
          end: icon('edit', 20), onclick: () => editExercise(item, current(item, best)),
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
    const counts = select(COUNT_OPTIONS, exercise?.counts ?? '')
    const pause = rangeEntry('Descanso, em segundos', exercise?.rest_seconds ?? 90, exercise?.rest_max)
    const drawing = desenhos.drawingPicker(exercise, name)
    const notes = textarea({ value: exercise?.notes ?? '', maxlength: academia.MAX_TEXT, placeholder: 'Ex.: banco na posição 4, ou na máquina' })
    const before = exercise && academia.photoOf(exercise.uid)
    const picture = photoPicker(before)
    const save = async () => {
      const [rest_seconds, rest_max] = pause.ends()
      const uid = await academia.saveExercise({ name: name.value, muscle: muscle.value, kind: kind.value, rest_seconds, rest_max, notes: notes.value, drawing: drawing.value() }, exercise?.uid)
      if (kind.value === 'weight' && counts.value !== (dados.find(uid).counts ?? '')) await academia.setCounts(uid, counts.value)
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
      picture.element, field('Nome', name), field('Grupo muscular', muscle), field('O que anotar', kind), field('O peso é', counts),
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
    const way = values.at(-1)?.counted ?? ''
    const helped = way === academia.ASSIST
    const top = [h('div', { class: 'mb-3' }, picker), kind === 'weight' && !exercise.archived_at
      && button('Atualizar carga', () => editLoad(exercise, current(exercise, bests)), { icon: 'dumbbell', class: 'btn btn-secondary w-100 mb-3' })]
    if (!values.length) return [...top, h('p', { class: 'text-secondary' }, 'Nenhuma série deste exercício ainda.')]
    const days = academia.history(exercise.uid, all)
    const estimate = Math.max(0, ...days.map((item) => item.estimate))
    const name = helped ? 'menor ajuda' : { weight: 'maior carga', reps: 'mais repetições', time: 'maior tempo' }[kind]
    const told = { total: ' total', side: ' cada lado', body: ' extra' }[way] ?? '' // No número não cabe.
    const recent = values.slice(-30)
    return [...top,
      card(h('div', { class: 'numeros recordes' }, [
        [academia.bestText(kind, now), helped ? 'ajuda atual' : kind === 'weight' ? `carga atual${told}` : 'última vez'],
        [academia.bestText(kind, Math[helped ? 'min' : 'max'](...values.map((item) => item.value))), name + told],
        estimate && [academia.weightText(Math.round(estimate * 10) / 10), `máximo estimado${told}`],
        [String(days.length), days.length === 1 ? 'dia treinado' : 'dias treinados'],
      ].filter(Boolean).map(([value, text]) => h('div', {}, h('strong', {}, value), h('span', {}, text))))),
      recent.length > 1 && card(h('h2', {}, `${name[0].toUpperCase()}${name.slice(1)} por dia`), line(recent.map((item) => item.value)),
        h('div', { class: 'd-flex justify-content-between text-secondary' }, [recent[0], recent.at(-1)].map((item) =>
          h('span', {}, `${dayText(item.day)}: ${academia.bestText(kind, item.value, way)}`)))),
      days.length > 0 && h('h2', { class: 'secao' }, 'Últimos treinos'),
      days.length > 0 && h('div', { class: 'lista' }, days.slice(-10).reverse().map((item) => row({ title: dayText(item.day), detail: academia.setsText(kind, item.sets) })))]
  }

  draw()
  return () => {
    stopTicking()
    awake?.release()
    stop()
  }
}

const COUNT_OPTIONS = academia.COUNTS.map(([key, title]) => [key, title])
const countsText = (way) => Object.fromEntries(COUNT_OPTIONS)[way] ?? 'Não informado'
/** A última carga contada como agora, para começar a próxima. */
const current = (exercise, bests) => bests.get(exercise.uid)?.findLast((item) => item.counted === academia.wayOf(exercise))?.value

/** Vários exercícios de uma vez. O que o nome sugere já vem escolhido, para a pessoa conferir. */
function tellCounts(done) {
  const choices = academia.untold().map(([item, suggested]) => [item, select(COUNT_OPTIONS, suggested)])
  const save = async () => {
    for (const [item, choice] of choices) if (choice.value) await academia.setCounts(item.uid, choice.value)
    panel.close()
    done()
  }
  const panel = sheet('Como o peso é contado', h('p', {}, 'Alguns já vêm com uma sugestão pelo nome. Confira antes de salvar. Os números que você anotou não mudam.'),
    choices.map(([item, choice]) => field(item.name, choice)),
    h('div', { class: 'acoes acoes-fixas' }, button('Salvar', save, { kind: 'primary', icon: 'check' })))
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

/** Os campos de uma série, com botões grandes para ajustar sem abrir o teclado. */
const WEIGHTS = { total: 'Peso total (kg)', side: 'Cada lado (kg)', body: 'Carga extra (kg)', [academia.ASSIST]: 'Ajuda (kg)' }
/** Quem baixa o peso no meio da série continua a mesma: o que já foi feito fica escrito em cima, e os campos vão para o
 *  próximo trecho. `parts` são os trechos da série, com um só quando o peso não mudou. */
function setEntry(kind, parts, { way = '', goal = 0 } = {}) {
  const before = parts.slice(0, -1)
  const { weight, reps } = parts.at(-1)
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
  const fields = kind === 'weight' ? [stepper(WEIGHTS[way] ?? 'Carga (kg)', weight, 2.5, 'decimal'), stepper('Repetições', reps, 1)]
    : kind === 'reps' ? [stepper('Repetições', reps, 1)]
      : [stepper('Minutos', Math.floor(reps / 60), 1), stepper('Segundos', reps % 60, 5)]
  const numbers = () => fields.map(({ control }) => academia.toNumber(control.value))
  const all = () => {
    const now = numbers()
    if (kind === 'weight') return [...before, { weight: now[0], reps: now[1] }]
    return [{ weight: 0, reps: kind === 'reps' ? now[0] : now[0] * 60 + now[1] }]
  }
  const put = (part) => { fields[0].control.value = academia.numberText(part.weight); fields[1].control.value = academia.numberText(part.reps); tell() }
  const lowered = h('div', { class: 'd-flex align-items-center gap-2 mb-2', role: 'status' })
  const lower = kind === 'weight' && button(way === academia.ASSIST ? 'Aumentei a ajuda' : 'Baixei o peso', () => {
    const part = all().at(-1)
    if (!(part.reps >= 1) || !(part.weight >= 0)) throw new Error('Diga quantas repetições você fez antes de mudar o peso.')
    const left = goal - before.reduce((sum, item) => sum + item.reps, 0)
    before.push(part)
    put(academia.nextDrop(part, left, way))
  }, { icon: 'down', class: 'btn btn-secondary w-100 mt-3' })
  function tell() {
    lowered.hidden = !before.length
    lowered.classList.toggle('d-flex', before.length > 0)
    if (lower) lower.disabled = before.length >= academia.MAX_DROPS
    lowered.replaceChildren(h('span', { class: 'flex-fill' }, `Nesta série: ${before.map((item, index) => `${academia.weightText(item.weight, index ? '' : way)} × ${item.reps}`).join(' + ')} +`),
      iconButton('Voltar ao trecho anterior', 'restore', () => put(before.pop())))
  }
  tell()
  return {
    element: h('div', {}, lowered, h('div', { class: 'passos' }, fields.map(({ holder }) => holder)), lower),
    setWeight(value) { fields[0].control.value = academia.numberText(value) },
    lowered: () => before.length > 0,
    all,
    /** Repetições (ou segundos), carga e os trechos com menos peso. */
    values() {
      const [first, ...drops] = all()
      return { reps: first.reps, weight: first.weight, drops }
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
