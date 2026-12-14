#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted kitchen robot hoists its first sourdough.

Deterministic, stdlib-only. Draws a 1024x1024 scene with a small scanline
rasteriser (ellipses, rounded rectangles, polygons, thick strokes, alpha
blending) and writes it as a PNG using zlib + struct. No external assets,
no randomness beyond a fixed-seed LCG for flour speckles, so every run
produces byte-identical output.
"""

import math
import os
import struct
import sys
import zlib

W = H = 1024
buf = bytearray(W * H * 3)


def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def put(x, y, color, alpha=1.0):
    if 0 <= x < W and 0 <= y < H:
        i = (y * W + x) * 3
        if alpha >= 1.0:
            buf[i], buf[i + 1], buf[i + 2] = color
        elif alpha > 0.0:
            buf[i] = clamp(buf[i] * (1 - alpha) + color[0] * alpha)
            buf[i + 1] = clamp(buf[i + 1] * (1 - alpha) + color[1] * alpha)
            buf[i + 2] = clamp(buf[i + 2] * (1 - alpha) + color[2] * alpha)


def span(y, x0, x1, color, alpha=1.0):
    if y < 0 or y >= H:
        return
    x0 = max(0, int(math.ceil(x0)))
    x1 = min(W - 1, int(math.floor(x1)))
    if x1 < x0:
        return
    if alpha >= 1.0:
        row = bytes(color) * (x1 - x0 + 1)
        i = (y * W + x0) * 3
        buf[i:i + len(row)] = row
    else:
        for x in range(x0, x1 + 1):
            put(x, y, color, alpha)


def rect(x0, y0, x1, y1, color, alpha=1.0):
    for y in range(int(y0), int(y1) + 1):
        span(y, x0, x1, color, alpha)


def ellipse(cx, cy, rx, ry, color, alpha=1.0):
    for y in range(int(cy - ry), int(cy + ry) + 1):
        t = (y - cy) / ry
        if -1.0 <= t <= 1.0:
            dx = rx * math.sqrt(1.0 - t * t)
            span(y, cx - dx, cx + dx, color, alpha)


def circle(cx, cy, r, color, alpha=1.0):
    ellipse(cx, cy, r, r, color, alpha)


def rrect(x0, y0, x1, y1, r, color, alpha=1.0):
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    for y in range(int(y0), int(y1) + 1):
        if y < y0 + r:
            dy = y0 + r - y
            inset = r - math.sqrt(max(0.0, r * r - dy * dy))
        elif y > y1 - r:
            dy = y - (y1 - r)
            inset = r - math.sqrt(max(0.0, r * r - dy * dy))
        else:
            inset = 0.0
        span(y, x0 + inset, x1 - inset, color, alpha)


def polygon(points, color, alpha=1.0):
    ys = [p[1] for p in points]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        n = len(points)
        for i in range(n):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            span(y, xs[i], xs[i + 1], color, alpha)


def line(x0, y0, x1, y1, width, color, alpha=1.0):
    """Thick segment with round caps, stamped along its length."""
    dist = math.hypot(x1 - x0, y1 - y0)
    steps = max(1, int(dist * 1.5))
    r = width / 2
    for i in range(steps + 1):
        t = i / steps
        circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, color, alpha)


def arc(cx, cy, rx, ry, a0, a1, width, color, alpha=1.0):
    steps = max(8, int(abs(a1 - a0) * max(rx, ry) * 0.8))
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        circle(cx + rx * math.cos(a), cy + ry * math.sin(a), width / 2, color, alpha)


def bezier(p0, p1, p2, p3, width, color, alpha=1.0):
    steps = 90
    prev = p0
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1 - t
        x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
        line(prev[0], prev[1], x, y, width, color, alpha)
        prev = (x, y)


def star(cx, cy, r, color, alpha=1.0):
    """Four-point sparkle."""
    pts = []
    for i in range(8):
        ang = i * math.pi / 4 - math.pi / 2
        rad = r if i % 2 == 0 else r * 0.32
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    polygon(pts, color, alpha)


class Lcg:
    def __init__(self, seed):
        self.state = seed

    def next(self):
        self.state = (self.state * 1103515245 + 12345) & 0x7FFFFFFF
        return self.state / 0x7FFFFFFF


# --- tiny 5x7 bitmap font (only the glyphs the scene needs) -----------------
FONT = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    " ": ["....."] * 7,
}


def text(s, cx, cy, scale, color, alpha=1.0):
    w = len(s) * 6 * scale - scale
    x = cx - w / 2
    y = cy - 7 * scale / 2
    for ch in s:
        glyph = FONT[ch]
        for gy, row in enumerate(glyph):
            for gx, cell in enumerate(row):
                if cell == "#":
                    rect(x + gx * scale, y + gy * scale,
                         x + gx * scale + scale - 1, y + gy * scale + scale - 1,
                         color, alpha)
        x += 6 * scale


# --- palette -----------------------------------------------------------------
INK = (74, 48, 38)          # warm brown outline
WALL_TOP = (255, 231, 196)
WALL_BOT = (247, 196, 148)
FLOOR = (196, 124, 78)
FLOOR_D = (172, 102, 60)
WOOD = (168, 104, 58)
WOOD_D = (128, 74, 40)
CREAM = (255, 248, 232)
MINT = (168, 216, 196)
MINT_D = (110, 176, 152)
TEAL = (64, 140, 132)
CORAL = (240, 110, 88)
CORAL_D = (208, 78, 62)
AMBER = (255, 176, 64)
GLOW = (255, 214, 110)
CRUST = (214, 138, 62)
CRUST_D = (172, 98, 40)
CRUST_L = (240, 178, 96)
FLOUR = (255, 252, 244)
BLUSH = (248, 150, 132)
LEAF = (96, 168, 96)


def lerp(a, b, t):
    return tuple(clamp(a[i] + (b[i] - a[i]) * t) for i in range(3))


def background():
    for y in range(H):
        if y < 800:
            c = lerp(WALL_TOP, WALL_BOT, y / 800)
        else:
            c = lerp(FLOOR, FLOOR_D, (y - 800) / 224)
        span(y, 0, W - 1, c)
    # subtle wall tiles
    for gx in range(0, W, 128):
        rect(gx, 0, gx + 2, 800, (255, 255, 255), 0.10)
    for gy in range(0, 800, 128):
        rect(0, gy, W - 1, gy + 2, (255, 255, 255), 0.10)
    # floor boards
    for gy in range(840, H, 56):
        rect(0, gy, W - 1, gy + 3, WOOD_D, 0.35)
    rect(0, 796, W - 1, 806, WOOD_D, 0.55)
    # warm radial glow behind the robot
    for r in range(430, 60, -26):
        ellipse(512, 500, r, r * 0.92, (255, 240, 205), 0.055)


def window():
    # arched window, morning light, top-left
    rrect(64, 96, 316, 470, 120, WOOD_D)
    rrect(82, 114, 298, 452, 104, (255, 238, 196))
    ellipse(150, 210, 52, 52, (255, 205, 105))
    ellipse(150, 210, 78, 78, (255, 220, 140), 0.35)
    # soft hills
    ellipse(130, 470, 150, 70, (244, 178, 120), 0.8)
    ellipse(280, 480, 140, 80, (232, 152, 96), 0.8)
    rect(184, 114, 196, 452, WOOD_D)
    rect(82, 272, 298, 284, WOOD_D)
    rrect(48, 458, 332, 486, 12, WOOD)
    # little plant on the sill
    polygon([(252, 458), (300, 458), (290, 420), (262, 420)], CORAL_D)
    for dx, dy, r in [(-16, -26, 20), (2, -40, 24), (20, -24, 18)]:
        ellipse(276 + dx, 420 + dy, r, r * 0.8, LEAF)
    # light shaft
    polygon([(120, 470), (320, 470), (560, 820), (300, 820)], (255, 244, 205), 0.13)


def shelf_and_lights():
    # shelf with jars, top-right
    rect(706, 300, 972, 318, WOOD)
    rect(706, 318, 972, 326, WOOD_D)
    jars = [(736, 214, 44, 86, (240, 200, 130)), (800, 196, 52, 104, (248, 226, 190)),
            (874, 224, 40, 76, (222, 160, 110))]
    for x, y, w, h, c in jars:
        rrect(x, y, x + w, y + h, 12, c)
        rrect(x - 3, y - 14, x + w + 3, y + 2, 7, WOOD_D)
        ellipse(x + w / 2, y + h * 0.62, w * 0.3, h * 0.24, FLOUR, 0.85)
    # hanging utensils
    for x in (742, 812, 882):
        line(x, 326, x, 372, 6, INK, 0.75)
    ellipse(742, 398, 17, 27, (206, 214, 220))
    rrect(796, 372, 828, 424, 8, (206, 214, 220))
    line(882, 372, 882, 418, 12, WOOD)
    # string lights across the top
    bezier((-20, 30), (300, 130), (720, 130), (1044, 20), 5, INK, 0.55)
    rng = Lcg(7)
    for i in range(13):
        t = i / 12
        mt = 1 - t
        x = mt**3 * -20 + 3 * mt * mt * t * 300 + 3 * mt * t * t * 720 + t**3 * 1044
        y = mt**3 * 30 + 3 * mt * mt * t * 130 + 3 * mt * t * t * 130 + t**3 * 20
        col = [AMBER, CORAL, (140, 205, 170)][i % 3]
        circle(x, y + 16, 26, col, 0.20)
        circle(x, y + 16, 11, col)
        circle(x - 3, y + 12, 4, CREAM, 0.9)
        _ = rng.next()


def flour_cloud(cx, cy, scale, alpha):
    puffs = [(0, 0, 58), (-52, 14, 40), (54, 12, 44), (-24, -30, 38), (30, -28, 36), (0, 26, 46)]
    for dx, dy, r in puffs:
        ellipse(cx + dx * scale, cy + dy * scale, r * scale, r * 0.78 * scale, FLOUR, alpha)


def speckles(cx, cy, rx, ry, count, seed, alpha=0.9, rmax=7):
    rng = Lcg(seed)
    for _ in range(count):
        ang = rng.next() * 2 * math.pi
        rad = math.sqrt(rng.next())
        x = cx + rx * rad * math.cos(ang)
        y = cy + ry * rad * math.sin(ang)
        r = 2 + rng.next() * rmax
        ellipse(x, y, r, r * 0.75, FLOUR, alpha * (0.45 + 0.55 * rng.next()))


def loaf():
    """The hilariously lopsided sourdough, sagging off the right of the board."""
    # main body: tall proud dome leaning left, squashed right shoulder
    ellipse(486, 188, 222, 132, INK)                       # outline
    ellipse(486, 184, 214, 126, CRUST)
    ellipse(428, 146, 150, 88, CRUST_L, 0.85)              # lit top
    ellipse(530, 244, 172, 58, CRUST_D, 0.45)              # baked underside
    # drooping lobe: the right side gives up and slides off the board,
    # drawn in front so it clearly hangs from the loaf itself
    bezier((648, 196), (768, 214), (806, 292), (762, 362), 104, INK)
    bezier((648, 196), (768, 214), (806, 292), (762, 362), 92, CRUST)
    bezier((660, 188), (756, 206), (788, 278), (750, 340), 44, CRUST_L, 0.75)
    ellipse(758, 368, 48, 42, INK)
    ellipse(758, 364, 42, 37, CRUST)
    ellipse(744, 348, 26, 20, CRUST_L, 0.85)
    # sagging fold where the loaf gives up
    bezier((596, 116), (684, 140), (706, 214), (664, 268), 20, CRUST_D, 0.35)
    # scoring slashes, short and curved, opening pale
    for cx, cy in [(376, 138), (482, 112), (580, 132)]:
        arc(cx, cy + 26, 46, 30, math.pi * 1.18, math.pi * 1.82, 20, (250, 226, 178))
        arc(cx, cy + 26, 46, 30, math.pi * 1.22, math.pi * 1.78, 7, (226, 186, 128))
    # flour dusting on the crust
    speckles(452, 132, 168, 56, 80, 41, 0.75, 6)
    speckles(748, 300, 44, 62, 30, 43, 0.7, 5)
    # steam curls of fresh-baked pride, soft and thin
    for x, phase in [(404, 0), (512, 2), (620, 4)]:
        pts = [(x + 16 * math.sin(phase + i * 0.9), 52 - i * 11) for i in range(4)]
        for i in range(len(pts) - 1):
            line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 7, FLOUR, 0.4)


def board_and_arms():
    # arms first (behind board, in front of body sides): raised high, trembling
    for sx, hx, hy in [(352, 292, 286), (672, 738, 252)]:
        line(sx, 668, (sx + hx) / 2 + (-54 if sx < 512 else 54), 470, 62, INK)
        line(sx, 668, (sx + hx) / 2 + (-54 if sx < 512 else 54), 470, 48, MINT)
        line((sx + hx) / 2 + (-54 if sx < 512 else 54), 470, hx, hy, 58, INK)
        line((sx + hx) / 2 + (-54 if sx < 512 else 54), 470, hx, hy, 44, MINT)
        # elbow joint ring
        circle((sx + hx) / 2 + (-54 if sx < 512 else 54), 470, 30, TEAL)
        circle((sx + hx) / 2 + (-54 if sx < 512 else 54), 470, 15, MINT_D)
    # wooden board, tilted so the loaf slides right
    polygon([(228, 300), (812, 238), (826, 282), (242, 348)], INK)
    polygon([(236, 298), (806, 238), (818, 276), (248, 340)], WOOD)
    polygon([(248, 340), (818, 276), (818, 292), (248, 356)], WOOD_D)
    for t in (0.25, 0.5, 0.75):  # grain
        x0 = 236 + (806 - 236) * t
        line(x0 - 90, 298 - 60 * t + 16, x0 + 90, 298 - 60 * t - 4, 5, WOOD_D, 0.5)
    # hands gripping the board edge: three stubby fingers each
    for hx, hy in [(292, 292), (738, 258)]:
        ellipse(hx, hy + 16, 40, 32, INK)
        ellipse(hx, hy + 14, 34, 27, MINT)
        for f in (-22, 0, 22):
            line(hx + f, hy + 18, hx + f * 1.15, hy - 22, 19, INK)
            line(hx + f, hy + 18, hx + f * 1.15, hy - 22, 13, MINT)
        speckles(hx, hy + 8, 30, 20, 16, hx, 0.9, 5)


def robot():
    # soft shadow
    ellipse(512, 946, 250, 34, (120, 62, 34), 0.45)
    # legs and shoes, planted wide with effort
    line(452, 856, 424, 920, 54, INK)
    line(452, 856, 424, 920, 42, MINT_D)
    line(572, 856, 602, 920, 54, INK)
    line(572, 856, 602, 920, 42, MINT_D)
    ellipse(410, 932, 62, 26, INK)
    ellipse(410, 926, 56, 22, CORAL)
    ellipse(616, 932, 62, 26, INK)
    ellipse(616, 926, 56, 22, CORAL)
    rect(362, 920, 458, 932, CREAM, 0.85)
    rect(568, 920, 664, 932, CREAM, 0.85)
    # body: round enamel belly
    ellipse(512, 738, 196, 168, INK)
    ellipse(512, 734, 188, 160, MINT)
    ellipse(452, 668, 104, 78, (205, 238, 220), 0.8)
    # apron, dusted white, with a heart pocket
    polygon([(404, 640), (620, 640), (656, 884), (368, 884)], INK)
    polygon([(412, 646), (612, 646), (646, 876), (378, 876)], CREAM)
    line(440, 646, 452, 592, 20, CORAL)     # straps
    line(584, 646, 572, 592, 20, CORAL)
    rect(404, 636, 620, 664, CORAL)          # waistband
    for x in range(420, 616, 28):            # stitching
        line(x, 650, x + 13, 650, 5, CREAM, 0.9)
    # pocket + heart
    rrect(456, 772, 568, 856, 18, (250, 238, 214))
    rrect(456, 772, 568, 792, 9, (238, 220, 188))
    circle(492, 816, 17, CORAL)
    circle(532, 816, 17, CORAL)
    polygon([(476, 822), (548, 822), (512, 862)], CORAL)
    # flour handprint slapped on the apron
    ellipse(430, 724, 26, 30, FLOUR, 0.95)
    for dx, dy in [(-26, -34), (-9, -44), (9, -44), (26, -32)]:
        line(430 + dx * 0.5, 706, 430 + dx, 724 + dy, 13, FLOUR, 0.95)
    speckles(512, 760, 130, 110, 110, 99, 0.8, 7)
    # neck ring
    rrect(468, 576, 556, 612, 16, TEAL)
    circle(512, 594, 13, AMBER)

    # --- head ---
    ellipse(512, 448, 216, 192, INK)
    ellipse(512, 444, 208, 184, MINT)
    ellipse(430, 372, 118, 82, (214, 242, 226), 0.85)
    # ear caps / side dials
    for ex in (302, 722):
        circle(ex, 462, 42, INK)
        circle(ex, 462, 36, TEAL)
        circle(ex, 462, 17, AMBER)
        circle(ex, 462, 7, INK)
    # face screen
    ellipse(512, 462, 168, 140, INK)
    ellipse(512, 458, 160, 132, (58, 66, 78))
    ellipse(452, 398, 92, 52, (96, 110, 128), 0.55)
    # left eye: big, glowing, hopeful
    circle(448, 452, 52, GLOW, 0.35)
    circle(448, 452, 40, AMBER)
    circle(448, 452, 24, (255, 226, 150))
    circle(434, 436, 11, FLOUR)
    # right eye: squinting with pride (happy arc), also glowing
    arc(584, 466, 42, 34, math.pi * 1.08, math.pi * 1.92, 17, GLOW, 0.4)
    arc(584, 466, 42, 34, math.pi * 1.08, math.pi * 1.92, 11, AMBER)
    # raised proud brows
    arc(448, 404, 46, 26, math.pi * 1.15, math.pi * 1.85, 10, GLOW, 0.85)
    arc(584, 400, 44, 24, math.pi * 1.15, math.pi * 1.85, 10, GLOW, 0.85)
    # open triumphant smile with tongue
    ellipse(516, 540, 52, 40, INK)
    ellipse(516, 536, 46, 35, (122, 52, 52))
    ellipse(516, 556, 32, 17, (244, 128, 128))
    rect(478, 506, 554, 524, FLOUR)  # top teeth
    # blush, half-buried in flour
    ellipse(392, 528, 34, 20, BLUSH, 0.85)
    ellipse(640, 528, 34, 20, BLUSH, 0.85)
    # flour all over the face: dusted cap, cheek smear, nose dab
    speckles(512, 356, 170, 52, 90, 55, 0.9, 7)
    ellipse(640, 500, 44, 34, FLOUR, 0.5)
    ellipse(402, 486, 38, 30, FLOUR, 0.45)
    circle(516, 500, 13, FLOUR, 0.95)
    speckles(512, 470, 150, 120, 36, 77, 0.45, 4)
    # antenna with a wheat stalk, bent from the flour fight
    bezier((512, 262), (540, 214), (586, 196), (624, 208), 12, TEAL)
    for i in range(5):
        t = i / 4
        x = 586 + 44 * t
        y = 196 + 16 * t * t
        ellipse(x, y - 14, 9, 17, AMBER)
        ellipse(x + 12, y - 4, 8, 14, (240, 158, 62))
    # (chef hat is drawn last, knocked forward over the forehead)


def props():
    # tipped flour sack, bottom-left: the opponent it lost to
    ellipse(168, 918, 130, 26, (120, 62, 34), 0.4)
    polygon([(84, 806), (238, 776), (286, 884), (120, 922)], INK)
    polygon([(94, 808), (232, 782), (274, 878), (126, 912)], (232, 204, 164))
    ellipse(168, 856, 82, 52, (238, 214, 178), 0.9)   # bulging sack belly
    polygon([(94, 808), (232, 782), (244, 816), (106, 844)], (214, 182, 138))
    line(104, 838, 238, 810, 7, (190, 152, 108), 0.8)  # folded cuff seam
    ellipse(268, 886, 52, 30, FLOUR)          # spilling out
    ellipse(316, 902, 66, 22, FLOUR, 0.95)
    ellipse(150, 916, 90, 18, FLOUR, 0.8)
    text("FLOUR", 182, 852, 4, (150, 104, 62))
    # mixing bowl with dough, bottom-right
    ellipse(856, 922, 118, 24, (120, 62, 34), 0.4)
    ellipse(856, 838, 74, 40, (250, 230, 196))       # dough blob
    ellipse(830, 822, 34, 22, (255, 242, 216))
    polygon([(742, 852), (970, 852), (928, 930), (784, 930)], INK)
    polygon([(752, 856), (960, 856), (922, 922), (790, 922)], TEAL)
    ellipse(856, 856, 104, 18, (96, 178, 168))
    for x in range(786, 934, 30):
        circle(x, 892, 7, CREAM, 0.8)
    # rolling pin leaning by the bowl
    line(946, 776, 884, 884, 34, WOOD)
    line(946, 776, 884, 884, 34, WOOD_D, 0.0)
    line(958, 758, 946, 776, 16, WOOD_D)
    speckles(912, 836, 26, 44, 26, 21, 0.85, 5)
    # flour footprints trailing to the robot
    for x, y, s in [(330, 966, 1.0), (392, 940, 0.85), (648, 952, 0.9), (706, 976, 1.05)]:
        ellipse(x, y, 20 * s, 12 * s, FLOUR, 0.75)
        for toe in (-13, 0, 13):
            circle(x + toe * s, y - 14 * s, 5 * s, FLOUR, 0.75)


def chef_hat():
    """Chef hat knocked sideways over the forehead, dusted white."""
    ellipse(356, 356, 88, 54, INK)
    ellipse(356, 352, 82, 49, CREAM)
    circle(302, 322, 44, INK)
    circle(302, 318, 39, CREAM)
    circle(362, 300, 52, INK)
    circle(362, 296, 47, CREAM)
    circle(420, 326, 38, INK)
    circle(420, 322, 33, CREAM)
    polygon([(284, 372), (432, 350), (440, 398), (292, 422)], INK)
    polygon([(292, 374), (426, 353), (433, 392), (300, 414)], (250, 240, 222))
    speckles(362, 322, 88, 46, 70, 33, 0.95, 7)


def finishing():
    # flour clouds still hanging in the air
    flour_cloud(238, 560, 0.85, 0.30)
    flour_cloud(806, 520, 0.95, 0.30)
    flour_cloud(512, 300, 1.15, 0.16)
    speckles(512, 430, 470, 330, 160, 123, 0.5, 4)
    # sparkles of triumph
    for x, y, r in [(196, 330, 26), (846, 150, 30), (900, 430, 22), (128, 640, 20), (700, 96, 20)]:
        star(x, y, r, AMBER, 0.95)
        star(x, y, r * 0.45, CREAM)
    # wobble lines by the sagging lobe: it might slide!
    for i, r in enumerate((34, 56, 78)):
        arc(800, 330, r, r * 0.8, -0.5, 0.9, 7, CORAL_D, 0.75 - i * 0.18)
    # ribbon banner
    polygon([(212, 948), (268, 966), (268, 1006), (212, 1024), (236, 986)], CORAL_D)
    polygon([(812, 948), (756, 966), (756, 1006), (812, 1024), (788, 986)], CORAL_D)
    rrect(222, 940, 802, 1018, 26, INK)
    rrect(230, 948, 794, 1010, 20, CORAL)
    text("LOAF ACHIEVED!", 512, 981, 6, CREAM)
    # gentle vignette
    for i in range(26):
        a = 0.16 * (1 - i / 26)
        rect(0, i * 2, W - 1, i * 2 + 1, (120, 64, 40), a * 0.5)
        rect(0, H - 2 - i * 2, W - 1, H - 1 - i * 2, (120, 64, 40), a)
        rect(i * 2, 0, i * 2 + 1, H - 1, (120, 64, 40), a * 0.6)
        rect(W - 2 - i * 2, 0, W - 1 - i * 2, H - 1, (120, 64, 40), a * 0.6)


def render():
    background()
    window()
    shelf_and_lights()
    props()
    robot()
    board_and_arms()
    loaf()
    chef_hat()
    finishing()


def write_png(path):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += buf[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    if len(sys.argv) > 1:
        out = sys.argv[1]
    elif os.path.isdir("/output"):
        out = "/output/entry.png"
    else:
        out = "entry.png"
    render()
    size = write_png(out)
    print(f"wrote {out} ({W}x{H}, {size} bytes)")


if __name__ == "__main__":
    main()
