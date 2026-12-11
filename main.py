#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

The door just opened. The fridge light catches the secret poker game
mid-hand: milk dealing, pickle palming an ace behind its back, cheese
sweating over its cards, the egg and the cake turned around in their
seats, everyone frozen and staring at you. One frame, one joke: caught.

Pure stdlib: a small scanline rasterizer (2x supersampled) and a PNG
encoder written from scratch. Writes /output/entry.png (1024x1024).
"""

import math
import os
import struct
import sys
import zlib

SS = 2                 # supersampling factor, downsampled at the end
W = H = 1024           # logical canvas; gate allows at most 1024x1024


def C(hexs):
    return (int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def shade(a, f):
    return tuple(max(0, min(255, round(v * f))) for v in a)


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w, h, ss):
        self.w, self.h, self.ss = w, h, ss
        self.W, self.H = w * ss, h * ss
        self.buf = bytearray(self.W * self.H * 3)
        self._luts = {}

    # -- low level row spans (device pixels) --
    def _span(self, y, x0, x1, color):
        if y < 0 or y >= self.H:
            return
        x0 = max(0, x0)
        x1 = min(self.W - 1, x1)
        if x1 < x0:
            return
        i = (y * self.W + x0) * 3
        n = x1 - x0 + 1
        self.buf[i:i + n * 3] = bytes(color) * n

    def _lut(self, color, alpha):
        key = (color, alpha)
        got = self._luts.get(key)
        if got is None:
            got = tuple(
                bytes(round(v * (1 - alpha) + color[ch] * alpha)
                      for v in range(256))
                for ch in range(3))
            self._luts[key] = got
        return got

    def _span_alpha(self, y, x0, x1, color, alpha):
        if y < 0 or y >= self.H or alpha <= 0:
            return
        if alpha >= 1:
            self._span(y, x0, x1, color)
            return
        x0 = max(0, x0)
        x1 = min(self.W - 1, x1)
        if x1 < x0:
            return
        luts = self._lut(color, alpha)
        base = (y * self.W + x0) * 3
        n = x1 - x0 + 1
        for ch in range(3):
            seg = bytes(self.buf[base + ch:base + ch + n * 3:3])
            self.buf[base + ch:base + ch + n * 3:3] = seg.translate(luts[ch])

    def _put(self, y, x0, x1, color, alpha):
        if alpha is None:
            self._span(y, x0, x1, color)
        else:
            self._span_alpha(y, x0, x1, color, alpha)

    # -- shapes (logical coordinates) --
    def rect(self, x, y, w, h, color, alpha=None):
        s = self.ss
        x0, x1 = round(x * s), round((x + w) * s) - 1
        for yy in range(round(y * s), round((y + h) * s)):
            self._put(yy, x0, x1, color, alpha)

    def vgrad(self, x, y, w, h, top, bottom):
        s = self.ss
        rows = round(h * s)
        for i in range(rows):
            col = mix(top, bottom, i / max(1, rows - 1))
            self._span(round(y * s) + i, round(x * s),
                       round((x + w) * s) - 1, col)

    def ellipse(self, cx, cy, rx, ry, color, alpha=None):
        s = self.ss
        cy, ry, cx, rx = cy * s, ry * s, cx * s, rx * s
        y0, y1 = int(math.floor(cy - ry)), int(math.ceil(cy + ry))
        for yy in range(y0, y1 + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._put(yy, round(cx - dx), round(cx + dx), color, alpha)

    def ring(self, cx, cy, rx, ry, width, color, alpha=None):
        """Ellipse outline: outer spans minus inner spans, row by row."""
        s = self.ss
        cy, ry, cx, rx = cy * s, ry * s, cx * s, rx * s
        wdt = width * s
        irx, iry = max(1.0, rx - wdt), max(1.0, ry - wdt)
        y0, y1 = int(math.floor(cy - ry)), int(math.ceil(cy + ry))
        for yy in range(y0, y1 + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            ti = (yy - cy) / iry
            if abs(ti) >= 1:
                self._put(yy, round(cx - dx), round(cx + dx), color, alpha)
            else:
                di = irx * math.sqrt(1 - ti * ti)
                self._put(yy, round(cx - dx), round(cx - di), color, alpha)
                self._put(yy, round(cx + di), round(cx + dx), color, alpha)

    def circle(self, cx, cy, r, color, alpha=None):
        self.ellipse(cx, cy, r, r, color, alpha)

    def poly(self, pts, color, alpha=None):
        s = self.ss
        P = [(x * s, y * s) for x, y in pts]
        ys = [p[1] for p in P]
        y0, y1 = int(math.floor(min(ys))), int(math.ceil(max(ys)))
        n = len(P)
        for yy in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1e = P[i]
                x2, y2e = P[(i + 1) % n]
                if (y1e <= yy < y2e) or (y2e <= yy < y1e):
                    xs.append(x1 + (yy - y1e) * (x2 - x1) / (y2e - y1e))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._put(yy, round(xs[i]), round(xs[i + 1]), color, alpha)

    def poly_outline(self, pts, width, color, alpha=None):
        n = len(pts)
        for i in range(n):
            self.line(pts[i], pts[(i + 1) % n], width, color, alpha)

    def line(self, p1, p2, width, color, alpha=None):
        """Thick line as a rectangle with round caps."""
        (x1, y1), (x2, y2) = p1, p2
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * width / 2, dx / ln * width / 2
        self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                   (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color, alpha)
        self.circle(x1, y1, width / 2, color, alpha)
        self.circle(x2, y2, width / 2, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=None):
        """Stroked elliptical arc, angles in degrees (0 = +x, cw positive)."""
        steps = max(8, int(abs(a1 - a0) / 6))
        prev = None
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.line(prev, p, width, color, alpha)
            prev = p

    def rrect(self, x, y, w, h, r, color, alpha=None):
        self.rect(x + r, y, w - 2 * r, h, color, alpha)
        self.rect(x, y + r, w, h - 2 * r, color, alpha)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color, alpha)

    def downsample(self):
        """Box-downsample by ss, return (w, h, bytes RGB)."""
        s, W, H = self.ss, self.W, self.H
        out = bytearray(self.w * self.h * 3)
        buf = self.buf
        if s == 1:
            return self.w, self.h, bytes(buf)
        area = s * s
        for y in range(self.h):
            for x in range(self.w):
                r = g = b = 0
                base = (y * s * W + x * s) * 3
                for dy in range(s):
                    i = base + dy * W * 3
                    for dx in range(s):
                        j = i + dx * 3
                        r += buf[j]
                        g += buf[j + 1]
                        b += buf[j + 2]
                o = (y * self.w + x) * 3
                out[o] = r // area
                out[o + 1] = g // area
                out[o + 2] = b // area
        return self.w, self.h, bytes(out)


# ---------------------------------------------------------------- palette
INK = C("#10151f")          # cartoon outline
WALL_TOP = C("#27435f")
WALL_BOT = C("#152a42")
FRAME = C("#0a1420")
SIDE = C("#1c3249")
SHELF = C("#33526f")
SHELF_EDGE = C("#4d7599")
JAR = C("#20394f")
JAR_LID = C("#2e4d68")
WARM = C("#ffd98a")
WARM_DEEP = C("#ffb84d")
FELT = C("#1f8a54")
FELT_DARK = C("#166b3f")
RIM = C("#7a4a26")
RIM_DARK = C("#54300f")
PICKLE = C("#63ad47")
PICKLE_DARK = C("#417c2c")
PICKLE_LIGHT = C("#8fce6e")
MILK = C("#f2f5f7")
MILK_SHADE = C("#d7e1e9")
MILK_BLUE = C("#2f6fd0")
CHEESE = C("#f7b731")
CHEESE_DARK = C("#dd9412")
EGG = C("#fdfbf2")
YOLK = C("#ffb020")
CAKE_PINK = C("#f49fb4")
CAKE_CREAM = C("#fff1dc")
CAKE_SPONGE = C("#f0c078")
CHERRY = C("#d7263d")
CARD = C("#ffffff")
CARD_BACK = C("#2f6fd0")
RED = C("#d7263d")
BLACK = C("#22252b")
SWEAT = C("#aee2ff")
MIST = C("#cfe6f5")


# ---------------------------------------------------------------- helpers
def shadow(cv, cx, cy, rx, ry, alpha=0.35):
    cv.ellipse(cx, cy, rx, ry, C("#060d16"), alpha)


def eye(cv, cx, cy, r, look=(0, 0), lid=0.0):
    """Big white eye, pupil staring at the viewer (or offset by look)."""
    cv.ellipse(cx, cy, r * 0.82, r, INK)
    cv.ellipse(cx, cy, r * 0.82 - 3, r - 3, C("#ffffff"))
    px, py = cx + look[0] * r * 0.34, cy + look[1] * r * 0.34
    cv.circle(px, py, r * 0.42, INK)
    cv.circle(px - r * 0.14, py - r * 0.16, r * 0.14, C("#ffffff"))
    if lid > 0:  # heavy eyelid from the top
        cv.ellipse(cx, cy - r * (1.05 - lid), r * 0.85, r * 0.55, INK)


def brow(cv, cx, cy, w, tilt=0.0, color=INK):
    """Raised worried brow: a short arc, tilt lifts the inner end."""
    cv.line((cx - w / 2, cy + tilt), (cx + w / 2, cy - tilt), 9, color)


def mouth_o(cv, cx, cy, r):
    cv.ellipse(cx, cy, r * 0.8, r, INK)
    cv.ellipse(cx, cy + r * 0.35, r * 0.45, r * 0.4, C("#8c3b4a"))


def mouth_wavy(cv, cx, cy, w):
    pts = []
    for i in range(9):
        pts.append((cx - w / 2 + w * i / 8,
                    cy + (4 if i % 2 else -4)))
    for a, b in zip(pts, pts[1:]):
        cv.line(a, b, 7, INK)


def sweat_drop(cv, cx, cy, s=1.0):
    cv.poly([(cx, cy - 26 * s), (cx - 15 * s, cy + 8 * s),
             (cx + 15 * s, cy + 8 * s)], SWEAT)
    cv.circle(cx, cy + 8 * s, 15 * s, SWEAT)
    cv.circle(cx - 5 * s, cy + 4 * s, 5 * s, C("#ffffff"))


def card(cv, cx, cy, w, h, angle, face=True, pip=RED, shape="diamond"):
    """A playing card rotated by angle degrees around its center."""
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)

    def rot(dx, dy):
        return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)

    corners = [rot(-w / 2, -h / 2), rot(w / 2, -h / 2),
               rot(w / 2, h / 2), rot(-w / 2, h / 2)]
    cv.poly(corners, INK)
    inner = [rot(-w / 2 + 4, -h / 2 + 4), rot(w / 2 - 4, -h / 2 + 4),
             rot(w / 2 - 4, h / 2 - 4), rot(-w / 2 + 4, h / 2 - 4)]
    cv.poly(inner, CARD if face else CARD_BACK)
    if face:
        if shape == "diamond":
            cv.poly([rot(0, -h * 0.24), rot(w * 0.2, 0),
                     rot(0, h * 0.24), rot(-w * 0.2, 0)], pip)
        elif shape == "heart":
            cv.circle(*rot(-w * 0.11, -h * 0.1), w * 0.14, pip)
            cv.circle(*rot(w * 0.11, -h * 0.1), w * 0.14, pip)
            cv.poly([rot(-w * 0.24, -h * 0.04), rot(w * 0.24, -h * 0.04),
                     rot(0, h * 0.26)], pip)
        else:  # spade-ish: black circle + stem
            cv.circle(*rot(0, -h * 0.06), w * 0.19, pip)
            cv.poly([rot(-w * 0.12, h * 0.24), rot(w * 0.12, h * 0.24),
                     rot(0, h * 0.02)], pip)
        cv.circle(*rot(-w / 2 + 13, -h / 2 + 15), 6, pip)
    else:
        for dx in (-w * 0.22, 0, w * 0.22):
            for dy in (-h * 0.3, 0, h * 0.3):
                cv.circle(*rot(dx, dy), 5, C("#bcd6f5"))


def chip_stack(cv, cx, cy, colors, n=4, r=30):
    for i in range(n):
        y = cy - i * 11
        col = colors[i % len(colors)]
        cv.ellipse(cx, y + 5, r, r * 0.36, shade(col, 0.62))
        cv.ellipse(cx, y, r, r * 0.36, col)
        for k in range(6):
            a = math.radians(k * 60 + 18)
            cv.circle(cx + r * 0.8 * math.cos(a),
                      y + r * 0.29 * math.sin(a), 5, C("#ffffff"))
        cv.ring(cx, y, r * 0.52, r * 0.19, 4, shade(col, 0.75))


# ---------------------------------------------------------------- scene
def draw_room(cv):
    # outer frame (the dark kitchen around the open fridge)
    cv.rect(0, 0, W, H, FRAME)
    # back wall
    cv.vgrad(86, 66, 852, 892, WALL_TOP, WALL_BOT)
    # side walls in slight perspective
    cv.poly([(0, 0), (86, 66), (86, 958), (0, 1024)], SIDE)
    cv.poly([(1024, 0), (938, 66), (938, 958), (1024, 1024)], shade(SIDE, 0.85))
    cv.poly([(0, 0), (1024, 0), (938, 66), (86, 66)], shade(SIDE, 1.12))
    # shelf floor the game sits on + crisper drawer below
    cv.poly([(86, 906), (938, 906), (1024, 1024), (0, 1024)], C("#1a3049"))
    cv.rect(86, 892, 852, 16, SHELF)
    cv.rect(86, 892, 852, 5, SHELF_EDGE)
    cv.rrect(300, 928, 424, 62, 14, C("#22405c"))
    cv.rrect(452, 946, 120, 12, 6, C("#3d6591"))
    # top shelf with jars in shadow
    cv.rect(86, 252, 852, 14, SHELF)
    cv.rect(86, 252, 852, 5, SHELF_EDGE)
    for jx, jw, jh in ((128, 74, 118), (222, 56, 92), (742, 62, 104),
                       (824, 84, 128)):
        cv.rrect(jx, 252 - jh, jw, jh, 12, JAR)
        cv.rrect(jx - 3, 252 - jh - 16, jw + 6, 20, 6, JAR_LID)
        cv.rect(jx + 10, 252 - jh + 22, 9, jh - 44, C("#33526f"), 0.8)
    # a bottle and a jam jar peeking between the shelf goods
    cv.rrect(308, 168, 40, 84, 10, JAR)
    cv.rect(320, 140, 16, 32, JAR)
    cv.rrect(664, 196, 52, 56, 9, C("#3a2c3f"))
    cv.rrect(660, 182, 60, 17, 6, C("#5a4460"))
    # a string of sausages hanging from the top shelf, left corner
    cv.line((150, 266), (150, 292), 5, INK)
    for i, sy in enumerate((316, 362, 408)):
        cv.ellipse(150, sy, 27, 26, INK)
        cv.ellipse(150, sy, 22, 21, C("#a44a3a") if i % 2 else C("#b85540"))
        cv.ellipse(141, sy - 8, 8, 6, C("#d98a70"))
    # clock on the back wall: 3:00 sharp, clear of the bulb
    cx, cy, r = 848, 352, 42
    cv.circle(cx, cy, r + 7, INK)
    cv.circle(cx, cy, r, C("#e9f1f7"))
    for k in range(12):
        a = math.radians(k * 30)
        cv.line((cx + (r - 11) * math.sin(a), cy - (r - 11) * math.cos(a)),
                (cx + (r - 4) * math.sin(a), cy - (r - 4) * math.cos(a)),
                5, INK)
    cv.line((cx, cy), (cx, cy - r + 14), 8, INK)          # minute hand up
    cv.line((cx, cy), (cx + r - 20, cy), 10, INK)          # hour hand at 3
    cv.circle(cx, cy, 7, RED)


def draw_bulb_and_cone(cv):
    # warm cone of light, layered alpha, behind the cast
    for i, (spread, alpha) in enumerate(((430, 0.10), (360, 0.13),
                                         (290, 0.16))):
        cv.poly([(512, 196), (512 - spread, 860), (512 + spread, 860)],
                WARM, alpha)
    cv.ellipse(512, 830, 400, 96, WARM, 0.14)   # pool of light on the shelf


def draw_bulb(cv):
    cv.line((512, 66), (512, 128), 7, INK)                 # cord
    cv.poly([(490, 128), (534, 128), (526, 158), (498, 158)], C("#39424e"))
    cv.poly_outline([(490, 128), (534, 128), (526, 158), (498, 158)], 5, INK)
    for r, a in ((96, 0.10), (70, 0.14), (48, 0.20)):      # glow
        cv.circle(512, 196, r, WARM, a)
    cv.circle(512, 196, 37, INK)
    cv.circle(512, 196, 32, C("#ffe9b0"))
    cv.arc(512, 200, 13, 15, 200, 340, 5, WARM_DEEP)        # filament
    cv.circle(500, 184, 8, C("#ffffff"))


def arm(cv, p1, p2, p3, color, width=26):
    """Two-segment cartoon arm with a round hand."""
    cv.line(p1, p2, width + 9, INK)
    cv.line(p2, p3, width + 9, INK)
    cv.line(p1, p2, width, color)
    cv.line(p2, p3, width, color)
    cv.circle(p3[0], p3[1], width * 0.62 + 4, INK)
    cv.circle(p3[0], p3[1], width * 0.62, color)


def draw_milk(cv):
    """The dealer, back center: tall carton, frozen mid-deal."""
    shadow(cv, 512, 652, 120, 26)
    # body
    cv.rrect(424, 376, 176, 278, 16, INK)
    cv.rrect(430, 382, 164, 266, 12, MILK)
    # gable top with the sealed fin of a milk carton
    cv.poly([(424, 386), (478, 322), (546, 322), (600, 386)], INK)
    cv.poly([(434, 382), (482, 330), (542, 330), (590, 382)], MILK_SHADE)
    cv.poly([(512, 330), (542, 330), (590, 382), (512, 382)], C("#c3d2de"))
    cv.rrect(468, 302, 88, 26, 8, INK)
    cv.rrect(474, 307, 76, 16, 6, MILK_SHADE)
    # blue label band with cow spots, above the felt line
    cv.rect(430, 540, 164, 60, MILK_BLUE)
    cv.ellipse(476, 572, 30, 19, C("#ffffff"), 0.9)
    cv.ellipse(548, 560, 20, 13, C("#ffffff"), 0.9)
    cv.ellipse(458, 420, 20, 13, MILK_SHADE)
    cv.ellipse(566, 448, 15, 10, MILK_SHADE)
    # face: wide guilty stare, brows up in the middle
    brow(cv, 476, 438, 52, tilt=9)
    brow(cv, 548, 438, 52, tilt=-9)
    eye(cv, 476, 478, 30)
    eye(cv, 548, 478, 30)
    mouth_o(cv, 512, 526, 14)


def draw_pickle(cv):
    """Left player: palming an ace behind its back."""
    shadow(cv, 228, 748, 104, 24)
    # hidden ace behind the back, peeking out for the viewer: the hero gag
    card(cv, 96, 630, 74, 104, -30, face=True, pip=BLACK, shape="spade")
    arm(cv, (168, 580), (112, 612), (116, 678), PICKLE_DARK, width=24)
    # body: tilted capsule
    tilt = math.radians(-7)
    cx, cy, rx, ry = 232, 556, 76, 172
    pts = []
    for i in range(40):
        a = 2 * math.pi * i / 40
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * math.cos(tilt) - y * math.sin(tilt),
                    cy + x * math.sin(tilt) + y * math.cos(tilt)))
    cv.poly(pts, INK)
    inner = [(cx + (x - cx) * 0.93, cy + (y - cy) * 0.96) for x, y in pts]
    cv.poly(inner, PICKLE)
    # bumps and a sheen
    for bx, by in ((196, 452), (262, 500), (188, 556), (268, 606),
                   (214, 660), (250, 420)):
        cv.circle(bx, by, 11, PICKLE_LIGHT)
        cv.circle(bx - 3, by - 3, 4, C("#c9ecb2"))
    cv.arc(232, 556, 52, 138, 118, 196, 13, PICKLE_LIGHT, 0.55)
    # face
    brow(cv, 204, 450, 46, tilt=8)
    brow(cv, 262, 444, 46, tilt=-8)
    eye(cv, 206, 490, 27)
    eye(cv, 264, 484, 27)
    mouth_wavy(cv, 236, 542, 48)


def draw_cheese(cv):
    """Right player: a wedge sweating over a bad hand."""
    shadow(cv, 806, 748, 118, 24)
    # wedge body, tip toward the table, tall end well clear of the felt
    body = [(644, 652), (896, 396), (896, 730)]
    cv.poly(body, INK)
    inner = [(660, 648), (888, 414), (888, 720)]
    cv.poly(inner, CHEESE)
    cv.poly([(660, 648), (888, 720), (888, 676)], CHEESE_DARK, 0.55)
    # holes
    for hx, hy, hr in ((824, 516, 29), (762, 614, 20), (856, 640, 23),
                       (830, 474, 15)):
        cv.circle(hx, hy, hr, CHEESE_DARK)
        cv.arc(hx, hy, hr, hr, 40, 150, 6, shade(CHEESE_DARK, 0.7))
    # face on the tall end
    brow(cv, 802, 500, 44, tilt=8)
    brow(cv, 858, 494, 44, tilt=-8)
    eye(cv, 804, 538, 26)
    eye(cv, 858, 532, 26)
    mouth_o(cv, 832, 588, 14)
    sweat_drop(cv, 912, 424, 1.15)
    sweat_drop(cv, 726, 470, 0.8)


def draw_table(cv):
    shadow(cv, 512, 868, 370, 38, 0.45)
    # upturned container lid as the poker table: rim, then felt
    cv.ellipse(512, 726, 352, 132, INK)
    cv.ellipse(512, 720, 352, 132, RIM_DARK)
    cv.ellipse(512, 708, 352, 132, RIM)
    cv.ellipse(512, 702, 322, 112, INK)
    cv.ellipse(512, 702, 314, 106, FELT)
    cv.ring(512, 702, 274, 86, 5, FELT_DARK)
    # the pot: face-up cards and a heap of chips in the middle
    card(cv, 466, 714, 54, 76, -78, face=True, pip=RED, shape="heart")
    card(cv, 526, 720, 54, 76, -96, face=True, pip=BLACK, shape="spade")
    chip_stack(cv, 600, 728, [RED, MILK_BLUE, BLACK], n=5, r=31)
    chip_stack(cv, 424, 754, [MILK_BLUE, RED], n=3, r=29)
    chip_stack(cv, 512, 766, [BLACK, RED, MILK_BLUE, C("#f2f5f7")], n=4, r=30)
    # each seat's own stack, and a few loose chips on the felt
    chip_stack(cv, 316, 716, [RED, C("#f2f5f7")], n=3, r=27)
    chip_stack(cv, 708, 716, [MILK_BLUE, BLACK], n=3, r=27)
    for lx, ly, lc in ((452, 668, RED), (574, 664, MILK_BLUE),
                       (512, 648, C("#f2f5f7")), (386, 700, BLACK),
                       (644, 700, RED)):
        cv.ellipse(lx, ly + 4, 24, 9, shade(lc, 0.62))
        cv.ellipse(lx, ly, 24, 9, lc)
        cv.ring(lx, ly, 13, 5, 3, shade(lc, 0.75))
    # a chip frozen mid-bounce off the felt
    cv.ellipse(346, 652, 26, 10, RED)
    cv.ring(346, 652, 26, 10, 5, C("#ffffff"))
    for dx, dy in ((-34, -26), (34, -26), (0, -40)):
        cv.line((346 + dx * 0.6, 652 + dy * 0.6), (346 + dx, 652 + dy),
                6, C("#ffffff"), 0.75)


def draw_hands(cv):
    """Arms and held cards, drawn over the felt: everyone frozen mid-hand."""
    # milk dealing: left hand reaching out, deck in the right,
    # one card frozen mid-air on its way to the pot
    arm(cv, (444, 540), (392, 592), (356, 632), MILK_SHADE)
    arm(cv, (580, 540), (640, 578), (670, 616), MILK_SHADE)
    card(cv, 674, 610, 56, 78, -14, face=False)
    card(cv, 608, 558, 68, 94, 38, face=True, pip=RED, shape="heart")
    # pickle's hand of cards, held up over the felt
    arm(cv, (292, 592), (344, 614), (378, 634), PICKLE, width=24)
    card(cv, 390, 602, 56, 78, -16, face=True, pip=RED, shape="heart")
    card(cv, 426, 610, 56, 78, 12, face=True, pip=BLACK, shape="spade")
    # cheese's hand, clutched low near the wedge tip
    arm(cv, (748, 644), (692, 640), (652, 648), CHEESE, width=24)
    card(cv, 624, 618, 56, 78, 18, face=True, pip=RED, shape="diamond")
    card(cv, 588, 606, 56, 78, -10, face=True, pip=BLACK, shape="spade")


def draw_egg(cv):
    """Front-left, turned around in its bottle-cap seat, caught."""
    shadow(cv, 298, 916, 96, 20)
    # bottle-cap stool
    cv.poly([(238, 884), (358, 884), (344, 918), (252, 918)], INK)
    cv.poly([(246, 888), (350, 888), (338, 914), (258, 914)], C("#c8d4de"))
    for i in range(7):
        x = 258 + i * 14
        cv.line((x, 890), (x - 2, 912), 5, C("#93a7b8"))
    # shell body
    cv.ellipse(298, 792, 80, 102, INK)
    cv.ellipse(298, 792, 73, 95, EGG)
    cv.arc(298, 792, 52, 76, 116, 200, 12, C("#e8e2cc"), 0.8)
    # yolk face
    cv.circle(298, 782, 47, INK)
    cv.circle(298, 782, 42, YOLK)
    brow(cv, 278, 754, 36, tilt=7)
    brow(cv, 318, 754, 36, tilt=-7)
    eye(cv, 280, 786, 19)
    eye(cv, 316, 786, 19)
    mouth_o(cv, 298, 820, 10)
    # tiny arms up in surrender, cards dropped on the felt edge
    arm(cv, (232, 806), (192, 762), (178, 716), EGG, width=20)
    arm(cv, (364, 806), (404, 762), (418, 716), EGG, width=20)
    card(cv, 420, 818, 50, 70, 24, face=True, pip=RED, shape="diamond")


def draw_cake(cv):
    """Front-right: a slice with a bite missing, fork behind its back,
    crumbs on its chin, whistling innocence."""
    shadow(cv, 726, 916, 112, 20)
    # fork hidden behind the back, peeking out
    fx, fy = 856, 796
    cv.line((fx, fy + 66), (fx + 14, fy - 30), 13, INK)
    cv.line((fx, fy + 66), (fx + 14, fy - 30), 8, C("#c8d4de"))
    for k in (-1, 0, 1):
        cv.line((fx + 14 + k * 13, fy - 30), (fx + 16 + k * 15, fy - 66),
                8, C("#c8d4de"))
    arm(cv, (800, 824), (846, 842), (854, 862), CAKE_PINK, width=22)
    # slice body: layered wedge
    body = [(628, 896), (628, 724), (726, 676), (824, 724), (824, 896)]
    cv.poly(body, INK)
    inner = [(636, 888), (636, 730), (726, 686), (816, 730), (816, 888)]
    cv.poly(inner, CAKE_SPONGE)
    # layers
    cv.poly([(636, 888), (816, 888), (816, 838), (636, 838)], CAKE_PINK)
    cv.poly([(636, 812), (816, 812), (816, 786), (636, 786)], CAKE_CREAM)
    cv.poly([(636, 760), (816, 760), (816, 730), (726, 686), (636, 730)],
            CAKE_PINK)
    # frosting cap with drips
    cv.poly([(628, 736), (726, 680), (824, 736), (824, 758),
             (786, 742), (748, 762), (706, 744), (668, 760), (628, 756)],
            C("#ffffff"))
    cv.poly_outline([(628, 736), (726, 680), (824, 736)], 6, INK)
    # the missing bite: scallops carved into the top-left edge, showing
    # pale sponge interior where the frosting and layers were eaten
    for bx, by, br in ((640, 722, 27), (666, 706, 24), (692, 694, 20)):
        cv.circle(bx, by, br, CAKE_CREAM)
    cv.arc(640, 722, 27, 27, 60, 250, 7, INK)
    cv.arc(666, 706, 24, 24, 70, 240, 7, INK)
    cv.arc(692, 694, 20, 20, 80, 230, 7, INK)
    for cx, cy, r in ((648, 730, 6), (672, 714, 5), (694, 702, 5)):
        cv.circle(cx, cy, r, CAKE_SPONGE)
    # cherry, slightly askew
    cv.line((726, 664), (744, 632), 7, C("#4a7c2f"))
    cv.circle(722, 678, 27, INK)
    cv.circle(722, 678, 22, CHERRY)
    cv.circle(714, 670, 7, C("#ffb3c0"))
    # innocent face: eyes slid sideways, whistling
    brow(cv, 692, 782, 42, tilt=5)
    brow(cv, 756, 782, 42, tilt=-5)
    eye(cv, 694, 816, 24, look=(0.9, -0.3))
    eye(cv, 754, 816, 24, look=(0.9, -0.3))
    cv.circle(726, 856, 11, INK)          # whistle
    cv.circle(726, 856, 6, C("#8c3b4a"))
    # crumbs on the chin
    for cx, cy, r in ((700, 878, 7), (726, 886, 6), (752, 876, 8),
                      (712, 866, 5), (742, 864, 5)):
        cv.circle(cx, cy, r, CAKE_SPONGE)
        cv.circle(cx - 2, cy - 2, r // 2, C("#c98d45"))
    # front arm raised, palms-out innocence
    arm(cv, (648, 830), (606, 796), (592, 752), CAKE_PINK, width=22)


def draw_atmosphere(cv):
    # cold mist pooling along the shelf
    for cx, cy, rx, ry, a in ((240, 884, 210, 30, 0.10),
                               (700, 892, 260, 34, 0.09),
                               (480, 866, 300, 26, 0.07)):
        cv.ellipse(cx, cy, rx, ry, MIST, a)
    # frost sparkles on the back wall
    for sx, sy, s in ((196, 330, 12), (716, 352, 12), (168, 640, 11),
                      (392, 330, 10), (640, 322, 10)):
        cv.line((sx - s, sy), (sx + s, sy), 5, MIST, 0.55)
        cv.line((sx, sy - s), (sx, sy + s), 5, MIST, 0.55)
    # warm rim light where the bulb catches each character's top edge
    cv.line((474, 306), (550, 306), 6, WARM, 0.55)
    cv.line((440, 380), (484, 334), 6, WARM, 0.35)
    cv.line((540, 334), (584, 380), 6, WARM, 0.35)
    cv.arc(232, 556, 70, 166, 218, 322, 7, mix(PICKLE, WARM, 0.55))
    cv.line((682, 626), (878, 434), 7, WARM, 0.32)
    cv.arc(298, 792, 75, 97, 218, 322, 6, mix(EGG, WARM, 0.5))
    cv.line((730, 684), (810, 722), 6, WARM, 0.32)
    # warm wash over everything, strongest near the bulb
    cv.poly([(512, 196), (150, 900), (874, 900)], WARM, 0.07)
    cv.circle(512, 196, 150, WARM, 0.06)
    # vignette: the dark kitchen pressing in at the corners
    for cx, cy in ((0, 0), (1024, 0), (0, 1024), (1024, 1024)):
        cv.circle(cx, cy, 430, FRAME, 0.20)
        cv.circle(cx, cy, 300, FRAME, 0.20)


def render():
    cv = Canvas(W, H, SS)
    draw_room(cv)
    draw_bulb_and_cone(cv)
    draw_milk(cv)
    draw_pickle(cv)
    draw_cheese(cv)
    draw_table(cv)
    draw_hands(cv)
    draw_egg(cv)
    draw_cake(cv)
    draw_bulb(cv)
    draw_atmosphere(cv)
    return cv.downsample()


# ---------------------------------------------------------------- PNG out
def _chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def write_png(path, w, h, rgb):
    stride = w * 3
    raw = bytearray()
    prev = bytes(stride)
    for y in range(h):
        row = rgb[y * stride:(y + 1) * stride]
        # pick the filter (None/Sub/Up) with the smallest signed-byte sum
        best, best_score = None, None
        for ftype in (0, 1, 2):
            if ftype == 0:
                filt = row
            elif ftype == 1:
                filt = bytes((row[i] - (row[i - 3] if i >= 3 else 0)) & 0xFF
                             for i in range(stride))
            else:
                filt = bytes((row[i] - prev[i]) & 0xFF for i in range(stride))
            score = sum(b if b < 128 else 256 - b for b in filt)
            if best_score is None or score < best_score:
                best, best_score = (ftype, filt), score
        raw.append(best[0])
        raw += best[1]
        prev = row
    png = (b"\x89PNG\r\n\x1a\n"
           + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + _chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    folder = os.path.dirname(out)
    if folder:
        os.makedirs(folder, exist_ok=True)
    w, h, rgb = render()
    size = write_png(out, w, h, rgb)
    print(f"wrote {out}: {w}x{h}, {size} bytes")


if __name__ == "__main__":
    main()
