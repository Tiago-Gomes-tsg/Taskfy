// Os dados ao vivo do globo. O que é leve vem direto das fontes públicas. O que é pesado vem do computador, já resumido.
// A leitura das respostas repete a de taskfy/integrations/world/sources.py.
import * as conexao from '../conexao.js'
import { readJson, readText } from '../internet.js'
import desenho from '../mundo.json'

const MINUTE = 60
const HOUR = 3600
const RAD = Math.PI / 180
const now = () => Date.now() / 1000
const number = (value, other = 0) => (value !== null && value !== '' && Number.isFinite(Number(value)) ? Number(value) : other)
/** As fontes às vezes esquecem de dizer que a hora é a de Londres. */
const seconds = (text) => Date.parse(/(Z|[+-]\d\d:?\d\d)$/.test(text) ? text : `${text}Z`) / 1000

export const LAYERS = [
  { key: 'planes', title: 'Aviões', about: 'Perto de onde você olha, e os militares do mundo. Vermelho é emergência.' },
  { key: 'ships', title: 'Navios', pc: true, every: 3 * MINUTE, about: 'Mar Báltico ao vivo, e navios que informam o tempo no resto do mundo.' },
  { key: 'satellites', title: 'Satélites', every: 12 * HOUR, about: 'Estações espaciais e os mais brilhantes.' },
  { key: 'quakes', title: 'Terremotos', every: 5 * MINUTE, about: 'De 2,5 ou mais, nas últimas 24 horas.' },
  { key: 'events', title: 'Incêndios, vulcões e tempestades', every: HOUR, about: 'O que a NASA acompanha agora.' },
  { key: 'launches', title: 'Próximos foguetes', every: HOUR, about: 'De onde saem os lançamentos.' },
]

export const SOURCES = [
  ['Aviões', 'adsb.fi', 'https://adsb.fi'],
  ['Rota dos voos', 'adsbdb (dados de David Taylor e Jim Mason)', 'https://www.adsbdb.com'],
  ['Navios', 'Fintraffic (CC BY 4.0) e NOAA', 'https://www.digitraffic.fi/en/marine-traffic/'],
  ['Satélites', 'CelesTrak', 'https://celestrak.org'],
  ['Terremotos', 'USGS', 'https://earthquake.usgs.gov'],
  ['Incêndios, vulcões e tempestades', 'NASA EONET', 'https://eonet.gsfc.nasa.gov'],
  ['Foguetes', 'The Space Devs', 'https://thespacedevs.com'],
  ['Tempo no mapa', 'NOAA GFS', 'https://www.ncei.noaa.gov/products/weather-climate-models/global-forecast'],
  ['Aurora', 'NOAA SWPC', 'https://www.swpc.noaa.gov/products/aurora-30-minute-forecast'],
  ['Busca de cidades e tempo em um lugar', 'Open-Meteo (CC BY 4.0)', 'https://open-meteo.com'],
  ['Mapa', 'Natural Earth (domínio público)', 'https://www.naturalearthdata.com'],
]

/** Uma fonte que muda de formato vira um aviso, e não um erro sem sentido. */
function careful(read) {
  return (...given) => {
    try {
      return read(...given)
    } catch (error) {
      throw new Error('O site respondeu de um jeito que o Taskfy não entende.', { cause: error })
    }
  }
}

export const readPlanes = careful((answer, at) => (answer.ac ?? answer.aircraft).filter((item) => 'lat' in item && 'lon' in item).map((item) => {
  const military = Boolean(number(item.dbFlags) & 1)
  const distress = ['7500', '7600', '7700'].includes(item.squawk)
  const ground = item.alt_baro === 'ground'
  const callsign = (item.flight ?? '').trim()
  return {
    id: item.hex, name: callsign || (item.r ?? item.hex ?? '').toUpperCase(), lon: item.lon, lat: item.lat,
    height: ground ? 0 : Math.max(0, number(item.alt_baro, number(item.alt_geom))) * 0.0003048,
    speed: number(item.gs) * 0.514444, heading: number(item.track, number(item.true_heading)),
    when: at - number(item.seen_pos), size: distress ? 1 : military ? 0.6 : 0.45, kind: distress ? 2 : military ? 1 : 0,
    callsign, registration: item.r, model: item.desc ?? item.t, squawk: item.squawk, ground, military,
  }
}))

export const readQuakes = careful((answer) => answer.features.map(({ id, properties: info, geometry }) => {
  const magnitude = number(info.mag)
  const [lon, lat, depth] = geometry.coordinates
  return {
    id, name: `Tremor ${magnitude.toFixed(1).replace('.', ',')}`, lon, lat, when: info.time / 1000,
    size: Math.min(1, Math.max(0.25, (magnitude - 1.5) / 5)), kind: magnitude >= 6 ? 2 : magnitude >= 4.5 ? 1 : 0,
    magnitude, place: info.place ?? '', depth: number(depth), tsunami: Boolean(info.tsunami), url: info.url,
  }
}))

export const readEvents = careful((answer) => answer.events.flatMap((item) => {
  const places = item.geometry.filter((place) => place.type === 'Point')
  if (!places.length) return []
  const last = places.at(-1)
  const [kind, type] = desenho.events[item.categories[0].id] ?? [1, 'Evento']
  return [{
    id: item.id, name: item.title, lon: last.coordinates[0], lat: last.coordinates[1], when: seconds(last.date),
    size: kind === 1 || kind === 2 ? 0.8 : 0.45, kind, type, amount: last.magnitudeValue, unit: last.magnitudeUnit,
    path: places.map((place) => place.coordinates.slice(0, 2)), url: item.sources?.[0]?.url,
  }]
}))

export const readLaunches = careful((answer, at) => answer.results.flatMap((item) => {
  const launch = seconds(item.net)
  if (item.pad?.latitude == null || launch < at - HOUR) return []
  return [{
    id: item.id, name: item.name, lon: Number(item.pad.longitude), lat: Number(item.pad.latitude), when: at, size: 0.8, kind: 0,
    launch, exact: ['SEC', 'MIN', 'HR'].includes(item.net_precision?.abbrev), place: item.pad.location?.name,
    company: item.launch_service_provider?.name, ready: item.status?.abbrev === 'Go',
  }]
}))

const station = (name) => /^(ISS \(ZARYA\)|CSS \(TIANHE\))/.test(name)
const ORBIT = ['epoch', 'motion', 'eccentricity', 'inclination', 'node', 'perigee', 'anomaly', 'drag']
const satellite = (id, name, values) => ({ id, name, size: station(name) ? 1 : 0, kind: station(name) ? 1 : 0, orbit: Object.fromEntries(ORBIT.map((key, index) => [key, values[index]])) })

export const readSatellites = careful((csv) => {
  const [head, ...lines] = csv.trim().split(/\r?\n/).map((line) => line.split(','))
  if (!head.includes('MEAN_MOTION')) throw new Error('sem satélites')
  const spin = 2 * Math.PI / 86400
  return lines.map((line) => {
    const get = (name) => line[head.indexOf(name)]
    const angle = (name) => Number(get(name)) * RAD
    // A fonte traz metade da mudança do movimento.
    return satellite(Number(get('NORAD_CAT_ID')), get('OBJECT_NAME').trim(), [
      seconds(get('EPOCH')), Number(get('MEAN_MOTION')) * spin, Number(get('ECCENTRICITY')), angle('INCLINATION'),
      angle('RA_OF_ASC_NODE'), angle('ARG_OF_PERICENTER'), angle('MEAN_ANOMALY'), Number(get('MEAN_MOTION_DOT')) * 2 * spin / 86400])
  })
})

export const readShips = careful(({ rows }) => rows.map(([name, lon, lat, speed, heading, when, kind, raw], index) =>
  ({ ...raw, id: raw.id ?? `mar-${index}`, name, lon, lat, speed, heading, when, kind, size: 0.5 })))

const bytes = (text, Kind) => new Kind(Uint8Array.from(atob(text), (letter) => letter.charCodeAt(0)).buffer)
/** Linhas de 90° a -90° e colunas de 0° a 358° leste, de 2 em 2 graus. */
export const GRID = { rows: 91, columns: 180, step: 2 }

export const readWeather = careful((answer) => ({
  temperature: Float32Array.from(bytes(answer.temperature, Int8Array)),
  rain: Float32Array.from(bytes(answer.rain, Uint8Array), (value) => value / 10),
  clouds: Float32Array.from(bytes(answer.clouds, Uint8Array)),
  east: Float32Array.from(bytes(answer.east, Int8Array), (value) => value / 2),
  north: Float32Array.from(bytes(answer.north, Int8Array), (value) => value / 2),
}))

export function sample(grid, longitude, latitude) {
  const x = ((longitude % 360) + 360) % 360 / GRID.step
  const y = Math.min(GRID.rows - 1.001, Math.max(0, (90 - latitude) / GRID.step))
  const [left, top] = [Math.floor(x) % GRID.columns, Math.floor(y)]
  const [dx, dy] = [x - Math.floor(x), y - top]
  const at = (row, column) => grid[row * GRID.columns + column % GRID.columns]
  return (at(top, left) * (1 - dx) + at(top, left + 1) * dx) * (1 - dy) + (at(top + 1, left) * (1 - dx) + at(top + 1, left + 1) * dx) * dy
}

// Pedidos. Cada resposta fica guardada, para o globo abrir na hora e funcionar sem internet.

const computer = () => conexao.peers().find((peer) => conexao.isOnline(peer.id))
export const hasComputer = () => Boolean(computer())

async function fromComputer(path) {
  const peer = computer()
  if (!peer) throw new Error('Precisa do Taskfy aberto no computador.')
  try {
    return await conexao.ask(peer.id, 'GET', `/mundo/${path}`)
  } catch (error) {
    if (error.status === 404) throw new Error(`Atualize o Taskfy em ${peer.name} para ver isto aqui.`, { cause: error })
    throw error
  }
}

async function json(url) {
  const answer = await readJson(url)
  if (!answer) throw new Error('O site respondeu de um jeito que o Taskfy não entende.')
  return answer
}

const CELESTRAK = 'https://celestrak.org/NORAD/elements/gp.php?FORMAT=csv&GROUP='
const ASK = {
  quakes: async () => ({ items: readQuakes(await json('https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson')) }),
  events: async () => ({ items: readEvents(await json('https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=500')) }),
  launches: async () => ({ items: readLaunches(await json('https://ll.thespacedevs.com/2.3.0/launches/upcoming/?limit=20&hide_recent_previous=true'), now()) }),
  ships: async () => { const answer = await fromComputer('navios'); return { items: readShips(answer), taken: answer.taken } },
  async satellites() {
    // A CelesTrak bloqueia uma casa que pede a mesma lista muitas vezes, então a do computador vem antes.
    if (hasComputer()) {
      try {
        const answer = await fromComputer('satelites')
        return { items: answer.rows.map(([name, id, ...values]) => satellite(id, name, values)), taken: answer.taken }
      } catch { /* O computador não sabe responder: pede direto. */ }
    }
    const lists = []
    for (const group of ['stations', 'visual']) lists.push(...readSatellites((await readText(CELESTRAK + group)).text))
    return { items: [...new Map(lists.map((item) => [item.id, item])).values()] }
  },
}

const store = () => caches.open('mundo')

async function kept(key) {
  try { return await (await (await store()).match(`/mundo/${key}`))?.json() } catch { return undefined }
}

async function keep(key, value) {
  try { await (await store()).put(`/mundo/${key}`, new Response(JSON.stringify(value))) } catch { /* Sem espaço, o globo só não guarda. */ }
}

const refused = new Map()

/** Entrega a cópia guardada se ela é nova. Senão pede outra, e fica com a velha se não der. */
async function fresh(key, every, ask) {
  const old = await kept(key)
  if (old && now() - old.asked < every) return old
  const refusal = refused.get(key)
  if (refusal && now() < refusal.until) {
    if (old) return { ...old, problem: refusal.problem }
    throw new Error(refusal.problem)
  }
  try {
    const answer = await ask()
    refused.delete(key)
    const value = { taken: now(), ...answer, asked: now() }
    await keep(key, value)
    return value
  } catch (error) {
    // Quem recusa é deixado em paz por um tempo.
    if (!error.message.includes('computador')) refused.set(key, { until: now() + 2 * MINUTE, problem: error.message })
    if (!old) throw error
    return { ...old, problem: error.message }
  }
}

export const load = (key) => fresh(key, LAYERS.find((layer) => layer.key === key).every, ASK[key])

export async function planes(place) {
  const url = place
    ? `https://opendata.adsb.fi/api/v3/lat/${place[1].toFixed(2)}/lon/${place[0].toFixed(2)}/dist/${place[2]}`
    : 'https://opendata.adsb.fi/api/v2/mil'
  return readPlanes(await json(url), now())
}

export async function route(callsign) {
  // Só voos de companhias têm rota, como GLO1234.
  if (!/^[A-Z]{3}[0-9][0-9A-Z]{0,4}$/.test(callsign)) return null
  const found = (await readJson(`https://api.adsbdb.com/v0/callsign/${callsign}`))?.response?.flightroute
  if (!found) return null
  const airport = (item) => ({ code: item.iata_code, city: item.municipality, lon: Number(item.longitude), lat: Number(item.latitude) })
  return { airline: found.airline?.name, origin: airport(found.origin), destination: airport(found.destination) }
}

export async function weather(hours = 0) {
  const answer = await fresh(`tempo-${hours}`, HOUR, () => fromComputer(`tempo?horas=${hours}`))
  // Uma previsão velha demais mostraria o tempo de ontem como o de agora.
  if (Math.abs(answer.taken - now() - hours * HOUR) > 6 * HOUR) throw new Error(answer.problem ?? 'A previsão guardada é antiga.')
  return { ...answer, data: readWeather(answer) }
}

export async function aurora() {
  const answer = await fresh('aurora', 15 * MINUTE, () => fromComputer('aurora'))
  if (now() - answer.taken > 3 * HOUR) throw new Error(answer.problem ?? 'A previsão guardada é antiga.')
  return { ...answer, data: { aurora: Float32Array.from(bytes(answer.aurora, Uint8Array)) } }
}

const spots = new Map()

/** O tempo agora em um lugar. O endereço leva o lugar arredondado, com cerca de 10 km de folga. */
export async function weatherAt(longitude, latitude) {
  const key = `${latitude.toFixed(1)}/${longitude.toFixed(1)}`
  if (now() - (spots.get(key)?.at ?? 0) < 15 * MINUTE) return spots.get(key).value
  const { current } = await json(`https://api.open-meteo.com/v1/forecast?latitude=${latitude.toFixed(1)}&longitude=${longitude.toFixed(1)}&current=temperature_2m,precipitation,cloud_cover,wind_speed_10m,wind_direction_10m&timeformat=unixtime`)
  const value = careful(() => ({ temperature: current.temperature_2m, rain: current.precipitation * 3600 / (current.interval || 900), clouds: current.cloud_cover, wind: current.wind_speed_10m, from: current.wind_direction_10m }))()
  spots.set(key, { at: now(), value })
  return value
}

export async function places(name) {
  if (name.trim().length < 2) throw new Error('Escreva o nome da cidade.')
  const found = await json(`https://geocoding-api.open-meteo.com/v1/search?count=6&language=pt&name=${encodeURIComponent(name.trim().slice(0, 80))}`)
  return (found.results ?? []).map((item) => ({ name: item.name, area: [item.admin1, item.country].filter(Boolean).join(', '), lon: item.longitude, lat: item.latitude }))
}
