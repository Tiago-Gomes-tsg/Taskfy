import assert from 'node:assert/strict'
import { test } from 'node:test'
import { register } from 'node:module'

// O Node só lê JSON com um aviso que o Vite não usa.
register(`data:text/javascript,${encodeURIComponent(`export async function load(url, context, next) {
  return url.endsWith('.json') ? next(url, { ...context, importAttributes: { type: 'json' } }) : next(url, context)
}`)}`)
const ceu = await import('../src/mundo/ceu.js')
const contas = await import('../src/mundo/contas.js')
const fontes = await import('../src/mundo/fontes.js')
const textos = await import('../src/mundo/textos.js')

// A mesma estação e a mesma hora de tests/test_world.py. Os resultados são os do PC.
const NOW = 1798081200
const ISS = `OBJECT_NAME,OBJECT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY,EPHEMERIS_TYPE,CLASSIFICATION_TYPE,NORAD_CAT_ID,ELEMENT_SET_NO,REV_AT_EPOCH,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT
ISS (ZARYA),1998-067A,2026-12-23T15:20:44.780352,15.49966089,.0006743,51.6328,82.4039,159.3593,200.7669,0,U,25544,999,60112,.0001,.00005,0
`
const near = (value, wanted, slack) => assert.ok(Math.abs(value - wanted) < slack, `${value} longe de ${wanted}`)

test('a estação espacial e o Sol estão onde o PC diz', () => {
  const [{ orbit, id }] = fontes.readSatellites(ISS)
  assert.equal(id, 25544)
  const [lon, lat, height] = ceu.geographic(ceu.turn(ceu.position(orbit, NOW), NOW))
  near(lon, 129.5435, 0.001)
  near(lat, -9.0598, 0.001)
  near(height, 413.397, 0.01)
  const [x, y, z] = ceu.sun(NOW)
  near(Math.atan2(y, x) * 180 / Math.PI, 134.8403, 0.001)
  near(Math.asin(z) * 180 / Math.PI, -23.4155, 0.001)
  const { rise, set } = ceu.sunTimes(-46.6, -23.5, NOW)
  near(rise, 1798100280, 61)
  near(set, 1798149180, 61)
  const [first, second, third] = ceu.passes(orbit, -46.6, -23.5, NOW)
  assert.deepEqual([first.start - NOW, first.end - NOW, second.start - NOW], [74280, 74385, 163530])
  near(third.height, 61.1, 0.01)
  near(third.from, 215.12, 0.01)
})

test('o que está embaixo do dedo é o que foi desenhado', () => {
  const eye = { lon: -50, lat: -10, zoom: 3 }
  const [x, y] = contas.projector(eye, 375, 700)(ceu.unit(-46, -14))
  const [lon, lat] = contas.ground(eye, x, y, 375, 700)
  near(lon, -46, 1e-6)
  near(lat, -14, 1e-6)
  assert.equal(contas.projector(eye, 375, 700)(ceu.unit(130, 10)), null)
  assert.equal(contas.ground({ ...eye, zoom: 1 }, 1, 1, 375, 700), null)
})

test('aviões seguem voando e o que o site esquece não atrapalha', () => {
  const [plane, military] = fontes.readPlanes({ ac: [
    { hex: 'e4', flight: 'GLO1234 ', lat: 0, lon: 0, alt_baro: 35000, gs: 480, track: 90, seen_pos: 0, squawk: '7700' },
    { hex: 'ae', r: 'fab1', lat: 1, lon: 1, alt_baro: 'ground', dbFlags: 1 }, { hex: 'x' }] }, NOW)
  assert.deepEqual([plane.name, plane.kind, military.name, military.kind, military.height], ['GLO1234', 2, 'FAB1', 1, 0])
  const [[x, y]] = contas.moving(plane, NOW + 600)
  near(Math.atan2(y, x) * 180 / Math.PI, 1.332, 0.01)
  assert.throws(() => fontes.readPlanes({}, NOW), /não entende/)
})

test('o tempo do PC é lido, pintado e o vento anda para onde sopra', () => {
  const grid = (value, Kind) => Buffer.from(new Kind(91 * 180).fill(value).buffer).toString('base64')
  const weather = fontes.readWeather({ temperature: grid(-40, Int8Array), rain: grid(5, Uint8Array), clouds: grid(200, Uint8Array), east: grid(20, Int8Array), north: grid(0, Int8Array) })
  assert.deepEqual([weather.temperature[0], weather.rain[9], weather.clouds[3], weather.east[7]], [-40, 0.5, 200, 10])
  near(fontes.sample(weather.east, 359.5, -90), 10, 1e-6)
  const { pixels } = contas.paint(weather, 'temperature', { stops: [[-40, [1, 2, 3], 1], [0, [9, 9, 9], 1]] })
  assert.deepEqual([...pixels.slice(0, 4)], [1, 2, 3, 255])
  const lines = contas.windLines(weather, { lon: 0, lat: 0, zoom: 4 }, 5, 3)
  assert.equal(lines.length, 5 * 2 * 12)
  for (let at = 0; at < lines.length; at += 12) assert.ok(Math.atan2(lines[at + 7], lines[at + 6]) > Math.atan2(lines[at + 1], lines[at]))
})

test('os textos estão em português', () => {
  assert.equal(textos.quakePlace('68 km ENE of Chignik, Alaska'), '68 km a leste-nordeste de Chignik, Alaska')
  assert.equal(textos.compass(350), 'norte')
  assert.equal(textos.spot(-46.633, -23.55), '23,55° S, 46,63° O')
  assert.equal(textos.weatherLines({ temperature: -3, rain: 1, clouds: 90, wind: 1234, from: 90 })[0][1], '-3 °C, neve')
})
