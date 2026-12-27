"""Reads the weather maps of NOAA (GRIB2, the regular grid of the GFS model)."""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

from taskfy.core.errors import ValidationError

MOST_MAPS = 40


@dataclass
class Field:
    code: tuple[int, int]  # Category and number of the parameter, such as (2, 2) for the wind to the east.
    instant: bool
    values: np.ndarray  # Rows from 90° to -90°, columns from 0° to the east.


def read(data: bytes) -> list[Field]:
    try:
        return list(_fields(data))
    except (struct.error, IndexError, ValueError, OverflowError) as exc:
        raise ValidationError("O mapa do tempo veio incompleto.") from exc


def _fields(data: bytes):
    start = messages = 0
    while start < len(data):
        if data[start : start + 4] != b"GRIB" or data[start + 7] != 2:
            raise ValueError("not GRIB2")
        messages += 1
        if messages > MOST_MAPS:
            raise ValueError("too many maps")
        end = start + struct.unpack(">Q", data[start + 8 : start + 16])[0]
        at, sections = start + 16, {}
        while at < end - 4:
            size, number = struct.unpack(">IB", data[at : at + 5])
            if size < 5:
                raise ValueError("empty section")
            sections[number] = data[at : at + size]
            at += size
        grid, product = sections[3], sections[4]
        columns, rows = struct.unpack(">II", grid[30:38])
        if not 0 < columns * rows <= 2_000_000 or sections[6][5] != 255:
            raise ValueError("unknown grid")
        values = _unpack(sections[5], sections[7][5:], columns * rows).reshape(rows, columns)
        if grid[71] & 0x40:  # Rows from the south, as in the cuts of a region.
            values = values[::-1]
        yield Field((product[9], product[10]), struct.unpack(">H", product[7:9])[0] == 0, values)
        start = end


def _unpack(info: bytes, packed: bytes, points: int) -> np.ndarray:
    count, template = struct.unpack(">IH", info[5:11])
    if count != points:
        raise ValueError("missing points")
    reference = struct.unpack(">f", info[11:15])[0]
    binary, decimal = _signed(info[15:17]), _signed(info[17:19])
    bits = info[19]
    if template == 0:
        numbers = _bits(packed, 0, bits, count)[0] if bits else np.zeros(count)
    elif template in (2, 3):
        numbers = _complex(info, packed, bits, template == 3, count)
    else:
        raise ValueError("unknown packing")
    if len(numbers) != count:
        raise ValueError("missing points")
    return ((reference + numbers * 2.0**binary) / 10.0**decimal).astype(np.float32)


def _complex(info: bytes, packed: bytes, bits: int, spatial: bool, count: int) -> np.ndarray:
    """Groups of points, each with its own reference and width, with the differences between neighbours."""
    if info[22]:
        raise ValueError("missing values")
    groups = struct.unpack(">I", info[31:35])[0]
    if not 0 < groups <= count:
        raise ValueError("unknown groups")
    width_reference, width_bits = info[35], info[36]
    length_reference, length_step, last_length, length_bits = struct.unpack(">IBIB", info[37:47])
    order, extra = (info[47], info[48]) if spatial else (0, 0)
    first = [int.from_bytes(packed[i * extra : (i + 1) * extra], "big") for i in range(order)]
    lowest = _signed(packed[order * extra : (order + 1) * extra]) if order else 0
    at = (order + 1) * extra if order else 0

    references, at = _bits(packed, at, bits, groups)
    widths, at = _bits(packed, at, width_bits, groups)
    lengths, at = _bits(packed, at, length_bits, groups)
    widths = widths + width_reference
    lengths = lengths * length_step + length_reference
    lengths[-1] = last_length

    if lengths.min() < 0 or lengths.max() > count or int(lengths.sum()) != count:
        raise ValueError("missing points")
    point_width = np.repeat(widths, lengths)
    offsets = np.concatenate([[0], np.cumsum(point_width)[:-1]]) + at * 8
    numbers = _pick(packed, offsets, point_width) + np.repeat(references, lengths)
    if order:
        numbers[order:] += lowest
        numbers[:order] = first
        if order == 1:
            numbers = np.cumsum(numbers)
        elif order == 2:
            steps = numbers.copy()
            steps[1] = first[1] - first[0]
            steps[0] = 0
            numbers = first[0] + np.cumsum(np.cumsum(steps))
        else:
            raise ValueError("unknown order")
    return numbers


def _signed(raw: bytes) -> int:
    """The first bit is the sign, unlike the usual negative numbers."""
    value, top = int.from_bytes(raw, "big"), 1 << (len(raw) * 8 - 1)
    return top - value if value & top else value


def _bits(data: bytes, start: int, width: int, count: int) -> tuple[np.ndarray, int]:
    """`count` numbers of `width` bits from the byte `start`, and the byte where they end."""
    if not width:
        return np.zeros(count, np.int64), start
    offsets = np.arange(count, dtype=np.int64) * width + start * 8
    return _pick(data, offsets, np.full(count, width)), start + (count * width + 7) // 8


def _pick(data: bytes, offsets: np.ndarray, widths: np.ndarray) -> np.ndarray:
    source = np.frombuffer(data + bytes(8), np.uint8).astype(np.int64)
    byte = offsets >> 3
    if len(byte) and (byte.max() > len(data) or widths.max() > 32):
        raise ValueError("data ends too early")
    window = np.zeros(len(offsets), np.int64)
    for index in range(5):
        window = (window << 8) | source[byte + index]
    return (window >> (40 - (offsets & 7) - widths)) & ((1 << widths) - 1)
