"""QR codes for the launcher's pairing address, with the standard library only (ISO/IEC 18004).

Byte mode, error correction level M, versions 1 to 10 (up to 213 bytes: far more than an address). The page draws
the result as one SVG path, so no image is needed: its CSP allows none from elsewhere.
"""

# Level M, versions 1-10: error correction codewords per block, and blocks.
ECC_PER_BLOCK = (10, 16, 26, 18, 24, 16, 18, 22, 22, 26)
BLOCKS = (1, 1, 1, 2, 2, 4, 4, 4, 5, 5)
FORMAT_M = 0  # the level's two bits in the format information
MASKS = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
         lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
         lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)


def raw_modules(ver):
    """Modules left for data and error correction once the function patterns are drawn."""
    n = (16 * ver + 128) * ver + 64
    if ver >= 2:
        align = ver // 7 + 2
        n -= (25 * align - 10) * align - 55
        if ver >= 7:
            n -= 36
    return n


def data_capacity(ver):
    return raw_modules(ver) // 8 - ECC_PER_BLOCK[ver - 1] * BLOCKS[ver - 1]


def gf_mul(x, y):
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def rs_divisor(degree):
    out, root = [0] * (degree - 1) + [1], 1
    for _ in range(degree):
        for j in range(degree):
            out[j] = gf_mul(out[j], root)
            if j + 1 < degree:
                out[j] ^= out[j + 1]
        root = gf_mul(root, 2)
    return out


def rs_remainder(data, divisor):
    out = [0] * len(divisor)
    for b in data:
        factor = b ^ out.pop(0)
        out.append(0)
        for i, c in enumerate(divisor):
            out[i] ^= gf_mul(c, factor)
    return out


def codewords(text, ver):
    """The data, padded, split in blocks with their error correction, then interleaved."""
    data = text.encode("utf-8")
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in reversed(range(8 if ver < 10 else 16))]
    for b in data:
        bits += [(b >> i) & 1 for i in reversed(range(8))]
    room = data_capacity(ver) * 8
    bits += [0] * min(4, room - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < data_capacity(ver):
        words.append(pad)
        pad ^= 0xEC ^ 0x11
    blocks, ecc = BLOCKS[ver - 1], ECC_PER_BLOCK[ver - 1]
    raw = raw_modules(ver) // 8
    short, short_len = blocks - raw % blocks, raw // blocks
    divisor, out, k = rs_divisor(ecc), [], 0
    for i in range(blocks):
        part = words[k:k + short_len - ecc + (0 if i < short else 1)]
        k += len(part)
        block = part + ([0] if i < short else []) + rs_remainder(part, divisor)
        out.append(block)
    result = []
    for i in range(len(out[0])):
        for j, block in enumerate(out):
            if i != short_len - ecc or j >= short:  # the short blocks' placeholder
                result.append(block[i])
    return result


class Matrix:
    def __init__(self, ver):
        self.ver, self.size = ver, ver * 4 + 17
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]

    def put(self, x, y, dark):
        self.dark[y][x], self.fixed[y][x] = bool(dark), True

    def functions(self):
        n = self.size
        for i in range(n):
            self.put(6, i, i % 2 == 0)
            self.put(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    if 0 <= cx + dx < n and 0 <= cy + dy < n:
                        self.put(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
        places = self.alignment()
        last = len(places) - 1
        for i, ax in enumerate(places):
            for j, ay in enumerate(places):
                if (i, j) in ((0, 0), (0, last), (last, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.put(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
        self.format(0)
        if self.ver >= 7:
            rem = self.ver
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.ver << 12 | rem
            for i in range(18):
                bit, a, b = (bits >> i) & 1, n - 11 + i % 3, i // 3
                self.put(a, b, bit)
                self.put(b, a, bit)

    def alignment(self):
        if self.ver == 1:
            return []
        count = self.ver // 7 + 2
        step = (self.ver * 4 + count * 2 + 1) // (count * 2 - 2) * 2
        out, pos = [6], self.size - 7
        while len(out) < count:
            out.insert(1, pos)
            pos -= step
        return out

    def format(self, mask):
        data = FORMAT_M << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412
        bit = lambda i: (bits >> i) & 1
        n = self.size
        for i in range(6):
            self.put(8, i, bit(i))
        self.put(8, 7, bit(6))
        self.put(8, 8, bit(7))
        self.put(7, 8, bit(8))
        for i in range(9, 15):
            self.put(14 - i, 8, bit(i))
        for i in range(8):
            self.put(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.put(8, n - 15 + i, bit(i))
        self.put(8, n - 8, True)  # the dark module

    def place(self, words):
        n, i, total = self.size, 0, len(words) * 8
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5  # the vertical timing pattern
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    y = n - 1 - vert if ((right + 1) & 2) == 0 else vert
                    if not self.fixed[y][x] and i < total:
                        self.dark[y][x] = (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def apply(self, mask):
        test = MASKS[mask]
        for y in range(self.size):
            for x in range(self.size):
                if not self.fixed[y][x] and test(x, y):
                    self.dark[y][x] = not self.dark[y][x]

    def penalty(self):
        """The specification's score of what would hinder a reader: the mask with the lowest is used."""
        n, m, score = self.size, self.dark, 0
        lines = m + [list(col) for col in zip(*m)]
        for line in lines:
            run, prev = 0, None
            for v in line:
                run = run + 1 if v == prev else 1
                prev = v
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            text = "".join("1" if v else "0" for v in line)
            for pattern in ("00001011101", "10111010000"):
                score += 40 * sum(1 for i in range(len(text) - 10) if text[i:i + 11] == pattern)
        for y in range(n - 1):
            for x in range(n - 1):
                if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                    score += 3
        dark = sum(map(sum, m))
        score += (abs(dark * 20 - n * n * 10) + n * n - 1) // (n * n) * 10 - 10
        return score


def encode(text, mask=None):
    """The QR code of `text` as rows of booleans (True is dark), without the quiet zone."""
    size = len(text.encode("utf-8"))
    ver = next((v for v in range(1, 11) if size <= data_capacity(v) - (2 if v < 10 else 3)), None)
    if ver is None:
        raise ValueError("Too long for a QR code here.")
    words = codewords(text, ver)
    best = None
    for k in ([mask] if mask is not None else range(8)):
        m = Matrix(ver)
        m.functions()
        m.place(words)
        m.apply(k)
        m.format(k)
        score = m.penalty()
        if best is None or score < best[0]:
            best = (score, m)
    return best[1].dark


def svg_path(rows, quiet=4):
    """One path of unit squares, in a square of len(rows) + 2 * quiet units: {"size", "path"}."""
    parts = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            if row[x]:
                start = x
                while x < len(row) and row[x]:
                    x += 1
                parts.append(f"M{start + quiet} {y + quiet}h{x - start}v1h{start - x}z")
            else:
                x += 1
    return {"size": len(rows) + 2 * quiet, "path": "".join(parts)}
