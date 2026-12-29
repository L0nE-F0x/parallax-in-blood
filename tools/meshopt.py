"""Decode EXT_meshopt_compression and KHR_meshopt_compression, version 0 and 1, without other packages.

The format is described with the glTF extensions. tools/test_adopt_glb.py
compares the results with those of the reference decoder.
"""
from array import array
from itertools import accumulate
from math import sqrt
import sys

# Small deltas are stored with their sign in the lowest bit.
SIGNED = bytes((v >> 1) ^ (-(v & 1) & 255) for v in range(256))
# One stored byte holds 8, 4 or 2 values. All ones means: the value follows in full.
FEW = {1: [bytes(v >> k & 1 for k in range(8)) for v in range(256)],
       2: [bytes(v >> k & 3 for k in (6, 4, 2, 0)) for v in range(256)],
       4: [bytes((v >> 4, v & 15)) for v in range(256)]}
# Bits for each value by the mode of a group: version 0, then version 1 with control 0 and 1.
MODES = ((0, 2, 4, 8), (0, 1, 2, 4), (1, 2, 4, 8))


def check(ok):
    if not ok:
        raise ValueError("The compressed data of the model is damaged.")


def numbers(kind, data):
    out = array(kind)
    out.frombytes(data)
    if sys.byteorder == "big":
        out.byteswap()
    return out


def as_bytes(values):
    if sys.byteorder == "big":
        values.byteswap()
    return values.tobytes()


def column(data, at, count, bits_of, end):
    """One byte of up to 256 elements in groups of 16, and where the next column starts."""
    groups = (count + 15) // 16
    heads, at, out = data[at:at + (groups + 3) // 4], at + (groups + 3) // 4, bytearray()
    for g in range(groups):
        bits = bits_of[heads[g >> 2] >> (g & 3) * 2 & 3]
        if bits == 0:
            out += bytes(16)
        elif bits == 8:
            out += data[at:at + 16]
            at += 16
        else:
            table, full = FEW[bits], (1 << bits) - 1
            part = b"".join([table[v] for v in data[at:at + 2 * bits]])
            at += 2 * bits
            if full in part:
                part = bytearray(part)
                for i, v in enumerate(part):
                    if v == full:
                        part[i] = data[at]
                        at += 1
            out += part
        check(at <= end)
    return out[:count], at


def vertices(data, count, stride):
    check(len(data) > 1 and data[0] in (0xa0, 0xa1) and 4 <= stride <= 256 and stride % 4 == 0 and count > 0)
    new = data[0] == 0xa1
    tail = stride + stride // 4 if new else stride
    end = len(data) - max(tail, 24 if new else 32)
    check(end >= 1)
    last = bytearray(data[len(data) - tail:len(data) - tail + stride])
    channels = data[len(data) - stride // 4:] if new else bytes(stride // 4)
    out, at, most = bytearray(count * stride), 1, min(8192 // stride & ~15, 256)
    for first in range(0, count, most):
        n = min(count - first, most)
        control, at = (data[at:at + stride // 4], at + stride // 4) if new else (None, at)
        columns = []
        for k in range(stride):
            mode = control[k >> 2] >> (k & 3) * 2 & 3 if new else 0
            if mode == 2:
                columns.append(bytes(n))
            elif mode == 3:
                columns.append(data[at:at + n])
                at += n
                check(at <= end)
            else:
                part, at = column(data, at, n, MODES[mode + 1 if new else 0], end)
                columns.append(part)
        for four in range(0, stride, 4):
            kind = channels[four >> 2] & 3
            check(kind < 3)
            if kind == 0:
                for k in range(four, four + 4):
                    columns[k] = bytes([v & 255 for v in accumulate(columns[k].translate(SIGNED), initial=last[k])][1:])
            elif kind == 1:
                for k in (four, four + 2):
                    deltas = [(v >> 1) ^ -(v & 1) for v in (a | b << 8 for a, b in zip(columns[k], columns[k + 1]))]
                    row = [v & 65535 for v in accumulate(deltas, initial=last[k] | last[k + 1] << 8)][1:]
                    columns[k], columns[k + 1] = bytes([v & 255 for v in row]), bytes([v >> 8 for v in row])
            else:
                turn, now, row = channels[four >> 2] >> 4, int.from_bytes(last[four:four + 4], "little"), []
                for a, b, c, d in zip(*columns[four:four + 4]):
                    v = a | b << 8 | c << 16 | d << 24
                    now ^= (v >> turn | v << 32 - turn) & 0xffffffff
                    row.append(now)
                for k in range(4):
                    columns[four + k] = bytes([v >> 8 * k & 255 for v in row])
        for k in range(stride):
            check(len(columns[k]) == n)
            out[first * stride + k:(first + n) * stride:stride] = columns[k]
            last[k] = columns[k][-1]
    check(at == end)
    return bytes(out)


def near(v):
    return int(v + .5) if v >= 0 else int(v - .5)


def directions(data, stride):
    check(stride in (4, 8))
    values, most = numbers("b" if stride == 4 else "h", data), 127 if stride == 4 else 32767
    for i in range(0, len(values), 4):
        x, y, one = values[i:i + 3]
        z = one - abs(x) - abs(y)
        t = min(z, 0)
        x += t if x >= 0 else -t
        y += t if y >= 0 else -t
        size = sqrt(x * x + y * y + z * z)
        check(size > 0)
        values[i], values[i + 1], values[i + 2] = near(x * most / size), near(y * most / size), near(z * most / size)
    return as_bytes(values)


def turns(data, stride):
    check(stride == 8)
    values = numbers("h", data)
    for i in range(0, len(values), 4):
        x, y, z, w = values[i:i + 4]
        scale, big = sqrt(.5) / (w | 3), w & 3
        x, y, z = x * scale, y * scale, z * scale
        w = sqrt(max(0, 1 - x * x - y * y - z * z))
        check(max(abs(x), abs(y), abs(z)) <= 1)
        for k, v in enumerate((w, x, y, z)):
            values[i + (big + k & 3)] = near(v * 32767)
    return as_bytes(values)


def powers(data, stride):
    out = array("f", [(v << 8 & 0xffffffff) * 2.0 ** (v >> 24) / 256 if v & 0x800000 == 0
                      else ((v & 0xffffff) - 0x1000000) * 2.0 ** (v >> 24) for v in numbers("i", data)])
    return as_bytes(out)


def colours(data, stride):
    check(stride in (4, 8))
    kind, bits = ("B", 8) if stride == 4 else ("H", 16)
    values, half, most = numbers(kind, data), 1 << bits - 1, (1 << bits) - 1
    for i in range(0, len(values), 4):
        y, co, cg, a = values[i:i + 4]
        co, cg = (v - 2 * half if v >= half else v for v in (co, cg))
        full = (1 << a.bit_length()) - 1
        check(full > 0)
        a &= full >> 1
        for k, v in enumerate((y + co - cg, y + cg, y - co - cg, a << 1 | a & 1)):
            values[i + k] = min(max(near(v * most / full), 0), most)
    return as_bytes(values)


FILTERS = {"NONE": lambda data, stride: data, "OCTAHEDRAL": directions, "QUATERNION": turns, "EXPONENTIAL": powers,
           "COLOR": colours}


def whole(data, at):
    """A number in groups of seven bits, and where the next one starts."""
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, at
        shift += 7
        check(shift < 35)


def triangles(data, count, stride):
    check(len(data) >= 17 + count // 3 and data[0] in (0xe0, 0xe1) and count > 0 and count % 3 == 0 and stride in (2, 4))
    most = 13 if data[0] == 0xe1 else 15
    at, end, usual = 1 + count // 3, len(data) - 16, data[len(data) - 16:]
    edges, points, upcoming, last, out = [(0, 0)] * 16, [0] * 16, 0, 0, []

    def full():
        nonlocal at, last
        v, at = whole(data, at)
        last += (v >> 1) ^ -(v & 1)
        return last

    # The newest entry of a list is the last. The oldest falls out in front.
    for code in data[1:1 + count // 3]:
        if code < 0xf0:
            a, b = edges[-1 - (code >> 4)]
            low = code & 15
            if low == 0:
                c = upcoming
                upcoming += 1
            elif low < most:
                c = points[-1 - low]
            elif low == 15:
                c = full()
            else:
                last = c = last + (1 if low == 14 else -1)
            if low == 0 or low >= most:
                points.append(c)
                del points[0]
            edges += ((c, b), (a, c))
            del edges[:2]
        else:
            if code < 0xfe:
                pair, first = usual[code & 15], 0
            else:
                pair, first = data[at], 0 if code == 0xfe else 15
                at += 1
                if pair == 0:
                    upcoming = 0
            corners = []
            # Where a full number stands only counts from here on, so 15 is one in every place.
            before = list(points)
            for low in (first, pair >> 4, pair & 15):
                if low == 0:
                    corners.append(upcoming)
                    upcoming += 1
                elif low == 15 and code >= 0xfe:
                    corners.append(None)
                else:
                    corners.append(before[-low])
            corners = [full() if c is None else c for c in corners]
            a, b, c = corners
            for v, low in zip(corners, (0, pair >> 4, pair & 15)):
                if low == 0 or low == 15 and code >= 0xfe:
                    points.append(v)
            del points[:-16]
            edges += ((b, a), (c, b), (a, c))
            del edges[:3]
        out += (a, b, c)
        check(at <= end)
    check(at == end)
    return pack_indices(out, stride)


def sequence(data, count, stride):
    check(len(data) >= 1 + count + 4 and data[0] in (0xd0, 0xd1) and count > 0 and stride in (2, 4))
    at, last, out = 1, [0, 0], []
    for _ in range(count):
        v, at = whole(data, at)
        base = v & 1
        last[base] += (v >> 2) ^ -(v >> 1 & 1)
        out.append(last[base])
    check(at == len(data) - 4)
    return pack_indices(out, stride)


def pack_indices(values, stride):
    check(min(values) >= 0 and max(values) < 1 << 8 * stride)
    return as_bytes(array("H" if stride == 2 else "I", values))


def decode(data, count, stride, mode="ATTRIBUTES", filter="NONE"):
    """The bytes of a buffer view. Raises ValueError when they are damaged."""
    check(all(type(v) is int for v in (count, stride)) and filter in FILTERS)
    try:
        data = bytes(data)
        if mode == "ATTRIBUTES":
            return FILTERS[filter](vertices(data, count, stride), stride)
        check(filter == "NONE" and mode in ("TRIANGLES", "INDICES"))
        return (triangles if mode == "TRIANGLES" else sequence)(data, count, stride)
    except (IndexError, OverflowError, ZeroDivisionError):
        check(False)
