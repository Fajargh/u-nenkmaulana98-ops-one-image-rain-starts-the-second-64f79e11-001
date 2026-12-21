#!/usr/bin/env python3
"""One Image: Rain Starts the Second the Laundry Goes Out.

A single cartoon frame, drawn from scratch with the Python standard
library only: a proud owner has *just* hung the last of the laundry
(empty basket, clothespin still in hand) under a bright sunny sky --
except for one smug storm cloud parked directly overhead, which has
clearly been waiting for exactly this moment.  The first fat raindrops
are already splashing on the clean shirts and on the owner's forehead
while the sun shines everywhere else and the cat makes its escape.

Rendered at 2x and box-downsampled for smooth edges, then encoded as
a 1024x1024 PNG with a hand-written encoder (zlib + struct).
"""

import math
import os
import struct
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor
W = SIZE * SS
H = SIZE * SS

# ---------------------------------------------------------------- palette
INK = (38, 34, 52)           # thick cartoon outline
SKY_TOP = (86, 178, 240)
SKY_BOT = (196, 236, 252)
SUN = (255, 205, 40)
SUN_CORE = (255, 228, 110)
CLOUD_WHITE = (255, 255, 255)
STORM = (62, 72, 96)
STORM_DARK = (44, 52, 74)
STORM_LIGHT = (92, 104, 132)
RAIN = (52, 140, 235)
RAIN_LIGHT = (140, 205, 255)
GRASS = (92, 190, 82)
GRASS_DARK = (62, 156, 62)
POLE = (146, 96, 58)
SKIN = (246, 183, 130)
SKIN_SHADE = (232, 158, 104)
HAIR = (70, 44, 30)
SHIRT_OWNER = (20, 168, 160)
PANTS_OWNER = (66, 84, 170)
RED = (232, 62, 66)
YELLOW = (255, 196, 32)
BLUE = (56, 110, 220)
PINK = (248, 130, 178)
WHITE_CLOTH = (252, 252, 248)
TEAL_CLOTH = (36, 196, 188)
ORANGE = (248, 132, 40)
BASKET = (198, 142, 84)
BASKET_DARK = (158, 106, 56)
CAT = (250, 150, 52)
CAT_DARK = (214, 110, 30)


class Canvas:
    """Tiny RGB rasterizer: spans, ellipses, polygons, thick lines."""

    def __init__(self):
        self.fb = bytearray(W * H * 3)

    # -- low level -----------------------------------------------------
    def span(self, y, x0, x1, color):
        if y < 0 or y >= H:
            return
        x0 = max(0, int(x0))
        x1 = min(W, int(x1))
        if x1 <= x0:
            return
        i = (y * W + x0) * 3
        self.fb[i:i + (x1 - x0) * 3] = bytes(color) * (x1 - x0)

    def blend_span(self, y, x0, x1, color, alpha):
        if y < 0 or y >= H:
            return
        x0 = max(0, int(x0))
        x1 = min(W, int(x1))
        fb = self.fb
        base = (y * W + x0) * 3
        inv = 1.0 - alpha
        r, g, b = color
        for k in range(x1 - x0):
            i = base + k * 3
            fb[i] = int(fb[i] * inv + r * alpha)
            fb[i + 1] = int(fb[i + 1] * inv + g * alpha)
            fb[i + 2] = int(fb[i + 2] * inv + b * alpha)

    # -- shapes (coordinates are in final-image space) -----------------
    def rect(self, x0, y0, x1, y1, color):
        for y in range(int(y0 * SS), int(y1 * SS)):
            self.span(y, x0 * SS, x1 * SS, color)

    def ellipse(self, cx, cy, rx, ry, color, alpha=None):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for y in range(int(cy - ry), int(cy + ry) + 1):
            t = (y - cy) / ry
            if abs(t) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            if alpha is None:
                self.span(y, cx - dx, cx + dx, color)
            else:
                self.blend_span(y, cx - dx, cx + dx, color, alpha)

    def circle(self, cx, cy, r, color, alpha=None):
        self.ellipse(cx, cy, r, r, color, alpha)

    def outlined_ellipse(self, cx, cy, rx, ry, color, width=6):
        self.ellipse(cx, cy, rx + width, ry + width, INK)
        self.ellipse(cx, cy, rx, ry, color)

    def polygon(self, pts, color):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        n = len(pts)
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) / (y1 - y0) * (x1 - x0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, nodes[i], nodes[i + 1], color)

    def outlined_polygon(self, pts, color, width=6):
        self.polygon(pts, color)
        n = len(pts)
        for i in range(n):
            self.line(pts[i][0], pts[i][1],
                      pts[(i + 1) % n][0], pts[(i + 1) % n][1], INK, width)

    def line(self, x0, y0, x1, y1, color, width=6):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(2, int(dist * SS / 2))
        r = width / 2.0
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, color)

    def arc(self, cx, cy, rx, ry, a0, a1, color, width=6):
        steps = 60
        prev = None
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.line(prev[0], prev[1], p[0], p[1], color, width)
            prev = p

    def curve(self, pts, color, width=6):
        """Quadratic-ish smooth curve through control points (Catmull-Rom)."""
        ext = [pts[0]] + list(pts) + [pts[-1]]
        prev = None
        for i in range(len(ext) - 3):
            p0, p1, p2, p3 = ext[i:i + 4]
            for j in range(21):
                t = j / 20.0
                t2, t3 = t * t, t * t * t
                x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                           (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                           (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
                y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                           (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                           (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
                if prev is not None:
                    self.line(prev[0], prev[1], x, y, color, width)
                prev = (x, y)

    # -- scene pieces --------------------------------------------------
    def sky(self):
        for y in range(H):
            t = y / H
            color = tuple(int(SKY_TOP[i] + (SKY_BOT[i] - SKY_TOP[i]) * t)
                          for i in range(3))
            self.span(y, 0, W, color)

    def sun(self, cx, cy):
        for k in range(12):
            a = math.radians(k * 30 + 10)
            self.line(cx + 82 * math.cos(a), cy + 82 * math.sin(a),
                      cx + 118 * math.cos(a), cy + 118 * math.sin(a),
                      SUN, 13)
        self.outlined_ellipse(cx, cy, 74, 74, SUN, 6)
        self.circle(cx, cy, 56, SUN_CORE)
        # cheerful, oblivious sun face
        self.circle(cx - 22, cy - 8, 7, INK)
        self.circle(cx + 22, cy - 8, 7, INK)
        self.arc(cx, cy + 6, 26, 20, 15, 165, INK, 7)
        self.circle(cx - 38, cy + 14, 10, (255, 170, 90))
        self.circle(cx + 38, cy + 14, 10, (255, 170, 90))

    def white_cloud(self, cx, cy, s=1.0):
        puffs = [(-52, 8, 42, 28), (0, -12, 54, 38), (54, 8, 44, 28),
                 (0, 14, 62, 26)]
        for dx, dy, rx, ry in puffs:
            self.ellipse(cx + dx * s, cy + dy * s, (rx + 5) * s,
                         (ry + 5) * s, INK)
        for dx, dy, rx, ry in puffs:
            self.ellipse(cx + dx * s, cy + dy * s, rx * s, ry * s,
                          CLOUD_WHITE)

    def storm_cloud(self):
        puffs = [(330, 196, 128, 82), (452, 138, 152, 104),
                 (596, 122, 158, 108), (722, 172, 132, 88),
                 (528, 208, 236, 74)]
        for cx, cy, rx, ry in puffs:
            self.ellipse(cx, cy, rx + 7, ry + 7, INK)
        for cx, cy, rx, ry in puffs:
            self.ellipse(cx, cy, rx, ry, STORM)
        # shading: darker belly, lighter crown
        self.ellipse(528, 226, 216, 54, STORM_DARK)
        self.ellipse(470, 96, 120, 42, STORM_LIGHT)
        self.ellipse(640, 104, 96, 36, STORM_LIGHT)
        # the smug face: eyes cast down at the laundry, sly grin.
        # It has been waiting for this exact second.
        for ex in (462, 566):
            self.outlined_ellipse(ex, 168, 34, 40, CLOUD_WHITE, 5)
            self.circle(ex, 190, 15, INK)          # pupil looking down
            self.circle(ex + 5, 184, 5, CLOUD_WHITE)
        self.line(420, 112, 498, 128, INK, 11)     # raised brows
        self.line(610, 112, 532, 128, INK, 11)
        self.arc(514, 196, 62, 40, 20, 150, (205, 220, 240), 11)  # grin
        self.line(566, 224, 592, 206, (205, 220, 240), 10)  # grin hook
        self.circle(392, 216, 17, (96, 110, 142))  # cheeks
        self.circle(640, 216, 17, (96, 110, 142))

    def raindrop(self, cx, cy, s=1.0):
        pts = [(cx, cy - 34 * s), (cx + 17 * s, cy + 8 * s),
               (cx + 12 * s, cy + 24 * s), (cx - 12 * s, cy + 24 * s),
               (cx - 17 * s, cy + 8 * s)]
        self.outlined_polygon(pts, RAIN, 4)
        self.circle(cx, cy + 10 * s, 15 * s, RAIN)
        self.ellipse(cx - 6 * s, cy + 8 * s, 5 * s, 9 * s, RAIN_LIGHT)

    def splash(self, cx, cy, s=1.0):
        for ang in (-160, -115, -70, -25, 180, 0):
            a = math.radians(ang)
            self.line(cx, cy, cx + 30 * s * math.cos(a),
                      cy + 22 * s * math.sin(a), RAIN, 7)
            self.circle(cx + 38 * s * math.cos(a),
                        cy + 28 * s * math.sin(a), 6 * s, RAIN_LIGHT)
        self.ellipse(cx, cy, 16 * s, 7 * s, RAIN_LIGHT)

    def clothespin(self, cx, cy):
        self.rect(cx - 7, cy - 20, cx + 7, cy + 16, YELLOW)
        self.line(cx - 7, cy - 20, cx - 7, cy + 16, INK, 4)
        self.line(cx + 7, cy - 20, cx + 7, cy + 16, INK, 4)
        self.line(cx - 7, cy - 20, cx + 7, cy - 20, INK, 4)
        self.line(cx, cy - 20, cx, cy + 4, INK, 4)


def line_y(x):
    """Height of the sagging clothesline at x (poles at 168 and 856)."""
    t = (x - 168) / (856 - 168)
    return 398 + 58 * 4 * t * (1 - t)


def draw_laundry(c):
    # poles
    for px in (168, 856):
        c.rect(px - 13, 372, px + 13, 900, POLE)
        c.line(px - 13, 372, px - 13, 900, INK, 6)
        c.line(px + 13, 372, px + 13, 900, INK, 6)
        c.line(px - 46, 408, px + 46, 408, POLE, 16)
        c.line(px - 46, 408, px + 46, 408, INK, 4)
        c.circle(px, 366, 17, POLE)
        c.circle(px, 366, 17, INK, alpha=0.0)
        c.arc(px, 366, 17, 17, 0, 360, INK, 5)
    # the sagging line itself
    pts = [(168 + i * 86, line_y(168 + i * 86)) for i in range(9)]
    c.curve(pts, INK, 6)

    # --- red t-shirt ---------------------------------------------------
    x0, x1 = 206, 348
    top = line_y((x0 + x1) / 2) - 6
    shirt = [(x0 + 34, top), (x0, top + 52), (x0 + 30, top + 86),
             (x0 + 34, top + 196), (x1 - 34, top + 196),
             (x1 - 30, top + 86), (x1, top + 52), (x1 - 34, top)]
    c.outlined_polygon(shirt, RED, 7)
    c.arc((x0 + x1) / 2, top + 2, 30, 20, 0, 180, INK, 6)
    c.circle((x0 + x1) / 2, top + 118, 30, YELLOW)      # sun print
    c.arc((x0 + x1) / 2, top + 112, 15, 11, 15, 165, INK, 5)
    c.circle((x0 + x1) / 2 - 11, top + 110, 4, INK)
    c.circle((x0 + x1) / 2 + 11, top + 110, 4, INK)

    # --- white sheet with blue stripes --------------------------------
    x0, x1 = 362, 512
    top = line_y((x0 + x1) / 2) - 6
    sheet = [(x0, top), (x1, top), (x1 - 8, top + 216),
             (x0 + 26, top + 196), (x0 + 6, top + 222)]
    c.outlined_polygon(sheet, WHITE_CLOTH, 7)
    for i, dy in enumerate((52, 96, 140, 184)):
        c.line(x0 + 8, top + dy, x1 - 10, top + dy - 6, BLUE, 13)
    c.ellipse(452, top + 30, 44, 26, (70, 90, 130), alpha=0.45)  # wet

    # --- yellow dress --------------------------------------------------
    x0, x1 = 526, 636
    top = line_y((x0 + x1) / 2) - 6
    dress = [(x0 + 30, top), (x1 - 30, top), (x1 - 38, top + 84),
             (x1, top + 208), (x0, top + 208), (x0 + 38, top + 84)]
    c.outlined_polygon(dress, YELLOW, 7)
    c.line(x0 + 34, top + 84, x1 - 34, top + 84, ORANGE, 14)
    for dx, dy in ((34, 140), (66, 168), (24, 184), (82, 128)):
        c.circle(x0 + dx, top + dy, 9, PINK)
    c.ellipse(566, top + 34, 34, 24, (160, 110, 20), alpha=0.45)  # wet

    # --- blue trousers -------------------------------------------------
    x0, x1 = 652, 762
    top = line_y((x0 + x1) / 2) - 6
    pants = [(x0, top), (x1, top), (x1 - 6, top + 212),
             (x1 - 46, top + 212), ((x0 + x1) / 2, top + 96),
             (x0 + 46, top + 212), (x0 + 6, top + 212)]
    c.outlined_polygon(pants, BLUE, 7)
    c.rect(x0 + 2, top + 2, x1 - 2, top + 30, (40, 80, 175))
    c.line(x0 + 4, top + 32, x1 - 4, top + 32, INK, 5)
    c.ellipse(742, top + 44, 26, 34, (24, 48, 110), alpha=0.5)    # wet

    # --- polka-dot underpants + socks ---------------------------------
    x0, x1 = 778, 850
    top = line_y((x0 + x1) / 2) - 4
    briefs = [(x0, top), (x1, top), (x1 - 4, top + 62),
              ((x0 + x1) / 2 + 8, top + 44), ((x0 + x1) / 2 - 8, top + 44),
              (x0 + 4, top + 62)]
    c.outlined_polygon(briefs, PINK, 6)
    for dx, dy in ((16, 20), (38, 32), (58, 18)):
        c.circle(x0 + dx, top + dy, 7, WHITE_CLOTH)
    for sx, col in ((792, TEAL_CLOTH), (824, ORANGE)):
        sock = [(sx, top + 84), (sx + 24, top + 84), (sx + 24, top + 128),
                (sx + 40, top + 142), (sx + 34, top + 162),
                (sx, top + 150)]
        c.outlined_polygon(sock, col, 6)
        c.line(sx + 2, top + 98, sx + 22, top + 98, WHITE_CLOTH, 8)

    # clothespins along the line
    for px in (240, 314, 384, 492, 556, 608, 672, 742, 790, 840):
        c.clothespin(px, line_y(px) - 4)


def draw_owner(c):
    """Foreground owner: empty basket, last pin in hand, face to the sky."""
    cx = 512
    # legs
    c.outlined_polygon([(cx - 62, 900), (cx - 8, 900), (cx - 14, 1024),
                        (cx - 70, 1024)], PANTS_OWNER, 7)
    c.outlined_polygon([(cx + 8, 900), (cx + 62, 900), (cx + 72, 1024),
                        (cx + 16, 1024)], PANTS_OWNER, 7)
    # torso (teal shirt), slight lean back
    torso = [(cx - 86, 756), (cx + 86, 756), (cx + 70, 916),
             (cx - 70, 916)]
    c.outlined_polygon(torso, SHIRT_OWNER, 8)
    c.ellipse(cx + 30, 800, 30, 22, (10, 110, 108), alpha=0.55)  # wet spot
    # left arm down to the empty basket
    c.line(cx - 78, 776, cx - 168, 868, SKIN, 40)
    c.line(cx - 78, 776, cx - 128, 826, SHIRT_OWNER, 52)
    c.circle(cx - 172, 872, 24, SKIN)
    c.arc(cx - 172, 872, 24, 24, 0, 360, INK, 5)
    # right arm still raised, holding the very last clothespin
    c.line(cx + 78, 776, cx + 176, 640, SKIN, 40)
    c.line(cx + 78, 776, cx + 128, 712, SHIRT_OWNER, 52)
    c.circle(cx + 182, 632, 25, SKIN)
    c.arc(cx + 182, 632, 25, 25, 0, 360, INK, 5)
    c.clothespin(cx + 196, 598)
    # neck + big head tilted up
    c.rect(cx - 26, 716, cx + 26, 772, SKIN_SHADE)
    hx, hy = cx, 640
    c.outlined_ellipse(hx, hy, 96, 102, SKIN, 8)
    # ears
    c.outlined_ellipse(hx - 96, hy + 16, 18, 24, SKIN, 6)
    c.outlined_ellipse(hx + 96, hy + 16, 18, 24, SKIN, 6)
    # hair cap, already getting wet
    c.ellipse(hx, hy - 62, 98, 58, HAIR)
    c.ellipse(hx, hy - 40, 96, 52, SKIN)
    c.ellipse(hx - 52, hy - 78, 46, 34, HAIR)
    c.ellipse(hx + 40, hy - 86, 52, 36, HAIR)
    c.ellipse(hx, hy - 92, 44, 30, (52, 34, 24))
    # eyes staring straight up at the cloud
    for ex in (hx - 38, hx + 38):
        c.outlined_ellipse(ex, hy - 6, 24, 30, CLOUD_WHITE, 5)
        c.circle(ex, hy - 26, 11, INK)
        c.circle(ex + 4, hy - 30, 4, CLOUD_WHITE)
    # brows shot up in disbelief
    c.arc(hx - 38, hy - 44, 26, 14, 190, 340, INK, 8)
    c.arc(hx + 38, hy - 44, 26, 14, 200, 350, INK, 8)
    # nose + open "oh no" mouth
    c.line(hx + 2, hy + 8, hx - 8, hy + 34, SKIN_SHADE, 9)
    c.outlined_ellipse(hx, hy + 68, 26, 32, (120, 40, 48), 6)
    c.ellipse(hx, hy + 84, 16, 13, PINK)
    # cheeks
    c.circle(hx - 64, hy + 42, 15, (248, 160, 130))
    c.circle(hx + 64, hy + 42, 15, (248, 160, 130))
    # the first drop lands square on the forehead
    c.splash(hx + 18, hy - 96, 1.15)
    c.raindrop(hx - 66, hy - 128, 0.9)
    # a drip running down the face
    c.line(hx + 58, hy - 40, hx + 58, hy + 26, RAIN, 8)
    c.circle(hx + 58, hy + 34, 9, RAIN)

    # empty laundry basket at the left hip -- job done, nothing left
    bx, by = cx - 316, 846
    basket = [(bx, by), (bx + 196, by), (bx + 172, by + 118),
              (bx + 24, by + 118)]
    c.outlined_polygon(basket, BASKET, 7)
    c.ellipse(bx + 98, by, 98, 22, (120, 78, 40))
    c.arc(bx + 98, by, 98, 22, 0, 180, INK, 6)
    c.ellipse(bx + 98, by - 2, 80, 15, (88, 56, 28))   # hollow, empty
    for i in range(5):
        x = bx + 30 + i * 34
        c.line(x, by + 26, x - 6, by + 104, BASKET_DARK, 9)
    c.line(bx + 14, by + 62, bx + 182, by + 62, BASKET_DARK, 9)


def draw_cat(c):
    """The cat has seen this film before and is leaving."""
    bx, by = 742, 936
    # tail straight up, puffed
    c.curve([(bx - 74, by - 26), (bx - 116, by - 84), (bx - 104, by - 150)],
            CAT, 26)
    c.curve([(bx - 74, by - 26), (bx - 116, by - 84), (bx - 104, by - 150)],
            INK, 4)
    # body stretched in a sprint
    c.outlined_ellipse(bx, by, 92, 46, CAT, 7)
    for dx in (-46, -12, 24):
        c.arc(bx + dx, by - 18, 14, 26, 300, 80, CAT_DARK, 9)
    # legs mid-gallop
    c.line(bx + 58, by + 30, bx + 112, by + 62, CAT, 24)
    c.line(bx + 40, by + 36, bx + 74, by + 76, CAT, 24)
    c.line(bx - 58, by + 30, bx - 118, by + 58, CAT, 24)
    c.line(bx - 40, by + 36, bx - 82, by + 78, CAT, 24)
    # head, ears flat, eyes wide
    hx, hy = bx + 104, by - 34
    c.polygon([(hx - 34, hy - 26), (hx - 52, hy - 66), (hx - 6, hy - 44)],
              CAT)
    c.polygon([(hx + 8, hy - 44), (hx + 34, hy - 70), (hx + 40, hy - 28)],
              CAT)
    c.outlined_ellipse(hx, hy, 46, 42, CAT, 7)
    c.circle(hx + 16, hy - 8, 13, CLOUD_WHITE)
    c.circle(hx + 20, hy - 10, 6, INK)
    c.circle(hx - 16, hy - 8, 11, CLOUD_WHITE)
    c.circle(hx - 13, hy - 10, 5, INK)
    c.polygon([(hx + 34, hy + 8), (hx + 48, hy + 8), (hx + 41, hy + 18)],
              PINK)
    c.arc(hx + 30, hy + 22, 14, 9, 10, 160, INK, 5)
    for dy in (-4, 6):
        c.line(hx + 40, hy + dy, hx + 78, hy + dy - 6, INK, 4)
    # motion lines
    for dy in (-52, -14, 26):
        c.line(bx - 150, by + dy, bx - 104, by + dy, INK, 7)


def draw_scene(c):
    c.sky()
    c.sun(128, 132)
    c.white_cloud(884, 116, 0.85)
    c.white_cloud(118, 330, 0.7)

    # ground: sunny grass, with the cloud's shadow only over the laundry
    c.rect(0, 856, SIZE, SIZE, GRASS)
    c.line(0, 856, SIZE, 856, INK, 6)
    for gx in range(30, SIZE, 64):
        c.line(gx, 900 + (gx * 7) % 90, gx - 8, 876 + (gx * 7) % 90,
               GRASS_DARK, 7)
        c.line(gx + 14, 904 + (gx * 7) % 90, gx + 24, 880 + (gx * 7) % 90,
               GRASS_DARK, 7)
    c.ellipse(524, 946, 330, 62, (40, 90, 60), alpha=0.35)   # cloud shadow
    # first puddles, only under the line
    for px, py, rx in ((330, 918, 84), (560, 952, 104), (742, 916, 72)):
        c.ellipse(px, py, rx, 20, RAIN_LIGHT)
        c.arc(px, py, rx * 0.55, 11, 0, 360, RAIN, 5)
        c.arc(px, py, rx * 0.28, 6, 0, 360, RAIN, 4)
    # flowers in the sunny corners
    for fx, fy, col in ((70, 922, PINK), (128, 968, YELLOW),
                        (916, 930, PINK), (962, 976, RED), (884, 982, YELLOW)):
        for k in range(5):
            a = math.radians(k * 72)
            c.circle(fx + 13 * math.cos(a), fy + 13 * math.sin(a), 10, col)
        c.circle(fx, fy, 8, YELLOW if col != YELLOW else ORANGE)

    # folded umbrella leaning on the right pole: so near, so useless
    c.line(958, 900, 908, 690, INK, 9)
    umb = [(908, 668), (940, 806), (922, 820), (894, 712), (884, 806),
           (868, 792)]
    c.outlined_polygon(umb, RED, 6)
    c.arc(958, 900, 20, 16, 0, 200, INK, 8)

    draw_laundry(c)
    draw_cat(c)
    draw_owner(c)

    # the rain: only under the one cloud, nowhere else in the sky
    drops = [(300, 330, 1.0), (392, 300, 0.85), (470, 344, 1.1),
             (556, 306, 0.9), (640, 340, 1.05), (724, 312, 0.85),
             (792, 356, 0.95), (348, 452, 0.8), (676, 468, 0.85),
             (250, 420, 0.75), (606, 428, 0.8), (428, 486, 0.75)]
    for dx, dy, s in drops:
        c.raindrop(dx, dy, s)
    # splashes where the first drops have already landed
    c.splash(452, 486, 1.0)    # on the sheet
    c.splash(572, 500, 0.9)    # on the dress
    c.splash(742, 500, 0.9)    # on the trousers
    c.splash(278, 512, 0.85)   # on the red shirt
    c.splash(640, 946, 0.8)    # in the puddle

    c.storm_cloud()


def downsample(fb):
    """Box-downsample the supersampled framebuffer to SIZE x SIZE."""
    out = bytearray(SIZE * SIZE * 3)
    for y in range(SIZE):
        row0 = (2 * y) * W * 3
        row1 = (2 * y + 1) * W * 3
        orow = y * SIZE * 3
        for x in range(SIZE):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            o = orow + 3 * x
            out[o] = (fb[i0] + fb[i0 + 3] + fb[i1] + fb[i1 + 3]) >> 2
            out[o + 1] = (fb[i0 + 1] + fb[i0 + 4] + fb[i1 + 1] +
                          fb[i1 + 4]) >> 2
            out[o + 2] = (fb[i0 + 2] + fb[i0 + 5] + fb[i1 + 2] +
                          fb[i1 + 5]) >> 2
    return out


def encode_png(rgb):
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    canvas = Canvas()
    draw_scene(canvas)
    png = encode_png(downsample(canvas.fb))
    out = os.environ.get("ENTRY_OUTPUT", "/output/entry.png")
    try:
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        with open(out, "wb") as fh:
            fh.write(png)
    except OSError:
        with open("entry.png", "wb") as fh:
            fh.write(png)


if __name__ == "__main__":
    main()
