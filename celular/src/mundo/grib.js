// Lê os mapas do tempo da NOAA (GRIB2, a grade regular do modelo GFS). Repete taskfy/integrations/world/grib.py.

/** O primeiro bit é o sinal, diferente dos números negativos de costume. */
function signed(view, at, size) {
  let value = 0
  for (let index = 0; index < size; index += 1) value = value * 256 + view.getUint8(at + index)
  const top = 2 ** (size * 8 - 1)
  return value >= top ? top - value : value
}

/** Um número de `width` bits que começa no bit `at`. */
function pick(bytes, at, width) {
  let value = 0
  let left = width
  while (left > 0) {
    const byte = Math.floor(at / 8)
    if (byte >= bytes.length) throw new Error('faltam dados')
    const free = 8 - (at % 8)
    const take = Math.min(free, left)
    value = value * 2 ** take + ((bytes[byte] >> (free - take)) & (2 ** take - 1))
    at += take
    left -= take
  }
  return value
}

function many(bytes, start, width, count) {
  const found = new Float64Array(count)
  if (width) for (let index = 0; index < count; index += 1) found[index] = pick(bytes, start * 8 + index * width, width)
  return [found, start + Math.ceil(count * width / 8)]
}

/** Grupos de pontos, cada um com a sua base e largura, e às vezes só com a diferença entre vizinhos. */
function groups(info, bytes, bits, spatial, count) {
  if (info.getUint8(22)) throw new Error('valores em falta')
  const total = info.getUint32(31)
  if (total > count) throw new Error('grupos demais')
  const [order, extra] = spatial ? [info.getUint8(47), info.getUint8(48)] : [0, 0]
  if (order > 2) throw new Error('ordem desconhecida')
  const packed = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  const first = Array.from({ length: order }, (_, index) => pick(bytes, index * extra * 8, extra * 8))
  const lowest = order ? signed(packed, order * extra, extra) : 0
  let at = order ? (order + 1) * extra : 0
  let bases, widths, lengths
  ;[bases, at] = many(bytes, at, bits, total)
  ;[widths, at] = many(bytes, at, info.getUint8(36), total)
  ;[lengths, at] = many(bytes, at, info.getUint8(46), total)
  const numbers = new Float64Array(count)
  let bit = at * 8
  let place = 0
  for (let group = 0; group < total; group += 1) {
    const width = widths[group] + info.getUint8(35)
    const length = group === total - 1 ? info.getUint32(42) : lengths[group] * info.getUint8(41) + info.getUint32(37)
    if (place + length > count) throw new Error('pontos demais')
    for (let index = 0; index < length; index += 1, bit += width) numbers[place++] = bases[group] + (width ? pick(bytes, bit, width) : 0)
  }
  if (place !== count) throw new Error('faltam pontos')
  for (let index = 0; index < count && order; index += 1) {
    if (index < order) numbers[index] = first[index]
    else if (order === 1) numbers[index] += lowest + numbers[index - 1]
    else numbers[index] += lowest + 2 * numbers[index - 1] - numbers[index - 2]
  }
  return numbers
}

// O modelo usado tem 360 x 181 pontos e poucos mapas. Mais do que isso encheria a memória do celular.
const MOST_POINTS = 100_000
const MOST_MAPS = 40

/** Cada mapa do arquivo: `code` é a categoria e o número da medida, e `values` tem linhas de 90° a -90°. */
export function read(bytes) {
  const file = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  const found = []
  for (let start = 0; start < bytes.length;) {
    if (found.length === MOST_MAPS) throw new Error('mapas demais')
    if (file.getUint32(start) !== 0x47524942 || bytes[start + 7] !== 2) throw new Error('não é GRIB2')
    const end = start + Number(file.getBigUint64(start + 8))
    const parts = {}
    for (let at = start + 16; at < end - 4;) {
      const size = file.getUint32(at)
      if (size < 5 || at + size > end) throw new Error('parte vazia')
      parts[bytes[at + 4]] = [at, size]
      at += size
    }
    const view = (number) => new DataView(bytes.buffer, bytes.byteOffset + parts[number][0], parts[number][1])
    const [grid, product, info] = [view(3), view(4), view(5)]
    const [columns, rows] = [grid.getUint32(30), grid.getUint32(34)]
    const count = info.getUint32(5)
    if (columns * rows > MOST_POINTS || count !== columns * rows || view(6).getUint8(5) !== 255) throw new Error('grade desconhecida')
    const packed = bytes.subarray(parts[7][0] + 5, parts[7][0] + parts[7][1])
    const template = info.getUint16(9)
    const bits = info.getUint8(19)
    if (![0, 2, 3].includes(template)) throw new Error('formato desconhecido')
    const numbers = template ? groups(info, packed, bits, template === 3, count) : many(packed, 0, bits, count)[0]
    const [base, binary, decimal] = [info.getFloat32(11), 2 ** signed(info, 15, 2), 10 ** signed(info, 17, 2)]
    const south = Boolean(grid.getUint8(71) & 0x40)
    const values = new Float32Array(count)
    for (let row = 0; row < rows; row += 1) {
      const from = (south ? rows - 1 - row : row) * columns
      for (let column = 0; column < columns; column += 1) values[row * columns + column] = (base + numbers[from + column] * binary) / decimal
    }
    found.push({ code: `${product.getUint8(9)}/${product.getUint8(10)}`, instant: product.getUint16(7) === 0, rows, columns, values })
    start = end
  }
  return found
}
