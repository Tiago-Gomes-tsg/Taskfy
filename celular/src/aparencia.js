import * as dados from './dados.js'
import * as holo from './holo.js'
import { ponte } from './ponte.js'
import temas from './temas.json' with { type: 'json' }

export const options = Object.entries(temas).map(([key, theme]) => [key, theme.name])
export const current = () => (temas[dados.get('theme')] ? dados.get('theme') : 'dark')

export function apply(key = current(), show = false) {
  const { name, light, glyphs, backdrop, ...colors } = temas[key]
  const root = document.documentElement
  root.dataset.bsTheme = light ? 'light' : 'dark'
  for (const [token, color] of Object.entries(colors)) root.style.setProperty(`--${token.replaceAll('_', '-')}`, color)
  document.querySelector('meta[name=theme-color]').content = colors.bg
  holo.use(key === 'hologram', show)
  ponte.bars(light)
}
