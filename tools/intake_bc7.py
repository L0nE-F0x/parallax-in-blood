"""BC7, the way in which most games since 2012 pack their pictures in DDS files, as plain pixels. Runs in the worker of tools/intake.py."""
import struct

LONGEST = 2048         # A larger picture comes in from a smaller copy that the file holds, if there is one.
# For each kind of block: groups of pixels, bits for the pattern, for the swap of lanes, for the choice of the finer steps, for a
# colour, for the opacity, a last bit for each end or for each pair of ends, and bits for a step in the first and second list.
MODES = ((3, 4, 0, 0, 4, 0, 1, 0, 3, 0), (2, 6, 0, 0, 6, 0, 0, 1, 3, 0), (3, 6, 0, 0, 5, 0, 0, 0, 2, 0), (2, 6, 0, 0, 7, 0, 1, 0, 2, 0),
         (1, 0, 2, 1, 5, 6, 0, 0, 2, 3), (1, 0, 2, 0, 7, 8, 0, 0, 2, 2), (1, 0, 0, 0, 7, 7, 1, 0, 4, 0), (2, 6, 0, 0, 5, 5, 1, 0, 2, 0))
STEPS = {2: (0, 21, 43, 64), 3: (0, 9, 18, 27, 37, 46, 55, 64), 4: (0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64)}
# Which pixel belongs to which group, one bit or two bits for each.
PAIRS = [int(v, 16) for v in (
    "cccc 8888 eeee ecc8 c880 feec fec8 ec80 c800 ffec fe80 e800 ffe8 ff00 fff0 f000 f710 008e 7100 08ce 008c 7310 3100 8cce 088c 3110 6666 366c 17e8 0ff0 718e 399c "
    "aaaa f0f0 5a5a 33cc 3c3c 55aa 9696 a55a 73ce 13c8 324c 3bdc 6996 c33c 9966 0660 0272 04e4 4e40 2720 c936 936c 39c6 639c 9336 9cc6 817e e718 ccf0 0fcc 7744 ee22").split()]
THREES = [int(v, 16) for v in (
    "aa685050 6a5a5040 5a5a4200 5450a0a8 a5a50000 a0a05050 5555a0a0 5a5a5050 aa550000 aa555500 aaaa5500 90909090 94949494 a4a4a4a4 a9a59450 2a0a4250 "
    "a5945040 0a425054 a5a5a500 55a0a0a0 a8a85454 6a6a4040 a4a45000 1a1a0500 0050a4a4 aaa59090 14696914 69691400 a08585a0 aa821414 50a4a450 6a5a0200 "
    "a9a58000 5090a0a8 a8a09050 24242424 00aa5500 24924924 24499224 50a50a50 500aa550 aaaa4444 66660000 a5a0a5a0 50a050a0 69286928 44aaaa44 66666600 "
    "aa444444 54a854a8 95809580 96969600 a85454a8 80959580 aa141414 96960000 aaaa1414 a05050a0 a0a5a5a0 96000000 40804080 a9a8a9a8 aaaaaa44 2a4a5254").split()]
# The pixel of a later group whose step has one bit less.
SECOND = [int(v, 16) for v in "fffffffffffffffff28228 8f2822882 2ff68 28ff2822 2ff662 68ff22ffff f22f".replace(" ", "")]
SECOND_OF_THREE = [int(v, 16) for v in "33ff83ff886665333 38f336a588685ff8f356a8ff3f5ffff3f5558 5a5a8dfc33".replace(" ", "")]
THIRD = [int(v, 16) for v in "f883ff38fffffff8f8f3f8f83f6affa8f3faa89a6f8f3668f3ffffffffff3ff8"]


def layouts():
    """For each kind and pattern: (group, starts with a bit less) of the 16 pixels."""
    out = {}
    for groups, table in ((1, [0]), (2, PAIRS), (3, THREES)):
        for k, bits in enumerate(table):
            own = [0] * 16 if groups == 1 else [bits >> n & 1 for n in range(16)] if groups == 2 else [bits >> 2 * n & 3 for n in range(16)]
            short = {0} | ({SECOND[k]} if groups == 2 else {SECOND_OF_THREE[k], THIRD[k]} if groups == 3 else set())
            out[groups, k] = own, short
    return out


LAYOUTS = layouts()


def block(data):
    """The 16 pixels of 16 bytes, as RGBA."""
    bits = int.from_bytes(data, "little")
    if not bits & 255:
        return bytes(64)
    mode = (bits & -bits).bit_length() - 1
    groups, pattern, swap, finer, colour, opacity, own_last, pair_last, first, second = MODES[mode]
    bits >>= mode + 1

    def take(n):
        nonlocal bits
        out = bits & (1 << n) - 1
        bits >>= n
        return out
    pattern, swap, finer = take(pattern), take(swap), take(finer)
    ends = [[take(colour) for _ in range(2 * groups)] for _ in range(3)]
    if opacity:
        ends.append([take(opacity) for _ in range(2 * groups)])
    sizes = [colour] * 3 + [opacity]
    if own_last or pair_last:
        last = [take(1) for _ in range(2 * groups)] if own_last else [v for _ in range(groups) for v in [take(1)] * 2]
        ends = [[v << 1 | b for v, b in zip(lane, last)] for lane in ends]
        sizes = [size + 1 for size in sizes]
    ends = [[v << 8 - size | v << 8 - size >> size for v in lane] for lane, size in zip(ends, sizes)]
    own, short = LAYOUTS[groups, pattern]
    steps = [take(first - (n in short)) for n in range(16)]
    shades, others = STEPS[first], STEPS[first]
    also = steps
    if second:
        also, others = [take(second - (n == 0)) for n in range(16)], STEPS[second]
        if finer:
            steps, also, shades, others = also, steps, others, shades
    lanes = []
    for k, lane in enumerate(ends):
        weights, which = (others, also) if k == 3 else (shades, steps)
        table = [[(lane[2 * g] * (64 - w) + lane[2 * g + 1] * w + 32) >> 6 for w in weights] for g in range(groups)]
        lanes.append([table[g][s] for g, s in zip(own, which)])
    if len(lanes) == 3:
        lanes.append([255] * 16)
    if swap:
        lanes[3], lanes[swap - 1] = lanes[swap - 1], lanes[3]
    out = bytearray(64)
    for k in range(4):
        out[k::4] = bytes(lanes[k])
    return bytes(out)


def is_bc7(data):
    return bytes(data[84:88]) == b"DX10" and len(data) > 148 and struct.unpack_from("<I", data, 128)[0] in (97, 98, 99)


def flat(data):
    """(width, height, RGBA bytes, note or None) of a DDS picture."""
    high, wide = struct.unpack_from("<II", data, 12)
    copies = max(struct.unpack_from("<I", data, 28)[0], 1)
    if not (0 < wide <= 16384 and 0 < high <= 16384 and copies <= 15):
        raise ValueError("This DDS picture is damaged. Export or download it again.")
    at, whole = 148, (wide, high)
    while max(wide, high) > LONGEST and copies > 1:
        at += -(-wide // 4) * -(-high // 4) * 16
        wide, high, copies = max(wide // 2, 1), max(high // 2, 1), copies - 1
    if max(wide, high) > 2 * LONGEST:
        raise ValueError(f"This DDS picture has {wide} x {high} pixels in BC7. Save it with at most {2 * LONGEST}, or with its smaller copies.")
    across, down = -(-wide // 4), -(-high // 4)
    if len(data) < at + across * down * 16:
        raise ValueError("This DDS picture is cut off. Export or download it again.")
    done, rows = {}, []
    for y in range(down):
        line = [b""] * across
        for x in range(across):
            key = bytes(data[at:at + 16])
            at += 16
            pixels = done.get(key)
            if pixels is None:
                pixels = block(key)
                if len(done) < 60000:
                    done[key] = pixels
            line[x] = pixels
        for k in range(min(4, high - 4 * y)):
            rows.append(b"".join([p[k * 16:k * 16 + 16] for p in line])[:wide * 4])
    note = f"The picture has {whole[0]} x {whole[1]} pixels. Its copy with {wide} x {high} came in." if whole != (wide, high) else None
    return wide, high, b"".join(rows), note
