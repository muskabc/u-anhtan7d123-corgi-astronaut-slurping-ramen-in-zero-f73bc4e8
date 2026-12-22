#!/usr/bin/env python3
"""Corgi Astronaut Slurping Ramen in Zero Gravity.

A tiny pure-stdlib raster painter: it draws one original cartoon scene
(a cheerful corgi in a spacesuit, floating by a porthole over Earth,
wrestling a cup of ramen with chopsticks while the noodles escape in
zero gravity) and writes it to /output/entry.png, 1024x1024.

Everything is drawn with scanline span fills at 2x supersampling, then
box-downsampled, so edges stay smooth without any imaging library.
"""

import math
import os
import struct
import zlib

S = 2                      # supersample factor
W = H = 1024               # final image size
SW, SH = W * S, H * S
rows = [bytearray(SW * 3) for _ in range(SH)]

INK = (43, 32, 54)         # warm dark outline


def span(y, x0, x1, col, clip=None):
    """Fill one horizontal run on supersampled row y (design coords)."""
    yy = int(round(y * S))
    if yy < 0 or yy >= SH:
        return
    a, b = int(round(x0 * S)), int(round(x1 * S))
    if clip is not None:
        clips = clip if isinstance(clip, list) else [clip]
        for cx, cy, cr in clips:
            dy = y - cy
            if abs(dy) >= cr:
                return
            half = math.sqrt(cr * cr - dy * dy)
            a = max(a, int(round((cx - half) * S)))
            b = min(b, int(round((cx + half) * S)))
    a, b = max(a, 0), min(b, SW - 1)
    if b < a:
        return
    row = rows[yy]
    row[a * 3:(b + 1) * 3] = bytes(col) * (b - a + 1)


def rect(x0, y0, x1, y1, col, clip=None):
    y = y0
    while y <= y1:
        span(y, x0, x1, col, clip)
        y += 0.5


def ellipse(cx, cy, rx, ry, col, clip=None):
    y = cy - ry
    while y <= cy + ry:
        t = (y - cy) / ry
        half = rx * math.sqrt(max(0.0, 1.0 - t * t))
        span(y, cx - half, cx + half, col, clip)
        y += 0.5


def circle(cx, cy, r, col, clip=None):
    ellipse(cx, cy, r, r, col, clip)


def ring(cx, cy, r, width, col, clip=None):
    """Hollow circle: outer span minus inner span, row by row."""
    y = cy - r
    ri = r - width
    while y <= cy + r:
        dy = y - cy
        half_o = math.sqrt(max(0.0, r * r - dy * dy))
        if abs(dy) < ri:
            half_i = math.sqrt(ri * ri - dy * dy)
            span(y, cx - half_o, cx - half_i, col, clip)
            span(y, cx + half_i, cx + half_o, col, clip)
        else:
            span(y, cx - half_o, cx + half_o, col, clip)
        y += 0.5


def capsule(x1, y1, x2, y2, r, col, clip=None):
    """Thick round-ended line, stamped as small circles along its length."""
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(1, int(dist / max(1.0, r * 0.45)))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, col, clip)


def polyline(points, r, col, clip=None):
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        capsule(x1, y1, x2, y2, r, col, clip)


def polygon(points, col, clip=None):
    ys = [p[1] for p in points]
    y = min(ys)
    n = len(points)
    while y <= max(ys):
        hits = []
        for i in range(n):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                hits.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        hits.sort()
        for i in range(0, len(hits) - 1, 2):
            span(y, hits[i], hits[i + 1], col, clip)
        y += 0.5


def outlined_ellipse(cx, cy, rx, ry, col, w=5):
    ellipse(cx, cy, rx + w, ry + w, INK)
    ellipse(cx, cy, rx, ry, col)


def outlined_capsule(x1, y1, x2, y2, r, col, w=5):
    capsule(x1, y1, x2, y2, r + w, INK)
    capsule(x1, y1, x2, y2, r, col)


def bezier(p0, p1, p2, p3, n=40):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def wave(x0, y0, x1, y1, amp, waves, n=60):
    """A wiggly strand from (x0,y0) to (x1,y1), sine offset across it."""
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length, dx / length
    pts = []
    for i in range(n + 1):
        t = i / n
        off = amp * math.sin(t * waves * 2 * math.pi) * math.sin(t * math.pi)
        pts.append((x0 + dx * t + nx * off, y0 + dy * t + ny * off))
    return pts


FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "-": ["00000", "00000", "00000", "01110", "00000", "00000", "00000"],
    " ": ["00000"] * 7,
}


def text(cx, cy, s, px, col):
    """Centered blocky text; px is the size of one font pixel."""
    width = len(s) * 6 * px - px
    x = cx - width / 2
    for ch in s:
        glyph = FONT[ch]
        for r, line in enumerate(glyph):
            for c, bit in enumerate(line):
                if bit == "1":
                    rect(x + c * px, cy + r * px, x + (c + 1) * px - 0.6,
                         cy + (r + 1) * px - 0.6, col)
        x += 6 * px


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---------------------------------------------------------------- scene

def background():
    top, bottom = (16, 24, 54), (38, 62, 96)
    for i in range(H):
        rect(0, i, W, i + 0.6, mix(top, bottom, i / H))
    # warm cabin glow behind the corgi, in soft steps
    for r, t in [(460, 0.05), (410, 0.09), (360, 0.13), (315, 0.17),
                 (270, 0.21), (228, 0.25)]:
        circle(400, 520, r, mix((30, 48, 82), (255, 190, 110), t))
    # wall panels and seams
    seam = (24, 38, 68)
    for x in (96, 952):
        rect(x, 0, x + 4, H, seam)
    rect(0, 930, W, 934, seam)
    for x in (60, 980):
        for y in range(70, 980, 150):
            circle(x, y, 6, (70, 92, 128))
            circle(x - 2, y - 2, 2, (150, 175, 210))
    # a pipe along the top with two little lamps
    rect(0, 34, W, 58, (52, 72, 108))
    rect(0, 34, W, 40, (96, 124, 168))
    for x, col in [(330, (255, 120, 110)), (392, (120, 255, 170))]:
        circle(x, 92, 13, INK)
        circle(x, 92, 9, col)
        circle(x - 3, 89, 3, (255, 255, 255))
    # wall sign, clear of the corgi's ear
    polygon([(52, 84), (238, 84), (238, 146), (52, 146)], INK)
    polygon([(58, 90), (232, 90), (232, 140), (58, 140)], (245, 240, 220))
    text(145, 102, "ZERO-G", 3.4, (200, 60, 60))


def porthole():
    cx, cy, r_out, r_in = 742, 322, 262, 226
    circle(cx, cy, r_out + 8, INK)
    circle(cx, cy, r_out, (150, 165, 190))
    circle(cx, cy, r_out - 16, (105, 122, 152))
    circle(cx, cy, r_in + 6, INK)
    clip = (cx, cy, r_in)
    circle(cx, cy, r_in, (6, 10, 34))
    # stars, deterministic scatter
    seed = 1234567
    for _ in range(130):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        a = (seed % 6283) / 1000.0
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        d = r_in * math.sqrt((seed % 10000) / 10000.0)
        x, y = cx + d * math.cos(a), cy + d * math.sin(a)
        circle(x, y, 1.6 + (seed % 3), (235, 242, 255), clip)
    # Earth, low in the window, clipped by the glass
    ex, ey, er = 806, 512, 218
    y = ey - er
    while y <= ey + er:
        t = (y - (ey - er)) / (2 * er)
        span(y, ex - er, ex + er, mix((86, 178, 255), (18, 84, 190), t),
             clip=[(ex, ey, er), clip])
        y += 0.5
    # continents
    land = [(716, 420, 74, 44), (786, 462, 58, 70), (872, 408, 66, 40),
            (668, 486, 40, 30), (900, 500, 52, 44), (760, 560, 70, 34)]
    for lx, ly, rx, ry in land:
        ellipse(lx, ly, rx, ry, (74, 178, 110), clip=[(ex, ey, er - 4), clip])
        ellipse(lx - rx * 0.25, ly - ry * 0.3, rx * 0.55, ry * 0.55,
                (120, 205, 130), clip=[(ex, ey, er - 4), clip])
        ellipse(lx + rx * 0.3, ly + ry * 0.25, rx * 0.34, ry * 0.34,
                (226, 205, 140), clip=[(ex, ey, er - 4), clip])
    # cloud swirls
    for lx, ly, rx, ry in [(700, 392, 84, 17), (846, 452, 96, 19),
                           (742, 522, 88, 16), (896, 566, 70, 15),
                           (648, 452, 52, 13)]:
        ellipse(lx, ly, rx, ry, (240, 248, 255), clip=[(ex, ey, er - 3), clip])
    # atmosphere rim and night-side shading
    ring(ex, ey, er - 2, 7, (150, 220, 255), clip=clip)
    ring(ex, ey, er - 16, 26, (30, 90, 200), clip=clip)
    for lx, ly, rx, ry in [(700, 392, 84, 17), (846, 452, 96, 19)]:
        ellipse(lx, ly, rx, ry, (240, 248, 255), clip=[(ex, ey, er - 20), clip])
    # glass reflection: two slim, pale streaks
    polygon([(618, 330), (706, 140), (730, 140), (650, 330)],
            (96, 140, 196), clip=clip)
    polygon([(678, 330), (750, 196), (764, 196), (700, 330)],
            (110, 155, 210), clip=clip)
    # rim bolts
    for i in range(12):
        a = i * math.pi / 6 + 0.13
        x, y = cx + (r_out - 8) * math.cos(a), cy + (r_out - 8) * math.sin(a)
        circle(x, y, 9, INK)
        circle(x, y, 6, (205, 218, 238))


def corgi_body():
    suit, shade = (248, 250, 252), (198, 214, 232)
    # tail nub poking out of the suit, wagging
    outlined_ellipse(212, 668, 42, 34, (240, 150, 70))
    ellipse(204, 656, 24, 18, (255, 190, 120))
    # far leg kicked back, near leg paddling
    outlined_capsule(330, 740, 238, 822, 40, suit)
    outlined_ellipse(222, 838, 52, 34, (240, 150, 70))       # bootie paw
    ellipse(206, 828, 20, 13, (255, 220, 190))
    outlined_capsule(520, 752, 612, 826, 40, suit)
    outlined_ellipse(632, 842, 52, 34, (240, 150, 70))
    ellipse(648, 832, 20, 13, (255, 220, 190))
    # torso: a round little spacesuit
    outlined_ellipse(428, 628, 196, 162, suit, w=6)
    ellipse(428, 690, 150, 96, shade)                          # belly shade
    ellipse(428, 612, 158, 122, suit)
    # suit seams and belt
    polyline(bezier((262, 586), (360, 640), (500, 640), (594, 586)), 4, shade)
    polyline(bezier((270, 706), (380, 756), (480, 756), (586, 706)), 9,
              (240, 110, 80))
    circle(428, 742, 17, INK)
    circle(428, 742, 12, (255, 205, 80))
    # chest control pack with chunky buttons
    polygon([(352, 584), (504, 584), (504, 684), (352, 684)], INK)
    polygon([(358, 590), (498, 590), (498, 678), (358, 678)], (64, 84, 120))
    for i, col in enumerate([(255, 110, 100), (120, 255, 170),
                             (255, 210, 90), (130, 200, 255)]):
        circle(392 + i * 34, 618, 12, INK)
        circle(392 + i * 34, 618, 9, col)
    rect(376, 644, 480, 666, (16, 26, 48))
    polyline([(384, 655), (404, 646), (424, 662), (444, 648), (464, 656),
              (476, 652)], 3, (120, 255, 190))
    # paw-print mission patch, low on the suit where it stays visible
    circle(552, 700, 34, INK)
    circle(552, 700, 29, (255, 205, 80))
    ellipse(552, 710, 13, 10, (200, 60, 60))
    for dx, dy in [(-16, -8), (-6, -15), (6, -15), (16, -8)]:
        ellipse(552 + dx, 700 + dy, 6, 8, (200, 60, 60))
    # left arm reaching for the cup, right arm up with the chopsticks
    outlined_capsule(300, 600, 196, 690, 38, suit)
    outlined_ellipse(178, 706, 40, 34, (240, 150, 70))
    for dx in (-18, 0, 18):
        capsule(178 + dx, 724, 178 + dx, 738, 4, INK)
    outlined_capsule(556, 596, 640, 516, 38, suit)


def corgi_head():
    orange, cream = (242, 152, 72), (255, 240, 218)
    # big upright ears, tilted with the float
    for pts, inner in [
            ([(272, 330), (238, 128), (368, 216)], [(282, 300), (264, 176), (336, 232)]),
            ([(520, 300), (592, 116), (446, 196)], [(508, 272), (556, 164), (466, 218)])]:
        polygon(pts, INK)
        cx = sum(p[0] for p in pts) / 3
        cy = sum(p[1] for p in pts) / 3
        shrunk = [(cx + (x - cx) * 0.9, cy + (y - cy) * 0.9) for x, y in pts]
        polygon(shrunk, orange)
        polygon(inner, (255, 170, 165))
    # head
    outlined_ellipse(402, 372, 168, 148, orange, w=6)
    ellipse(402, 300, 120, 62, (250, 176, 102))                # forehead light
    # cream blaze and cheeks
    polygon([(372, 252), (432, 252), (452, 420), (352, 420)], cream)
    ellipse(300, 448, 66, 52, cream)
    ellipse(504, 448, 66, 52, cream)
    ellipse(402, 462, 104, 72, cream)                          # muzzle
    # happy raised brows
    polyline(bezier((286, 330), (312, 312), (344, 312), (366, 330)), 7, INK)
    polyline(bezier((440, 330), (462, 312), (494, 312), (520, 330)), 7, INK)
    # bright eyes looking at the noodles
    for ex in (330, 474):
        ellipse(ex, 378, 27, 34, INK)
        ellipse(ex + 4, 384, 20, 26, (52, 34, 40))
        circle(ex + 10, 366, 9, (255, 255, 255))
        circle(ex - 6, 392, 4, (255, 255, 255))
    # blush
    ellipse(282, 446, 30, 17, (255, 150, 140))
    ellipse(524, 446, 30, 17, (255, 150, 140))
    # nose
    outlined_ellipse(402, 438, 34, 24, (52, 34, 40), w=4)
    ellipse(390, 430, 12, 7, (140, 110, 120))
    # wide open slurp smile with tongue
    polygon(bezier((334, 480), (366, 540), (442, 540), (472, 480)) +
            [(448, 468), (358, 468)], INK)
    polygon(bezier((346, 482), (374, 526), (434, 526), (460, 482)) +
            [(444, 474), (362, 474)], (120, 44, 54))
    ellipse(404, 512, 36, 17, (255, 130, 150))                 # tongue
    ellipse(404, 505, 21, 8, (255, 170, 185))
    rect(378, 472, 430, 484, (255, 255, 255))                  # top teeth
    # helmet bubble over the whole head
    ring(402, 368, 216, 13, (170, 225, 255))
    ring(402, 368, 216, 5, (235, 250, 255))
    polyline(bezier((252, 250), (300, 196), (380, 172), (452, 186)), 11,
              (235, 250, 255))
    circle(560, 500, 10, (235, 250, 255))
    # collar ring where helmet meets suit
    polyline(bezier((262, 540), (350, 596), (460, 596), (544, 540)), 16,
              (150, 165, 190))
    polyline(bezier((262, 540), (350, 596), (460, 596), (544, 540)), 6,
              (205, 218, 238))


def ramen():
    noodle, noodle_shade = (255, 214, 120), (238, 178, 84)
    cup_x, cup_y = 742, 726
    # escaping noodle strands first, so the cup overlaps their roots:
    # one long strand is being slurped straight into the corgi's mouth
    polyline(wave(700, 668, 452, 500, 26, 3), 9, noodle_shade)
    polyline(wave(700, 668, 452, 500, 26, 3), 5, noodle)
    polyline(wave(742, 660, 540, 470, 30, 3), 9, noodle_shade)
    polyline(wave(742, 660, 540, 470, 30, 3), 5, noodle)
    # a runaway loop drifting up toward the porthole
    loop = bezier((780, 660), (880, 560), (820, 420), (700, 440)) + \
        bezier((700, 440), (610, 456), (640, 560), (724, 600))[1:]
    polyline(loop, 9, noodle_shade)
    polyline(loop, 5, noodle)
    # one strand has fully escaped and is drifting off on its own
    polyline(wave(108, 318, 238, 214, 22, 3), 8, noodle_shade)
    polyline(wave(108, 318, 238, 214, 22, 3), 4.5, noodle)
    # cup body
    polygon([(cup_x - 118, cup_y - 58), (cup_x + 118, cup_y - 58),
             (cup_x + 88, cup_y + 128), (cup_x - 88, cup_y + 128)], INK)
    polygon([(cup_x - 110, cup_y - 52), (cup_x + 110, cup_y - 52),
             (cup_x + 82, cup_y + 120), (cup_x - 82, cup_y + 120)],
            (232, 72, 64))
    polygon([(cup_x - 110, cup_y - 52), (cup_x - 58, cup_y - 52),
             (cup_x - 44, cup_y + 120), (cup_x - 82, cup_y + 120)],
            (248, 120, 100))
    # label band
    polygon([(cup_x - 100, cup_y + 6), (cup_x + 100, cup_y + 6),
             (cup_x + 94, cup_y + 62), (cup_x - 94, cup_y + 62)],
            (255, 244, 214))
    text(cup_x, cup_y + 16, "RAMEN", 5.2, (200, 50, 50))
    circle(cup_x, cup_y + 96, 20, (255, 244, 214))
    ellipse(cup_x, cup_y + 100, 9, 7, (200, 50, 50))
    for dx, dy in [(-11, -6), (-4, -11), (4, -11), (11, -6)]:
        ellipse(cup_x + dx, cup_y + 96 + dy, 4, 5, (200, 50, 50))
    # broth surface and the noodle mound
    outlined_ellipse(cup_x, cup_y - 58, 118, 34, (250, 178, 92), w=5)
    ellipse(cup_x, cup_y - 62, 96, 24, (255, 205, 130))
    for dx, dy, rx in [(-52, -74, 44), (6, -84, 52), (58, -72, 40)]:
        ellipse(cup_x + dx, cup_y + dy, rx, 22, noodle)
        polyline(wave(cup_x + dx - rx + 8, cup_y + dy, cup_x + dx + rx - 8,
                      cup_y + dy - 4, 7, 3), 4, noodle_shade)
    # half an egg and a narutomaki slice riding the mound
    outlined_ellipse(cup_x - 66, cup_y - 88, 34, 26, (255, 252, 240), w=4)
    circle(cup_x - 66, cup_y - 88, 15, (255, 170, 40))
    circle(cup_x - 71, cup_y - 94, 5, (255, 210, 110))
    outlined_ellipse(cup_x + 72, cup_y - 86, 30, 24, (255, 252, 240), w=4)
    ring(cup_x + 72, cup_y - 86, 15, 6, (255, 130, 165))
    ring(cup_x + 72, cup_y - 86, 7, 5, (255, 130, 165))
    # spring onion confetti on the broth
    for dx, dy in [(-96, -52), (-30, -48), (30, -50), (96, -54), (0, -66)]:
        ring(cup_x + dx, cup_y + dy, 7, 4, (90, 200, 110))
    # chopsticks from the raised paw, pinching the slurp strand
    capsule(652, 502, 508, 476, 7, INK)
    capsule(652, 502, 508, 476, 4, (170, 105, 60))
    capsule(660, 528, 514, 498, 7, INK)
    capsule(660, 528, 514, 498, 4, (196, 128, 74))
    # the paw gripping them
    outlined_ellipse(656, 516, 42, 36, (240, 150, 70))
    for dx in (-16, 2, 20):
        capsule(640 + dx, 492, 646 + dx, 478, 4, INK)
    ellipse(640, 528, 16, 11, (255, 220, 190))


def floaters():
    # broth droplets, peas and corn drifting away from the cup
    drops = [(600, 620, 13), (560, 700, 9), (872, 640, 11), (908, 742, 8),
             (640, 820, 10), (824, 856, 9), (520, 596, 7)]
    for x, y, r in drops:
        circle(x, y, r, (250, 178, 92))
        circle(x - r * 0.35, y - r * 0.35, r * 0.32, (255, 230, 180))
    for x, y in [(584, 764), (892, 812), (700, 902), (478, 856)]:
        circle(x, y, 12, (90, 200, 110))
        circle(x - 4, y - 4, 4, (170, 240, 180))
    for x, y in [(618, 884), (932, 676), (540, 920)]:
        outlined_ellipse(x, y, 13, 10, (255, 205, 70), w=3)
    # a runaway narutomaki and half egg, off to explore
    outlined_ellipse(140, 470, 34, 28, (255, 252, 240), w=4)
    ring(140, 470, 17, 7, (255, 130, 165))
    ring(140, 470, 8, 6, (255, 130, 165))
    outlined_ellipse(884, 918, 36, 28, (255, 252, 240), w=4)
    circle(884, 918, 16, (255, 170, 40))
    # dotted steam curls that forgot which way is up
    for pts in [bezier((688, 624), (662, 578), (706, 548), (688, 500)),
                bezier((798, 616), (830, 572), (790, 540), (816, 492))]:
        for i in range(0, len(pts), 6):
            circle(pts[i][0], pts[i][1], 4.5, (190, 215, 240))
    # tiny hearts of pure ramen joy
    for cx, cy, s in [(196, 596, 15), (612, 300, 12), (128, 812, 12)]:
        circle(cx - s * 0.55, cy - s * 0.3, s * 0.62, (255, 120, 150))
        circle(cx + s * 0.55, cy - s * 0.3, s * 0.62, (255, 120, 150))
        polygon([(cx - s * 1.1, cy), (cx + s * 1.1, cy), (cx, cy + s * 1.5)],
                (255, 120, 150))
    # sparkles
    for cx, cy, s in [(330, 140, 16), (918, 150, 13), (96, 660, 12),
                      (700, 150, 11)]:
        polygon([(cx, cy - s), (cx + s * 0.28, cy - s * 0.28),
                 (cx + s, cy), (cx + s * 0.28, cy + s * 0.28),
                 (cx, cy + s), (cx - s * 0.28, cy + s * 0.28),
                 (cx - s, cy), (cx - s * 0.28, cy - s * 0.28)],
                (255, 230, 150))


def save_png(path):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        top, bot = rows[2 * y], rows[2 * y + 1]
        for x in range(W):
            i = x * 6
            raw.append((top[i] + top[i + 3] + bot[i] + bot[i + 3]) // 4)
            raw.append((top[i + 1] + top[i + 4] + bot[i + 1] + bot[i + 4]) // 4)
            raw.append((top[i + 2] + top[i + 5] + bot[i + 2] + bot[i + 5]) // 4)

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    out_dir = os.path.dirname(path)
    if out_dir:
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError:
            pass
    with open(path, "wb") as fh:
        fh.write(png)
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass
    return len(png)


def main():
    background()
    porthole()
    corgi_body()
    corgi_head()
    ramen()
    floaters()
    out = os.environ.get("ENTRY_OUT", "/output/entry.png")
    size = save_png(out)
    print(f"wrote {out}: {W}x{H}, {size} bytes")


if __name__ == "__main__":
    main()
