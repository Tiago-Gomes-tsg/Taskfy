// Os dados ao vivo do globo, direto das fontes públicas. Com um computador ligado, o que é pesado vem dele, já resumido.
// A leitura das respostas repete a de taskfy/integrations/world/sources.py.
import * as conexao from '../conexao.js'
import { read as readSite, readJson, readText } from '../internet.js'
import desenho from '../mundo.json'
import { read as readGrib } from './grib.js'

const MINUTE = 60
const HOUR = 3600
const RAD = Math.PI / 180
const now = () => Date.now() / 1000
const number = (value, other = 0) => (value !== null && value !== '' && Number.isFinite(Number(value)) ? Number(value) : other)
/** As fontes às vezes esquecem de dizer que a hora é a de Londres. */
const seconds = (text) => Date.parse(/(Z|[+-]\d\d:?\d\d)$/.test(text) ? text : `${text}Z`) / 1000

export const LAYERS = [
  { key: 'planes', title: 'Aviões', about: 'Perto de onde você olha, e os militares do mundo. Vermelho é emergência.' },
  { key: 'ships', title: 'Navios', every: 3 * MINUTE, about: 'Mar Báltico ao vivo, e navios que informam o tempo no resto do mundo.' },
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

// Os navios chegam como os do computador: linhas de nome, lugar, velocidade, rumo, hora, cor e o resto.
const SHIP_LIFE = 6 * HOUR
const shipColor = (code) => ({ 6: 1, 7: 2, 8: 3 })[Math.floor(number(code) / 10)] ?? 0

export const readShipNames = careful((answer) => new Map(answer.map((item) => [item.mmsi, {
  name: (item.name ?? '').trim(), type: number(item.shipType), destination: (item.destination ?? '').trim(), callsign: (item.callSign ?? '').trim(),
}])))

export const readBalticShips = careful((answer, names) => answer.features.map(({ geometry, properties: info }) => {
  const about = names.get(info.mmsi) ?? {}
  // 102,3 nós e 360 graus querem dizer que o navio não informa.
  const [speed, course] = [number(info.sog), number(info.cog)]
  return [about.name || `Navio ${info.mmsi}`, ...geometry.coordinates.slice(0, 2), speed < 102 ? speed * 0.514444 : 0, course < 360 ? course : 0,
    number(info.timestampExternal) / 1000, shipColor(about.type), { id: info.mmsi, source: 'Fintraffic', ...about }]
}))

/** Navios de qualquer mar que informam o tempo. O boletim esconde o nome e arredonda o lugar. */
export const readFarShips = careful((page, at) => {
  if (!page.includes('Ship Observations Report')) throw new Error('outra página')
  const seen = new Map()
  for (const [, line] of page.slice(0, 4_000_000).matchAll(/<span[^<>]*>\s{0,20}(SHIP\s[^<]{0,400})<\/span>/g)) {
    const parts = line.trim().split(/\s+/)
    if (parts.length < 15 || seen.has(`${parts[2]}/${parts[3]}`)) continue
    const value = (index) => (parts[index] === '-' ? null : Number(parts[index]))
    let when = new Date(at * 1000).setUTCHours(Number(parts[1]), 0, 0, 0) / 1000
    if (when > at + 600) when -= 24 * HOUR
    seen.set(`${parts[2]}/${parts[3]}`, ['Navio em alto-mar', Number(parts[3]), Number(parts[2]), 0, 0, when, 4,
      { source: 'NOAA', wind: value(5), waves: value(7), air: value(11), water: value(12) }])
  }
  return [...seen.values()]
})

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

function pack(values, Kind) {
  const all = new Uint8Array(Kind.from(values).buffer)
  let text = ''
  for (let at = 0; at < all.length; at += 8192) text += String.fromCharCode(...all.subarray(at, at + 8192))
  return btoa(text)
}

/** Fica com um valor a cada dois graus, no mesmo formato em que o computador manda. */
function shrink(grid, scale, Kind) {
  const [low, high] = Kind === Int8Array ? [-128, 127] : [0, 255]
  const small = []
  for (let row = 0; row < GRID.rows; row += 1) {
    for (let column = 0; column < GRID.columns; column += 1) {
      small.push(Math.min(high, Math.max(low, Math.round(grid[row * GRID.step * 360 + column * GRID.step] * scale) || 0)))
    }
  }
  return pack(small, Kind)
}

export const readForecast = careful((data) => {
  const found = {}
  // A temperatura do chão vem antes da do ar, a 2 metros.
  for (const map of readGrib(data)) if (map.instant && map.rows === 181 && map.columns === 360) found[map.code] = map.values
  return {
    temperature: shrink(found['0/0'].map((value) => value - 273.15), 1, Int8Array), rain: shrink(found['1/7'], 36000, Uint8Array),
    clouds: shrink(found['6/1'], 1, Uint8Array), east: shrink(found['2/2'], 2, Int8Array), north: shrink(found['2/3'], 2, Int8Array),
  }
})

export const readAurora = careful((answer) => {
  const grid = new Float32Array(181 * 360)
  for (const [longitude, latitude, chance] of answer.coordinates) grid[(90 - latitude) * 360 + longitude % 360] = chance
  return { taken: seconds(answer['Forecast Time']), aurora: shrink(grid, 1, Uint8Array) }
})

/** O endereço da previsão para a hora pedida, na rodada publicada `back` vezes atrás, e a hora exata dela. */
export function forecastRun(target, at, back) {
  // O modelo roda a cada 6 horas, e cada rodada leva umas 4 horas para sair.
  const run = (Math.floor((at - 3.7 * HOUR) / 21600) - back) * 21600
  const ahead = Math.max(3, Math.round((target - run) / 10800) * 3)
  const [day, hour] = [new Date(run * 1000).toISOString().slice(0, 10).replaceAll('-', ''), new Date(run * 1000).toISOString().slice(11, 13)]
  const options = new URLSearchParams({ dir: `/gfs.${day}/${hour}/atmos`, file: `gfs.t${hour}z.pgrb2.1p00.f${String(ahead).padStart(3, '0')}` })
  for (const name of ['UGRD', 'VGRD', 'TMP', 'PRATE', 'TCDC']) options.set(`var_${name}`, 'on')
  for (const name of ['10_m_above_ground', '2_m_above_ground', 'surface', 'entire_atmosphere']) options.set(`lev_${name}`, 'on')
  return [`https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_1p00.pl?${options}`, run + ahead * HOUR]
}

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

/** O computador ligado responde menor e já lido. Sem ele, ou se ele não souber, o celular busca sozinho. */
async function either(path, direct) {
  const peer = computer()
  if (peer) {
    try {
      const answer = await conexao.ask(peer.id, 'GET', `/mundo/${path}`)
      if (!answer.problem) return answer
    } catch { /* Um Taskfy antigo, ou desligado agora há pouco. */ }
  }
  return direct()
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
  ships: async () => { const answer = await either('navios', ships); return { items: readShips(answer), taken: answer.taken } },
  async satellites() {
    // A CelesTrak bloqueia uma casa que pede a mesma lista muitas vezes, então a do computador vem antes.
    const answer = await either('satelites', async () => {
      const lists = []
      for (const group of ['stations', 'visual']) lists.push(...readSatellites((await readText(CELESTRAK + group)).text))
      return { items: [...new Map(lists.map((item) => [item.id, item])).values()], taken: now() }
    })
    return answer.items ? answer : { items: answer.rows.map(([name, id, ...values]) => satellite(id, name, values)), taken: answer.taken }
  },
}

async function ships() {
  const at = now()
  const names = await fresh('nomes-dos-navios', 6 * HOUR, async () => ({ list: [...readShipNames(await json('https://meri.digitraffic.fi/api/ais/v1/vessels'))] }))
    .catch(() => ({ list: [] })) // Sem os nomes, os navios ainda aparecem.
  const parts = await Promise.allSettled([
    json('https://meri.digitraffic.fi/api/ais/v1/locations').then((answer) => readBalticShips(answer, new Map(names.list))),
    readText('https://www.ndbc.noaa.gov/ship_obs.php?uom=M&time=2').then(({ text }) => readFarShips(text, at)),
  ])
  if (parts.every((part) => part.status === 'rejected')) throw parts[0].reason
  const rows = parts.flatMap((part) => part.value ?? []).filter(([, , , , , when]) => when > at - SHIP_LIFE && when < at + 600)
  return { rows, taken: rows.reduce((last, row) => Math.max(last, row[5]), 0) || at }
}

async function forecast(hours) {
  let problem
  for (let back = 0; back < 4; back += 1) {
    const [url, taken] = forecastRun(now() + hours * HOUR, now(), back)
    try {
      const { bytes: data } = await readSite(url)
      return { ...readForecast(data), taken }
    } catch (error) { problem = error } // A rodada mais nova pode ainda não ter saído.
  }
  throw problem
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
    refused.set(key, { until: now() + 2 * MINUTE, problem: error.message })
    if (!old) throw error
    return { ...old, problem: error.message }
  }
}

export const load = (key) => fresh(key, LAYERS.find((layer) => layer.key === key).every, ASK[key])

// Um decimal são uns 10 km: basta para os aviões e não conta onde a pessoa mora.
export async function planes(place) {
  const url = place
    ? `https://opendata.adsb.fi/api/v3/lat/${place[1].toFixed(1)}/lon/${place[0].toFixed(1)}/dist/${place[2]}`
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
  const answer = await fresh(`tempo-${hours}`, HOUR, () => either(`tempo?horas=${hours}`, () => forecast(hours)))
  // Uma previsão velha demais mostraria o tempo de ontem como o de agora.
  if (Math.abs(answer.taken - now() - hours * HOUR) > 6 * HOUR) throw new Error(answer.problem ?? 'A previsão guardada é antiga.')
  return { ...answer, data: readWeather(answer) }
}

export async function aurora() {
  const answer = await fresh('aurora', 15 * MINUTE, () => either('aurora', async () => readAurora(await json('https://services.swpc.noaa.gov/json/ovation_aurora_latest.json'))))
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
