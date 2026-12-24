// O que a tela conta sobre cada coisa do globo. Os textos são os de taskfy/ui/world/details.py.
import desenho from '../mundo.json'
import { formatMoment } from '../tempo.js'
import { geographic, isDay, lit, position, sunTimes, turn } from './ceu.js'

const WINDS = ['norte', 'nordeste', 'leste', 'sudeste', 'sul', 'sudoeste', 'oeste', 'noroeste']
const now = () => Date.now() / 1000
export const number = (value, digits = 0) => value.toLocaleString('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
export const compass = (degrees) => WINDS[Math.round(degrees / 45) % 8]
export const clock = (moment) => formatMoment(moment * 1000)

export function ago(moment, at = now()) {
  const passed = Math.max(0, at - moment)
  if (passed < 60) return 'agora'
  if (passed < 3600) return `há ${Math.floor(passed / 60)} min`
  if (passed < 86400) return `há ${Math.floor(passed / 3600)} h`
  const days = Math.floor(passed / 86400)
  return `há ${days} ${days > 1 ? 'dias' : 'dia'}`
}

function until(moment) {
  const left = moment - now()
  if (left <= 0) return 'agora'
  const [days, hours, minutes] = [Math.floor(left / 86400), Math.floor(left % 86400 / 3600), Math.floor(left % 3600 / 60)]
  if (days) return `em ${days} d ${hours} h`
  return hours ? `em ${hours} h ${minutes} min` : `em ${minutes} min`
}

export const spot = (lon, lat) => `${number(Math.abs(lat), 2)}° ${lat >= 0 ? 'N' : 'S'}, ${number(Math.abs(lon), 2)}° ${lon >= 0 ? 'L' : 'O'}`

/** De "68 km ENE of Chignik, Alaska" para "68 km a leste-nordeste de Chignik, Alaska". */
export function quakePlace(text) {
  const [, far, way, place] = /^(\d+) km ([NSEW]{1,3}) of (.+)$/.exec(text) ?? []
  if (!far) return text
  const words = { N: 'norte', S: 'sul', E: 'leste', W: 'oeste', NE: 'nordeste', NW: 'noroeste', SE: 'sudeste', SW: 'sudoeste' }
  return `${far} km a ${words[way] ?? `${words[way[0]]}-${words[way.slice(1)]}`} de ${place}`
}

const ABOUT = {
  planes(item, route) {
    const alert = { 7500: 'Sequestro', 7600: 'Sem rádio', 7700: 'Emergência' }[item.squawk]
    return [item.military ? 'Avião militar' : 'Avião', [
      ['Alerta', alert && `${alert} (código ${item.squawk})`],
      ['Companhia', route?.airline],
      ['De', route && `${route.origin.city} (${route.origin.code})`],
      ['Para', route && `${route.destination.city} (${route.destination.code})`],
      ['Modelo', item.model],
      ['Matrícula', item.registration],
      ['Altitude', item.ground ? 'No chão' : `${number(item.height * 1000)} m`],
      ['Velocidade', `${number(item.speed * 3.6)} km/h`],
      ['Rumo', item.speed > 5 && compass(item.heading)],
      ['Ouvido', ago(item.when)],
    ]]
  },
  ships(item) {
    const moves = item.speed > 0.3
    const reads = (value, digits, unit, scale = 1) => value != null && `${number(value * scale, digits)} ${unit}`
    return ['Navio', item.source === 'NOAA' ? [
      ['Vento', reads(item.wind, 0, 'km/h', 3.6)], ['Ondas', reads(item.waves, 1, 'm')], ['Ar', reads(item.air, 1, '°C')], ['Água', reads(item.water, 1, '°C')],
      ['Identificação', 'A NOAA esconde o nome do navio.'], ['Posição', ago(item.when)], ['Fonte', item.source],
    ] : [
      ['Tipo', desenho.ships[Math.floor((item.type ?? 0) / 10)]], ['Destino', item.destination],
      ['Velocidade', moves ? `${number(item.speed * 3.6)} km/h` : 'Parado'], ['Rumo', moves && compass(item.heading)],
      ['MMSI', String(item.id)], ['Posição', ago(item.when)], ['Fonte', item.source],
    ]]
  },
  satellites(item) {
    const [here, later] = [position(item.orbit, now()), position(item.orbit, now() + 1)]
    const [lon, lat, height] = geographic(turn(here, now()))
    return ['Satélite', [
      ['Altura', `${number(height)} km`],
      ['Velocidade', `${number(Math.hypot(...later.map((value, axis) => value - here[axis])) * 3600)} km/h`],
      ['Uma volta', `${number(2 * Math.PI / item.orbit.motion / 60)} min`],
      ['Acima de', spot(lon, lat)],
      ['Agora', lit(here, now()) ? 'No sol' : 'Na sombra da Terra'],
      ['Número', String(item.id)],
    ]]
  },
  quakes: (item) => ['Terremoto', [
    ['Magnitude', number(item.magnitude, 1)], ['Lugar', quakePlace(item.place)], ['Profundidade', `${number(item.depth)} km`],
    ['Quando', `${clock(item.when)} (${ago(item.when)})`], ['Tsunami', item.tsunami && 'Há um aviso para esta região. Veja a página oficial.'],
  ]],
  events(item) {
    const [unit, scale] = { kts: ['km/h', 1.852], acres: ['hectares', 0.4047] }[item.unit] ?? [item.unit, 1]
    return [item.type, [
      ['Visto', ago(item.when)],
      [item.unit === 'kts' ? 'Força do vento' : 'Tamanho', item.amount && `${number(item.amount * scale)} ${unit}`],
    ]]
  },
  launches: (item) => ['Lançamento', [
    ['Quando', item.exact ? clock(item.launch) : `${clock(item.launch).split(',')[0]}, hora a definir`], ['Falta', until(item.launch)],
    ['De', item.place], ['Empresa', item.company], ['Situação', item.ready ? 'Confirmado' : 'A confirmar'],
  ]],
}

/** O tipo da coisa e as linhas sobre ela. */
export function describe(key, item, route) {
  const [kind, lines] = ABOUT[key](item, route)
  return [kind, lines.filter(([, text]) => text)]
}

export function weatherLines({ temperature, rain, clouds, wind, from }) {
  let look = clouds < 25 ? 'céu limpo' : clouds < 65 ? 'algumas nuvens' : 'nublado'
  if (rain >= 0.1) look = temperature < 0.5 ? 'neve' : rain < 2.5 ? 'chuva fraca' : rain < 10 ? 'chuva' : 'chuva forte'
  return [['Tempo', `${number(temperature)} °C, ${look}`], ['Vento', `${number(wind)} km/h, do ${compass(from)}`]]
}

export function sunLines(lon, lat) {
  const day = isDay(lon, lat, now())
  const { rise, set } = sunTimes(lon, lat, now())
  if (!rise && !set) return [['Sol', day ? 'Não se põe hoje' : 'Não nasce hoje']]
  const events = [[rise, 'Nascer do sol'], [set, 'Pôr do sol']].filter(([moment]) => moment).sort((a, b) => a[0] - b[0])
  return [['Agora', day ? 'Dia' : 'Noite'], ...events.map(([moment, title]) => [title, clock(moment)])]
}
