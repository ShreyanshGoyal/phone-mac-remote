"""Draw the Mac Remote app icon (a remote-style ring on a dark rounded square) as a PNG.
Standard library only. Usage: python3 make_icon.py out.png [size]"""
import math, struct, sys, zlib

out = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 512


def cov(d):  # signed distance (px, negative inside) -> coverage 0..1
    return max(0.0, min(1.0, 0.5 - d))


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


c = N / 2.0
pad, rad = N * 0.09, N * 0.2
half = c - pad
rows = []
for y in range(N):
    row = bytearray([0])
    for x in range(N):
        px, py = x + 0.5 - c, y + 0.5 - c
        # rounded square
        qx, qy = abs(px) - (half - rad), abs(py) - (half - rad)
        d_sq = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - rad
        a = cov(d_sq)
        col = mix((58, 60, 70), (18, 19, 24), (y / float(N)))
        r = math.hypot(px, py)
        # outer ring (d-pad)
        ring = cov(abs(r - N * 0.27) - N * 0.075)
        col = mix(col, (96, 100, 114), ring)
        # four arrow dots on the ring
        for ax, ay in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            dd = math.hypot(px - ax * N * 0.27, py - ay * N * 0.27) - N * 0.022
            col = mix(col, (235, 238, 245), cov(dd))
        # centre button
        col = mix(col, (60, 132, 246), cov(r - N * 0.12))
        row += bytes((int(col[0]), int(col[1]), int(col[2]), int(a * 255)))
    rows.append(bytes(row))


def chunk(t, d):
    return struct.pack("!I", len(d)) + t + d + struct.pack("!I", zlib.crc32(t + d) & 0xFFFFFFFF)


png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", N, N, 8, 6, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))
open(out, "wb").write(png)
