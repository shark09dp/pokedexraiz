"""Enfeites desenhados das páginas de álbum temáticas (formatura, casamento, aniversário...).

Tudo é desenhado com formas simples do Pillow, em posições sorteadas com semente fixa e medidas em mm:
a prévia e o PDF saem iguais em qualquer resolução.
"""

from __future__ import annotations

import math
import random
from typing import Literal

from PIL import Image, ImageDraw

Ornament = Literal["none", "confetti", "balloons", "hearts", "rings", "cap", "stars", "snow", "bunting", "paws", "flowers", "eggs"]
# espalhados pelo fundo; os outros são ícones ao lado do título ou faixas no alto
SCATTERED = {"confetti": 70, "hearts": 34, "stars": 40, "snow": 36, "paws": 22, "flowers": 26, "eggs": 20}
SIZES_MM = {"confetti": (3, 6), "hearts": (5, 10), "stars": (4, 8), "snow": (5, 9), "paws": (6, 10), "flowers": (6, 11), "eggs": (6, 11)}


def _heart(cx: float, cy: float, s: float) -> list[tuple[float, float]]:
    pts = []
    for i in range(40):
        t = 2 * math.pi * i / 40
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x / 32 * s, cy + y / 32 * s))
    return pts


def _star(cx: float, cy: float, s: float, rot: float = 0) -> list[tuple[float, float]]:
    pts = []
    for k in range(10):
        r = s / 2 if k % 2 == 0 else s / 5
        a = math.radians(-90 + k * 36) + rot
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _rotated_rect(cx: float, cy: float, w: float, h: float, a: float) -> list[tuple[float, float]]:
    c, s = math.cos(a), math.sin(a)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]


def _draw_one(d: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, s: float, color: str, rng: random.Random, px: float) -> None:
    """Um enfeite de tamanho `s` (pixels) centrado em (cx, cy). `px` = pixels por mm, para traços."""
    line = max(1, round(0.35 * px))
    if kind == "confetti":
        if rng.random() < 0.6:
            d.polygon(_rotated_rect(cx, cy, s, s * 0.45, rng.uniform(0, math.pi)), fill=color)
        else:
            r = s * 0.3
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
    elif kind == "hearts":
        d.polygon(_heart(cx, cy, s), fill=color)
    elif kind == "stars":
        d.polygon(_star(cx, cy, s, rng.uniform(-0.3, 0.3)), fill=color)
    elif kind == "snow":
        r = s / 2
        for k in range(3):
            a = math.radians(k * 60 + 90)
            dx, dy = r * math.cos(a), r * math.sin(a)
            d.line((cx - dx, cy - dy, cx + dx, cy + dy), fill=color, width=line)
            for sign in (1, -1):  # galhinhos nas pontas
                bx, by = cx + sign * dx * 0.6, cy + sign * dy * 0.6
                for b in (0.6, -0.6):
                    ba = a + b
                    d.line((bx, by, bx + sign * r * 0.3 * math.cos(ba), by + sign * r * 0.3 * math.sin(ba)), fill=color, width=line)
    elif kind == "paws":
        r = s * 0.28
        d.ellipse((cx - r * 1.2, cy - r * 0.4, cx + r * 1.2, cy + r * 1.5), fill=color)
        for ox, oy in ((-1.25, -0.9), (-0.45, -1.55), (0.45, -1.55), (1.25, -0.9)):
            tr = r * 0.48
            tx, ty = cx + ox * r, cy + oy * r
            d.ellipse((tx - tr, ty - tr, tx + tr, ty + tr), fill=color)
    elif kind == "flowers":
        pr = s * 0.22
        for k in range(5):
            a = math.radians(k * 72 - 90)
            fx, fy = cx + pr * 1.1 * math.cos(a), cy + pr * 1.1 * math.sin(a)
            d.ellipse((fx - pr, fy - pr, fx + pr, fy + pr), fill=color)
        cr = pr * 0.75
        d.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill="#fde68a")
    elif kind == "eggs":
        w, h = s * 0.62, s * 0.85
        d.ellipse((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), fill=color)
        zig = [(cx - w / 2 + w * i / 6, cy + (h * 0.06 if i % 2 else -h * 0.06)) for i in range(7)]
        d.line(zig, fill="#ffffff", width=line, joint="curve")


def _cap(d: ImageDraw.ImageDraw, cx: float, cy: float, s: float, color: str, accent: str) -> None:
    """Capelo de formatura com borla."""
    d.polygon([(cx - s * 0.45, cy - s * 0.32), (cx + s * 0.55, cy - s * 0.32), (cx + s * 0.3, cy + s * 0.18), (cx - s * 0.3, cy + s * 0.18)],
              fill=color)
    d.polygon([(cx - s * 0.5, cy - s * 0.1), (cx, cy - s * 0.38), (cx + s * 0.5, cy - s * 0.1), (cx, cy + s * 0.12)], fill=color)
    d.line([(cx, cy - s * 0.13), (cx + s * 0.42, cy - s * 0.02), (cx + s * 0.42, cy + s * 0.3)], fill=accent, width=max(1, round(s * 0.04)))
    r = s * 0.06
    d.ellipse((cx + s * 0.42 - r, cy + s * 0.3 - r, cx + s * 0.42 + r, cy + s * 0.3 + r * 2), fill=accent)


def _rings(d: ImageDraw.ImageDraw, cx: float, cy: float, s: float, color: str) -> None:
    """Duas alianças entrelaçadas."""
    r, w = s * 0.3, max(1, round(s * 0.07))
    d.ellipse((cx - r * 1.55, cy - r, cx + r * 0.45, cy + r), outline=color, width=w)
    d.ellipse((cx - r * 0.45, cy - r, cx + r * 1.55, cy + r), outline=color, width=w)
    gem = s * 0.08
    d.polygon([(cx + r * 0.55, cy - r - gem * 1.8), (cx + r * 0.55 + gem, cy - r - gem * 0.8), (cx + r * 0.55, cy - r + gem * 0.2),
               (cx + r * 0.55 - gem, cy - r - gem * 0.8)], fill="#e0f2fe")


def _balloon(d: ImageDraw.ImageDraw, cx: float, cy: float, s: float, color: str, px: float) -> None:
    w, h = s * 0.62, s * 0.78
    d.line([(cx, cy + h / 2), (cx - s * 0.08, cy + h * 0.9), (cx + s * 0.06, cy + h * 1.3)], fill="#71717a", width=max(1, round(0.3 * px)))
    d.ellipse((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), fill=color)
    k = s * 0.06
    d.polygon([(cx, cy + h / 2 - k), (cx - k, cy + h / 2 + k), (cx + k, cy + h / 2 + k)], fill=color)
    hl = w * 0.12  # brilho
    d.ellipse((cx - w * 0.25 - hl, cy - h * 0.22 - hl * 1.5, cx - w * 0.25 + hl, cy - h * 0.22 + hl * 1.5), fill="#ffffff")


def _bunting(d: ImageDraw.ImageDraw, W: int, top: int, colors: list[str], px: float) -> None:
    """Bandeirinhas em duas guirlandas no alto da página."""
    flag_w, flag_h = 9 * px, 11 * px
    for start, end in ((0, W / 2), (W / 2, W)):
        sag = 10 * px
        pts = [(start + (end - start) * i / 40, top + sag * math.sin(math.pi * i / 40)) for i in range(41)]
        d.line(pts, fill="#78716c", width=max(1, round(0.4 * px)))
        n = max(3, int((end - start) // (flag_w * 1.25)))
        for k in range(n):
            t = (k + 0.5) / n
            x = start + (end - start) * t
            y = top + sag * math.sin(math.pi * t)
            d.polygon([(x - flag_w / 2, y), (x + flag_w / 2, y), (x, y + flag_h)], fill=colors[(k + (0 if start == 0 else 1)) % len(colors)])


def draw_ornaments(img: Image.Image, kind: str, colors: list[str], density: float, dpi: int,
                   title_band: tuple[int, int] | None, seed: str, photos: list[tuple[int, int, int, int]]) -> None:
    """Desenha os enfeites do tema sobre o fundo da página, só nas áreas que as fotos (`photos`) não cobrem."""
    if kind == "none" or not colors:
        return
    d = ImageDraw.Draw(img)
    W, H = img.size
    px = dpi / 25.4
    rng = random.Random(f"{seed}:{kind}")  # mesma semente: mesmos enfeites na prévia e no PDF
    if kind in SCATTERED:
        free = W * H - sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in photos)
        wanted = round(SCATTERED[kind] * density * max(0.0, free) / (px * px) / (200 * 287) * 4)  # 4×: a área livre é pequena
        placed = 0
        for _ in range(wanted * 30):
            if placed >= wanted:
                break
            x, y = rng.uniform(0, W), rng.uniform(0, H)
            size = rng.uniform(*SIZES_MM[kind]) * px
            m = size * 0.3  # pode encostar de leve na foto, mas não ficar atrás dela
            if any(x0 + m < x < x1 - m and y0 + m < y < y1 - m for x0, y0, x1, y1 in photos):
                continue
            if title_band and title_band[0] - size < y < title_band[1] + size and W * 0.2 < x < W * 0.8:
                continue  # deixa o título limpo
            _draw_one(d, kind, x, y, size, rng.choice(colors), rng, px)
            placed += 1
    elif kind in ("cap", "rings") and title_band:
        y = (title_band[0] + title_band[1]) / 2
        size = min(title_band[1] - title_band[0], 22 * px) * 0.9
        for x in (W * 0.13, W * 0.87):
            if kind == "cap":
                _cap(d, x, y, size, colors[0], colors[1 % len(colors)])
            else:
                _rings(d, x, y, size, colors[0])
    elif kind == "balloons":
        for x, y, s in ((0.1, 0.06, 26), (0.2, 0.04, 22), (0.03, 0.13, 20), (0.9, 0.06, 26), (0.8, 0.04, 22), (0.97, 0.13, 20)):
            _balloon(d, W * x, H * y, s * px * min(1.0, W / (200 * px)), rng.choice(colors), px)
    elif kind == "bunting":
        _bunting(d, W, round(1.5 * px), colors, px)
