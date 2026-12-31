// O treino terminado, com as mesmas regras de taskfy/core/services/workout_end.py: mude nos dois.
// As séries são salvas quando são feitas, nunca aqui. Reabrir só tira a marca.
import * as academia from './academia.js'
import * as dados from './dados.js'
import { dayKey } from './tempo.js'
import { ended, titleOf } from './treinos.js'

const KIND = 'gym_end'

/** O que foi feito em uma data, ou nulo. `workout` serve para um que ainda está aberto. Todo número sai das séries, então
 *  corrigir uma série corrige isto também. */
export function training(day = dayKey(new Date()), workout = null) {
  const sets = academia.setsOn(day)
  if (!sets.length) return null
  const today = day === dayKey(new Date())
  const end = academia.endOf(day)
  const used = sets.map((item) => item.workout_id).filter(Boolean)
  const most = [...new Set(used)].reduce((best, uid) => (best && used.filter((one) => one === best).length >= used.filter((one) => one === uid).length ? best : uid), null)
  const chosen = dados.find(end ? end.workout_id : workout ?? most) ?? null
  const done = group(sets)
  const places = chosen && today ? academia.places(chosen.uid) : new Map()
  const made = (uid) => sets.filter((item) => (places.get(item.exercise_id) ?? item.exercise_id) === uid).length
  const cardio = chosen && today ? Math.floor(academia.cardioOn(day) / 60) : 0
  return {
    day, workout: chosen, said: Boolean(end), title: chosen ? titleOf(chosen) : 'Treino livre', sets: sets.length,
    // O dia que acaba também termina o treino, para nada depender de lembrar do botão.
    finished: Boolean(end) || !today,
    done: [...done].map(([uid, items]) => ({ exercise: dados.find(uid), items })).filter((item) => item.exercise),
    // Só hoje: o treino pode ter mudado desde então.
    missing: (chosen && today ? academia.items(chosen.uid) : []).filter((item) => made(item.exercise_id) < item.sets).map((item) => ({ exercise: item.exercise, made: made(item.exercise_id), planned: item.sets })),
    // Minutos feitos e planejados, quando faltam. Também só hoje.
    cardio: chosen && today && cardio < (chosen.cardio ?? 0) ? [cardio, chosen.cardio] : null,
    minutes: academia.minutesOf(sets), volume: academia.lifted(sets), records: academia.recordsOn(day),
  }
}
function group(sets) {
  const found = new Map()
  for (const item of sets) found.set(item.exercise_id, [...found.get(item.exercise_id) ?? [], item])
  return found
}

/** Cada número do resumo com o que ele é. */
export const numbers = ({ sets, done, volume, minutes }) => [
  [String(sets), sets === 1 ? 'série' : 'séries'], [String(done.length), done.length === 1 ? 'exercício' : 'exercícios'],
  volume && [academia.weightText(Math.round(volume * 10) / 10), 'levantados'], minutes && [`${minutes} min`, 'da primeira à última série'],
].filter(Boolean)

export const missingText = ({ missing, cardio }) => [...missing.map((item) => `${item.exercise.name} (${item.made} de ${item.planned} séries)`),
  cardio && `cardio (${cardio[0]} de ${cardio[1]} min)`].filter(Boolean).join('; ')

export const lines = (one) => [numbers(one).map((pair) => pair.join(' ')).join(', '),
  ...one.done.map(({ exercise, items }) => `${exercise.name}: ${academia.setsText(exercise.kind, items)}`),
  one.records.length && `Recordes: ${one.records.map((item) => item.title).join('; ')}`,
  missingText(one) && `Ficou faltando: ${missingText(one)}`].filter(Boolean)

/** Também conclui a tarefa de hoje. A etapa que não foi feita continua aberta nela. */
export async function finish(workout = null) {
  const day = dayKey(new Date())
  const found = training(day, workout)
  if (!found) throw new Error('Registre pelo menos uma série antes de finalizar o treino.')
  if (!found.said) {
    await dados.save(await dados.uidOf(KIND, '', day), KIND, { day, workout_id: found.workout?.uid ?? null })
    if (found.workout) await ended(found.workout.uid)
  }
  return training(day)
}

/** A tarefa continua concluída: reabrir poderia repetir a próxima data dela. Falso quando não estava finalizado. */
export async function reopen() {
  const end = academia.endOf(dayKey(new Date()))
  if (end) await dados.erase(end.uid)
  return Boolean(end)
}
