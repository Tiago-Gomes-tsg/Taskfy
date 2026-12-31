// O descanso entre as séries. Aqui fica só a hora em que ele acaba, então nada precisa continuar rodando: a tela refaz a
// conta, e o Android conta na notificação e avisa com o aplicativo fechado. Veja Descanso.java.
import * as dados from './dados.js'
import { ponte } from './ponte.js'

const KEY = 'gymRest'

/** O descanso de agora: `least` é quando já dá para começar e `most`, em uma faixa, até quando. Nulo quando acabou. */
export function current(now = Date.now()) {
  const rest = dados.get(KEY)
  return rest && rest.most > now ? rest : null
}

async function keep(rest) {
  await dados.set(KEY, rest)
  // Sem esperar: na primeira vez o Android ainda pergunta se o Taskfy pode mostrar notificações.
  if (ponte.native) ponte.restSet(rest).then((state) => { warns = state.shows }).catch((error) => { warns = false; console.warn(error) })
}

/** O Android vai avisar, com som e vibração, e a tela não precisa vibrar também. */
let warns = false
export const androidWarns = () => warns

/** Começa a contar. `next` é o que vem depois, como "2ª série de Supino". */
export const start = ({ rest_seconds: least, rest_max: most }, next, now = Date.now()) =>
  keep(least ? { least: now + least * 1000, most: now + Math.max(least, most || 0) * 1000, next } : null)

export async function add(seconds) {
  const rest = current()
  // Em uma faixa que já passou do menor tempo, só o fim muda.
  if (rest) await keep({ ...rest, least: rest.least > Date.now() ? rest.least + seconds * 1000 : rest.least, most: rest.most + seconds * 1000 })
}

export const stop = () => keep(null)
