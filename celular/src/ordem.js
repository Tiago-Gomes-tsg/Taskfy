// Ordenar com localeCompare e um idioma prepara tudo de novo a cada comparação. Isto prepara uma vez.
const names = new Intl.Collator('pt-BR')

export const byName = (a, b) => names.compare(a, b)

const numbers = new Intl.Collator('pt-BR', { numeric: true })
/** O número 2 antes do 10, como em uma série de quadrinhos. */
export const byNumber = (a, b) => numbers.compare(a, b)

/** Datas gravadas como texto, da mais nova para a mais antiga. */
export const newest = (a, b) => (String(a) < String(b) ? 1 : String(a) > String(b) ? -1 : 0)
