// O globo com aviões, navios, satélites, tempo e o que acontece na Terra agora.
import * as dados from '../dados.js'
import desenho from '../mundo.json'
import { EARTH_KM, passes, position, turn, unit } from '../mundo/ceu.js'
import { curve, direction, distance, paint, stopColor, strip } from '../mundo/contas.js'
import * as fontes from '../mundo/fontes.js'
import { Globe, loadAtlas } from '../mundo/globo.js'
import { ago, clock, compass, describe, number, spot, sunLines, weatherLines } from '../mundo/textos.js'
import { button, card, field, h, iconButton, input, loading, row, select, sheet, toast } from '../tela.js'

export const [title, tab, parent, full, still] = ['Mundo', 'mais', 'mais', true, true]
export const actions = () => [
  iconButton('Procurar cidade', 'search', () => screen?.search()),
  iconButton('Perto de mim', 'home', () => screen?.near()),
  iconButton('Camadas', 'list', () => screen?.choose()),
]

const PAINTS = [['', 'Sem pintura'], ...Object.entries(desenho.scales).map(([key, scale]) => [key, scale.title])]
const TIMES = [[0, 'Agora'], [6, 'Em 6 horas'], [12, 'Em 12 horas'], [24, 'Amanhã'], [48, 'Em 2 dias'], [72, 'Em 3 dias']]
const PLANE_LIFE = 300 // Um avião que ninguém ouve há mais tempo sai do globo.
const REST = 180 // Sem toque por este tempo, para de perguntar por aviões.
const now = () => Date.now() / 1000
let screen = null

export function render(place) {
  const world = { layers: {}, home: null, spin: false, ...dados.get('world') }
  const save = (changes) => { Object.assign(world, changes); return dados.set('world', { ...world }) }
  const isOn = (key) => world.layers[key] ?? true
  const said = {} // O que contar de cada camada: { count, taken, problem }.
  const next = {}
  const planes = new Map()
  const trails = new Map()
  const routes = new Map()
  let planesAsked = { near: 0, military: 0, at: [999, 999] }
  let paintKind = ''
  let hours = 0
  let wind = false
  let tellStates = () => {}
  let open = true
  let shown = () => {}

  const globe = new Globe({ picked: pick, ground: pickGround, moved: () => tend() })
  globe.spinning = world.spin
  globe.home = world.home
  if (world.home) Object.assign(globe.eye, { lon: world.home.lon, lat: Math.max(-60, Math.min(60, world.home.lat)) })
  const waiting = h('div', { class: 'mundo-espera' }, loading('Ligando o globo…'))
  const info = h('section', { class: 'mundo-cartao', 'aria-live': 'polite', hidden: true })
  const legend = h('div', { class: 'mundo-legenda', hidden: true })
  place.append(h('div', { class: 'mundo' }, globe.canvas, globe.names, waiting, legend,
    h('div', { class: 'mundo-botoes' },
      iconButton('Aproximar', 'plus', () => globe.zoomBy(1.8)), iconButton('Afastar', 'minus', () => globe.zoomBy(1 / 1.8)),
      iconButton('Ver o globo inteiro', 'globe', () => { globe.following = false; globe.flyTo(globe.eye.lon, globe.eye.lat, 1) })),
    info))

  loadAtlas().then((map) => {
    if (!open) return
    globe.start(map)
    waiting.remove()
    tend()
  }).catch((error) => waiting.replaceChildren(h('p', { class: 'vazio', role: 'alert' }, error.message)))

  // Dados. Nada é pedido com o aplicativo fora da tela.

  function tend() {
    if (!open || document.hidden || !globe.map) return
    for (const { key, every } of fontes.LAYERS) {
      if (!isOn(key) || key === 'planes' || now() < (next[key] ?? 0)) continue
      next[key] = now() + 60
      fontes.load(key).then(({ items, taken, problem }) => {
        if (!open || !isOn(key)) return
        next[key] = now() + (problem ? 60 : every)
        said[key] = { count: items.length, taken, problem }
        globe.setLayer(key, items)
      }, (error) => { said[key] = { problem: error.message } }).finally(() => tellStates())
    }
    if (isOn('planes')) askPlanes()
    shown()
  }

  function askPlanes() {
    const rest = (performance.now() - globe.touched) / 1000 > REST
    const { lon, lat, zoom } = globe.eye
    const moved = distance(planesAsked.at, [lon, lat]) > 250
    if (!rest && now() - planesAsked.military > 120) {
      planesAsked.military = now()
      fontes.planes().then(addPlanes, planesFailed)
    } else if (!rest && now() - planesAsked.near > (moved ? 4 : zoom > 2.5 ? 15 : 30)) {
      planesAsked = { ...planesAsked, near: now(), at: [lon, lat] }
      fontes.planes([lon, lat, zoom > 8 ? 100 : 250]).then(addPlanes, planesFailed)
    }
  }

  const planesFailed = (error) => {
    said.planes = { ...said.planes, problem: error.message }
    planesAsked.near = planesAsked.military = now() + 30
    tellStates()
  }

  function addPlanes(found) {
    if (!open || !isOn('planes')) return
    for (const item of found) {
      planes.set(item.id, item)
      const trail = trails.get(item.id) ?? []
      trails.set(item.id, [...trail, [item.lon, item.lat]].slice(-60))
    }
    for (const [id, item] of planes) if (now() - item.when > PLANE_LIFE) { planes.delete(id); trails.delete(id) }
    said.planes = { count: planes.size, taken: now() }
    globe.setLayer('planes', [...planes.values()])
    if (globe.selected?.key === 'planes') drawLines()
    tellStates()
  }

  async function loadWeather() {
    const kind = paintKind
    const wanted = hours
    said.weather = null
    try {
      const needs = wind || (kind && kind !== 'aurora')
      const [air, lights] = await Promise.all([needs && fontes.weather(wanted), kind === 'aurora' && fontes.aurora()])
      if (!open || kind !== paintKind || wanted !== hours) return
      const from = kind === 'aurora' ? lights : air
      globe.setPicture(kind ? paint(from.data, kind, desenho.scales[kind]) : null)
      globe.setWind(wind ? air.data : null)
      said.weather = needs || kind ? { taken: (from || air).taken, problem: (from || air).problem } : null
    } catch (error) {
      if (!open || kind !== paintKind || wanted !== hours) return
      globe.setPicture(null)
      globe.setWind(null)
      said.weather = { failed: error.message }
    }
    drawLegend()
    tellStates()
  }

  function drawLegend() {
    legend.hidden = !paintKind || Boolean(said.weather?.failed)
    if (legend.hidden) return
    const { title: name, unit: measure, stops } = desenho.scales[paintKind]
    const colors = stops.map((stop) => { const [r, g, b] = stopColor(stop); return `rgb(${r} ${g} ${b})` })
    legend.replaceChildren(h('span', {}, `${name}, ${measure}`), h('i', { style: `background:linear-gradient(90deg,${colors})` }),
      h('span', { class: 'pontas' }, h('span', {}, number(stops[0][0])), h('span', {}, number(stops.at(-1)[0]))))
  }

  // O que foi tocado

  function showInfo(name, kind, lines, buttons) {
    const table = h('dl', {})
    const fill = (rows) => table.replaceChildren(...rows.flatMap(([label, text]) => [h('dt', {}, label), h('dd', {}, text)]))
    fill(lines)
    info.replaceChildren(h('header', {}, h('div', {}, h('h2', {}, name), h('p', {}, kind)), iconButton('Fechar', 'close', closeInfo)),
      table, buttons.length > 0 && h('div', { class: 'acoes' }, buttons))
    if (!buttons.length) info.lastChild.remove()
    info.hidden = false
    info.scrollTop = 0
    return fill
  }

  function closeInfo() {
    info.hidden = true
    shown = () => {}
    globe.clear()
  }

  function pick(key, id) {
    const find = () => globe.find(key, id)
    globe.clear()
    globe.select(key, id)
    const about = () => describe(key, find(), routes.get(find().callsign))
    const [kind, lines] = about()
    const follow = button('Seguir', () => {
      globe.following = !globe.following
      follow.textContent = globe.following ? 'Parar de seguir' : 'Seguir'
      if (globe.following) globe.flyTo(...globe.where(key, id), Math.max(globe.eye.zoom, key === 'satellites' ? 1.4 : 4))
    })
    const page = find().url
    const fill = showInfo(find().name, kind, lines, [
      ['planes', 'ships', 'satellites'].includes(key) && follow,
      /^https:\/\//.test(page ?? '') && h('a', { class: 'btn btn-secondary', href: page, target: '_blank', rel: 'noopener' }, 'Página oficial'),
    ].filter(Boolean))
    shown = () => {
      if (!find()) return closeInfo()
      fill(about()[1])
      follow.textContent = globe.following ? 'Parar de seguir' : 'Seguir'
    }
    drawLines()
    const { callsign } = find()
    if (key === 'planes' && callsign && !routes.has(callsign)) {
      fontes.route(callsign).then((route) => {
        routes.set(callsign, route)
        if (!open || globe.selected?.id !== id) return
        shown()
        drawLines()
      }).catch(() => { /* Sem a rota, o resto continua na tela. */ })
    }
  }

  /** O caminho do que foi escolhido: volta, rota, rastro ou trajeto de uma tempestade. */
  function drawLines() {
    const { key, id } = globe.selected
    const item = globe.find(key, id)
    const lines = []
    if (key === 'satellites') {
      const period = Math.min(86400, 2 * Math.PI / item.orbit.motion)
      const path = Array.from({ length: 160 }, (_, step) => {
        const when = now() + period * step / 159
        return turn(position(item.orbit, when), when).map((value) => value / EARTH_KM)
      })
      if (Math.max(...path.map((point) => Math.hypot(...point))) < 1.8) lines.push(strip(path, [0.85, 0.78, 1, 0.85]))
    } else if (key === 'planes') {
      const route = routes.get(item.callsign)
      const here = [item.lon, item.lat]
      if (route) {
        lines.push(strip(curve([route.origin.lon, route.origin.lat], here), [1, 0.86, 0.42, 0.55]),
          strip(curve(here, [route.destination.lon, route.destination.lat]), [1, 0.86, 0.42, 0.95]))
      }
      lines.push(strip((trails.get(id) ?? []).map(([lon, lat]) => unit(lon, lat, 1.006)), [1, 1, 1, 0.9], true))
    } else if (key === 'events') lines.push(strip(item.path.map(([lon, lat]) => unit(lon, lat, 1.004)), [0.8, 0.72, 1, 0.95], true))
    globe.setLines(lines.flat())
  }

  async function pickGround(lon, lat) {
    const country = await globe.map.country(lon, lat)
    const cities = globe.map.labels.filter((label) => label.city)
    const away = cities.map((city) => distance([lon, lat], [city.lon, city.lat]))
    const nearest = away.indexOf(Math.min(...away))
    const name = away[nearest] < 60 && country ? `Perto de ${cities[nearest].name}` : country || 'Mar'
    openPlace({ name, short: away[nearest] < 60 && country ? cities[nearest].name : country || 'Mar', lon, lat })
  }

  function openPlace(spotted) {
    const { name, short = name, lon, lat } = spotted
    globe.clear()
    globe.pin = [lon, lat]
    globe.want()
    const rest = sunLines(lon, lat)
    const isHome = world.home && distance([lon, lat], [world.home.lon, world.home.lat]) < 1
    const fill = showInfo(name, spot(lon, lat), [['Tempo', 'Carregando…'], ...rest], isHome ? [] : [
      button('Usar como meu lugar', async () => { await setHome({ name: short, lon, lat }); toast(`${short} é o seu lugar no globo.`); closeInfo() }, { icon: 'home' }),
    ])
    const mine = globe.pin
    fontes.weatherAt(lon, lat).then(weatherLines, (error) => [['Tempo', error.message]])
      .then((lines) => open && globe.pin === mine && fill([...lines, ...rest]))
  }

  async function setHome(home) {
    await save({ home })
    globe.home = home
    globe.want()
  }

  // Painéis

  function choose() {
    const list = h('div', {})
    const states = new Map()
    const box = (label, checked, change) => h('input', { type: 'checkbox', class: 'form-check-input m-0', role: 'switch', checked, 'aria-label': label, onchange: (event) => change(event.target.checked) })
    for (const { key, title: name, about } of fontes.LAYERS) {
      const state = h('span', { class: 'linha-detalhe estado' })
      states.set(key, state)
      list.append(h('label', { class: 'linha' }, h('span', { class: 'linha-texto' }, h('span', { class: 'linha-titulo' }, name), h('span', { class: 'linha-detalhe' }, about), state),
        h('span', { class: 'form-switch p-0' }, box(name, isOn(key), async (on) => {
          await save({ layers: { ...world.layers, [key]: on } })
          next[key] = 0
          if (!on) {
            if (globe.selected?.key === key) closeInfo()
            globe.setLayer(key, null)
            delete said[key]
          } else {
            if (key === 'planes') planesAsked = { near: 0, military: 0, at: [999, 999] }
            tend()
          }
          tellStates()
        }))))
    }
    const air = h('p', { class: 'dica', role: 'status' })
    tellStates = () => {
      for (const [key, state] of states) {
        const about = said[key]
        state.textContent = !isOn(key) ? '' : !about ? 'Carregando…'
          : [about.count !== undefined && `${number(about.count)} no globo, ${ago(about.taken)}.`, about.problem].filter(Boolean).join(' ')
      }
      const about = said.weather
      air.textContent = !paintKind && !wind ? 'O vento em movimento gasta mais bateria.'
        : !about ? 'Carregando…' : about.failed ?? [`Previsão para ${clock(about.taken)}.`, about.problem].filter(Boolean).join(' ')
    }
    const painting = select(PAINTS, paintKind)
    painting.addEventListener('change', () => { paintKind = painting.value; loadWeather(); tellStates() })
    const when = select(TIMES, hours)
    when.addEventListener('change', () => { hours = Number(when.value); loadWeather(); tellStates() })
    const { dialog, close } = sheet('Camadas', h('div', { class: 'lista' }, list),
      card(h('h2', {}, 'Tempo'), field('Pintar o mapa com', painting), field('Previsão para', when),
        h('label', { class: 'linha px-0' }, h('span', { class: 'linha-texto' }, 'Vento em movimento'), h('span', { class: 'form-switch p-0' }, box('Vento em movimento', wind, (on) => { wind = on; loadWeather(); tellStates() }))),
        air),
      h('div', { class: 'lista' }, h('label', { class: 'linha' }, h('span', { class: 'linha-texto' }, 'Girar sozinho'),
        h('span', { class: 'form-switch p-0' }, box('Girar sozinho', world.spin, (on) => { globe.spinning = on; globe.want(); save({ spin: on }) })))),
      button('De onde vêm os dados', () => { close(); showSources() }, { class: 'btn btn-secondary w-100' }))
    dialog.addEventListener('close', () => { tellStates = () => {} })
    tellStates()
  }

  function showSources() {
    sheet('De onde vêm os dados',
      h('p', {}, 'Tudo vem de fontes gratuitas, sem cadastro. Navios, tempo no mapa e aurora chegam pelo Taskfy do seu computador.'),
      h('p', {}, 'Para mostrar o tempo e os aviões de um lugar, o celular manda a posição aproximada desse lugar para a Open-Meteo e a adsb.fi. O Taskfy não usa o GPS.'),
      h('div', { class: 'lista' }, fontes.SOURCES.map(([name, source, url]) => row({ name: 'right', title: name, detail: source, onclick: () => { window.open(url, '_blank', 'noopener') } }))))
  }

  function search() {
    const name = input({ type: 'search', placeholder: 'Nome da cidade', 'aria-label': 'Nome da cidade', enterkeyhint: 'search' })
    const results = h('div', { 'aria-live': 'polite' })
    const { close } = sheet('Procurar cidade', h('form', { class: 'd-flex gap-2 mb-3', onsubmit: async () => {
      const found = await fontes.places(name.value)
      results.replaceChildren(found.length
        ? h('div', { class: 'lista' }, found.map((item) => row({ name: 'globe', title: item.name, detail: item.area, onclick: () => { close(); openPlace(item); globe.flyTo(item.lon, item.lat, 5) } })))
        : h('p', { class: 'vazio' }, 'Nenhuma cidade com esse nome.'))
    } }, name, h('button', { class: 'btn btn-primary' }, 'Procurar')), results)
    name.focus()
  }

  function near() {
    const { home } = world
    if (!home) {
      const { close } = sheet('Perto de mim',
        h('p', {}, 'Escolha o seu lugar: procure a sua cidade ou toque nela no mapa. O Taskfy mostra o tempo, a próxima passagem da estação espacial, o avião e o tremor mais próximos.'),
        button('Procurar cidade', () => { close(); search() }, { icon: 'search', kind: 'primary', class: 'btn btn-primary w-100' }))
      return
    }
    const here = [home.lon, home.lat]
    const lines = (rows) => h('dl', {}, rows.flatMap(([label, text]) => [h('dt', {}, label), h('dd', {}, text)]))
    const air = h('div', {}, lines([['Tempo', 'Carregando…'], ...sunLines(...here)]))
    fontes.weatherAt(...here).then(weatherLines, (error) => [['Tempo', error.message]]).then((rows) => air.replaceChildren(lines([...rows, ...sunLines(...here)])))
    const closest = (items) => items.map((item) => [distance(here, [item.lon, item.lat]), item]).sort((a, b) => a[0] - b[0])[0]
    const go = (key, item, zoom) => button('Ver no globo', () => { close(); pick(key, item.id); globe.flyTo(...globe.where(key, item.id), zoom) }, { icon: 'globe' })
    const flying = closest([...planes.values()].filter((item) => !item.ground))
    const quake = closest(globe.layers.quakes?.items ?? [])
    const rocket = [...globe.layers.launches?.items ?? []].sort((a, b) => a.launch - b.launch)[0]
    const iss = globe.layers.satellites?.items.find((item) => item.name.startsWith('ISS (ZARYA)'))
    const sky = h('p', {}, 'Calculando…')
    if (iss) {
      // Dá tempo de o painel aparecer antes da conta de cinco dias.
      setTimeout(() => {
        const [best] = passes(iss.orbit, ...here, now() - 600).filter((item) => item.end > now())
        sky.textContent = best
          ? `${clock(best.start)}, por ${Math.max(1, Math.round((best.end - best.start) / 60))} min. Surge a ${compass(best.from)} e some a ${compass(best.to)}, até ${Math.round(best.height)}° de altura. Parece uma estrela forte que anda.`
          : 'Não passa à vista nos próximos 5 dias.'
      }, 350)
    }
    const { close } = sheet('Perto de mim', ...[
      card(h('h2', {}, home.name), air),
      iss && card(h('h2', {}, 'Estação espacial no céu'), sky, go('satellites', iss, 1.4)),
      flying?.[0] < 460 && card(h('h2', {}, 'Avião mais próximo'), h('p', {}, `${flying[1].name}, a ${number(flying[0])} km, a ${compass(direction(here, [flying[1].lon, flying[1].lat]))}. ${flying[1].model ?? ''}`), go('planes', flying[1], 6)),
      quake && card(h('h2', {}, 'Tremor mais próximo'), h('p', {}, `${quake[1].name}, a ${number(quake[0])} km, ${ago(quake[1].when)}.`), go('quakes', quake[1], 3)),
      rocket && card(h('h2', {}, 'Próximo foguete'), h('p', {}, `${rocket.name}, ${clock(rocket.launch)}.`), go('launches', rocket, 3)),
      h('div', { class: 'acoes' }, button('Ir para lá', () => { close(); globe.flyTo(...here, 5) }), button('Esquecer este lugar', async () => { await setHome(null); close() })),
    ].filter(Boolean))
  }

  const timer = setInterval(tend, 4000)
  screen = { search, near, choose }
  return () => {
    open = false
    screen = null
    clearInterval(timer)
    globe.close()
  }
}
