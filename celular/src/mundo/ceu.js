// Onde estão o Sol e os satélites, calculado aqui mesmo. As contas são as de taskfy/core/world/sky.py.
export const EARTH_KM = 6378.137
const FLATTENING = 1 / 298.257223563
const SQUARE = FLATTENING * (2 - FLATTENING)
const MU = 398600.4418
const J2 = 1.08262668e-3
const DAY = 86400
const RAD = Math.PI / 180

export const wrap = (degrees) => ((degrees + 180) % 360 + 360) % 360 - 180
export const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
const days = (when) => (when - 946728000) / DAY
const sidereal = (when) => ((280.46061837 + 360.98564736629 * days(when)) % 360) * RAD

/** Direção do Sol no céu que não gira com a Terra. */
function sunDirection(when) {
  const mean = (357.529 + 0.98560028 * days(when)) * RAD
  const longitude = (280.459 + 0.98564736 * days(when) + 1.915 * Math.sin(mean) + 0.020 * Math.sin(2 * mean)) * RAD
  const tilt = (23.439 - 0.00000036 * days(when)) * RAD
  return [Math.cos(longitude), Math.cos(tilt) * Math.sin(longitude), Math.sin(tilt) * Math.sin(longitude)]
}

/** Do céu parado para a Terra que gira. */
export function turn([x, y, z], when) {
  const cosine = Math.cos(sidereal(when))
  const sine = Math.sin(sidereal(when))
  return [x * cosine + y * sine, y * cosine - x * sine, z]
}

export const sun = (when) => turn(sunDirection(when), when)

/** Um lugar do mapa como ponto da esfera. */
export function unit(longitude, latitude, radius = 1) {
  const flat = Math.cos(latitude * RAD) * radius
  return [flat * Math.cos(longitude * RAD), flat * Math.sin(longitude * RAD), Math.sin(latitude * RAD) * radius]
}

/** Quilômetros a partir do centro da Terra, no céu que não gira. */
export function position(orbit, when) {
  const time = when - orbit.epoch
  const axis = Math.cbrt(MU / orbit.motion ** 2)
  const ratio = 1 - orbit.eccentricity ** 2
  const pull = 1.5 * J2 * (EARTH_KM / (axis * ratio)) ** 2 * orbit.motion
  const cosine = Math.cos(orbit.inclination)
  const node = orbit.node - pull * cosine * time
  const perigee = orbit.perigee + pull * (2 - 2.5 * Math.sin(orbit.inclination) ** 2) * time
  const mean = (orbit.anomaly + orbit.motion * time + 0.5 * orbit.drag * time ** 2) % (2 * Math.PI)
  let eccentric = mean + orbit.eccentricity * Math.sin(mean)
  for (let step = 0; step < 6; step += 1) {
    eccentric -= (eccentric - orbit.eccentricity * Math.sin(eccentric) - mean) / (1 - orbit.eccentricity * Math.cos(eccentric))
  }
  const x = axis * (Math.cos(eccentric) - orbit.eccentricity)
  const y = axis * Math.sqrt(ratio) * Math.sin(eccentric)
  const along = x * Math.cos(perigee) - y * Math.sin(perigee)
  const across = x * Math.sin(perigee) + y * Math.cos(perigee)
  return [
    along * Math.cos(node) - across * cosine * Math.sin(node),
    along * Math.sin(node) + across * cosine * Math.cos(node),
    across * Math.sin(orbit.inclination),
  ]
}

/** Longitude, latitude e altura em quilômetros. */
export function geographic([x, y, z]) {
  const flat = Math.hypot(x, y)
  let latitude = Math.atan2(z, flat * (1 - SQUARE))
  const normal = () => EARTH_KM / Math.sqrt(1 - SQUARE * Math.sin(latitude) ** 2)
  for (let step = 0; step < 3; step += 1) latitude = Math.atan2(z + SQUARE * normal() * Math.sin(latitude), flat)
  const height = Math.hypot(flat, z + SQUARE * normal() * Math.sin(latitude)) - normal()
  return [Math.atan2(y, x) / RAD, latitude / RAD, height]
}

/** Se o Sol ilumina um ponto do céu parado, ou se ele está na sombra da Terra. */
export function lit(place, when) {
  const light = sunDirection(when)
  const along = dot(place, light)
  return along > 0 || Math.hypot(...place.map((value, axis) => value - along * light[axis])) > EARTH_KM
}

/** Quando um satélite brilha no céu escuro, a pelo menos 15° do horizonte no melhor momento. */
export function passes(orbit, longitude, latitude, start, hours = 120) {
  const up = unit(longitude, latitude)
  const normal = EARTH_KM / Math.sqrt(1 - SQUARE * up[2] ** 2)
  const ground = [up[0] * normal, up[1] * normal, up[2] * normal * (1 - SQUARE)]
  const east = unit(longitude + 90, 0)
  const north = unit(longitude, latitude + 90)
  const found = []
  let open = null
  for (let when = start; when < start + hours * 3600; when += 15) {
    const still = position(orbit, when)
    const ray = turn(still, when).map((value, axis) => value - ground[axis])
    const height = Math.asin(dot(ray, up) / Math.hypot(...ray)) / RAD
    // A conta mais barata primeiro: quase sempre ele está abaixo do horizonte.
    if (height > 10 && dot(sun(when), up) < Math.sin(-6 * RAD) && lit(still, when)) {
      const side = (Math.atan2(dot(ray, east), dot(ray, north)) / RAD + 360) % 360
      open ??= { start: when, height: 0, from: side }
      Object.assign(open, { end: when, to: side, height: Math.max(open.height, height) })
    } else if (open) {
      if (open.height >= 15 && open.end > open.start) found.push(open)
      open = null
    }
  }
  return found
}

export const isDay = (longitude, latitude, when) => dot(sun(when), unit(longitude, latitude)) > Math.sin(-0.833 * RAD)

/** O próximo nascer e o próximo pôr do sol, ou nulo onde ele não cruza o horizonte em um dia. */
export function sunTimes(longitude, latitude, when) {
  const times = { rise: null, set: null }
  let before = isDay(longitude, latitude, when)
  for (let moment = when + 60; moment < when + DAY + 300; moment += 60) {
    const now = isDay(longitude, latitude, moment)
    if (now !== before) times[now ? 'rise' : 'set'] ??= moment - 60
    before = now
  }
  return times
}
