"""The app's icon (web/icon.svg) as a Windows .ico, drawn here because Windows shortcuts can't use an SVG.

The SVG is four shapes on a 32-unit square: the sky, the terrain, the route and a waypoint. They are drawn with
supersampling, written as PNGs, and put in one .ico (PNG entries need Windows Vista or later)."""
import math
import struct
import zlib

SKY, GROUND, ROUTE, WHITE = (0xD9, 0xE6, 0xBD), (0xD9, 0xAB, 0x66), (0xB3, 0x0F, 0x6E), (0xFF, 0xFF, 0xFF)
TERRAIN = [(0, 26), (10, 17), (16, 21), (23, 12), (32, 21), (32, 32), (0, 32)]
LINE = [(3, 20), (14, 8), (29, 11)]


def in_rounded(x, y, size=32.0, r=6.0):
    if not (0 <= x <= size and 0 <= y <= size):
        return False
    cx, cy = min(max(x, r), size - r), min(max(y, r), size - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def in_polygon(x, y, points):
    inside, j = False, len(points) - 1
    for i, (xi, yi) in enumerate(points):
        xj, yj = points[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def near_line(x, y, points, half):
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        dx, dy = bx - ax, by - ay
        t = ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)
        if -0.05 <= t <= 1.05 and math.hypot(x - (ax + t * dx), y - (ay + t * dy)) <= half:
            return True
    return False


def colour(x, y):
    """The colour at a point of the 32-unit square, or None outside the icon."""
    if not in_rounded(x, y):
        return None
    edge = (abs(x - 14) + abs(y - 8) - 4) / math.sqrt(2)  # distance to the waypoint's outline
    if abs(edge) <= 1:
        return ROUTE
    if edge < 0:
        return WHITE
    if near_line(x, y, LINE, 1.25):
        return ROUTE
    return GROUND if in_polygon(x, y, TERRAIN) else SKY


def pixels(n, samples=4):
    rows = []
    for py in range(n):
        row = bytearray()
        for px in range(n):
            r = g = b = a = 0
            for sy in range(samples):
                for sx in range(samples):
                    c = colour((px + (sx + 0.5) / samples) * 32 / n, (py + (sy + 0.5) / samples) * 32 / n)
                    if c:
                        r, g, b, a = r + c[0], g + c[1], b + c[2], a + 1
            row += bytes((r // a, g // a, b // a, round(255 * a / samples ** 2))) if a else bytes(4)
        rows.append(bytes(row))
    return rows


def png(n):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + row for row in pixels(n, 4 if n <= 64 else 3))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(sizes=(16, 24, 32, 48, 64, 256)):
    images = [png(n) for n in sizes]
    head = struct.pack("<HHH", 0, 1, len(images))
    offset, entries = 6 + 16 * len(images), b""
    for n, data in zip(sizes, images):
        entries += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return head + entries + b"".join(images)
