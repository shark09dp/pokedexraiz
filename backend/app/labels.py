"""Etiquetas da Pokédex em tamanho de carta (63x88 mm) para marcar no fichário o lugar das cartas que faltam."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib.colors import HexColor, white
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from . import printing
from .printing import PAGE_H, PAGE_W, PrintConfig, compute_layout

# tom de fundo por geração (claro, para a impressão não gastar tinta)
GEN_TINT = {
    1: "#fde2e2", 2: "#fdf0d5", 3: "#dcf5e3", 4: "#dce8fb", 5: "#ececec",
    6: "#e3f0fb", 7: "#fde9d6", 8: "#ece1f8", 9: "#f9dcef",
}


@dataclass
class Label:
    dex: int
    name: str | None
    generation: int
    region: str
    sprite: Path | None


def _sprite_reader(path: Path | None) -> ImageReader | None:
    """Recorta a margem transparente e amplia sem suavizar, para os pixels saírem nítidos no PDF."""
    if not path or not path.exists():
        return None
    with PILImage.open(path) as im:
        im = im.convert("RGBA")
        box = im.getchannel("A").getbbox()
        if box:
            im = im.crop(box)
        factor = max(1, 600 // max(im.size))
        im = im.resize((im.width * factor, im.height * factor), PILImage.NEAREST)
    return ImageReader(im)


def draw_label(c: canvas.Canvas, x: float, y: float, w: float, h: float, lb: Label) -> None:
    """Desenha uma etiqueta no retângulo (pontos do PDF); as medidas acompanham o tamanho da carta (63 mm = 1)."""
    font, bold = printing._FONT, printing._FONT_BOLD
    k = w / (63 * mm)
    pad = 4 * mm * k
    c.setFillColor(HexColor(GEN_TINT.get(lb.generation, "#f4f4f5")))
    c.setStrokeColor(HexColor("#d4d4d8"))
    c.setLineWidth(0.5)
    c.roundRect(x, y, w, h, 3 * mm * k, stroke=1, fill=1)

    c.setFillColor(HexColor("#18181b"))
    c.setFont(bold, 20 * k)
    c.drawString(x + pad, y + h - pad - 16 * k, f"#{lb.dex:03d}")
    if lb.generation:
        c.setFont(font, 7 * k)
        c.setFillColor(HexColor("#52525b"))
        c.drawRightString(x + w - pad, y + h - pad - 7 * k, f"Geração {lb.generation}")
        c.drawRightString(x + w - pad, y + h - pad - 15 * k, lb.region)

    side = w - 2 * pad  # quadro branco do sprite
    px, py = x + pad, y + h - pad - 24 * k - side
    c.setFillColor(white)
    c.setStrokeColor(HexColor("#e4e4e7"))
    c.roundRect(px, py, side, side, 2.5 * mm * k, stroke=1, fill=1)
    reader = _sprite_reader(lb.sprite)
    inner = side - 6 * mm * k
    if reader:
        iw, ih = reader.getSize()
        scale = inner / max(iw, ih)
        dw, dh = iw * scale, ih * scale
        c.drawImage(reader, px + (side - dw) / 2, py + (side - dh) / 2, width=dw, height=dh, mask="auto")
    else:
        c.setFillColor(HexColor("#d4d4d8"))
        c.setFont(bold, 48 * k)
        c.drawCentredString(px + side / 2, py + side / 2 - 17 * k, "?")

    name = lb.name or "—"
    size = 15.0 * k
    while size > 8 * k and pdfmetrics.stringWidth(name, bold, size) > w - 2 * pad:
        size -= 0.5 * k
    c.setFillColor(HexColor("#18181b"))
    c.setFont(bold, size)
    c.drawCentredString(x + w / 2, y + (py - y) / 2 - size * 0.35, printing._fit_text(name, bold, size, w - 2 * pad))


def render_labels(labels: list[Label], crop_marks: bool = True, cut_lines: bool = False) -> bytes:
    printing._register_fonts()
    layout = compute_layout(PrintConfig(grid="3x3", size_mode="real", crop_marks=crop_marks, cut_lines=cut_lines))
    cw, ch = layout["card"]["width"], layout["card"]["height"]
    per_page = layout["per_page"]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W * mm, PAGE_H * mm))
    c.setTitle("Etiquetas da Pokédex")
    c.setAuthor("Pokédex TCG (local)")

    pages = [labels[i : i + per_page] for i in range(0, len(labels), per_page)] or [[]]
    for page in pages:
        for slot, lb in zip(layout["slots"], page):
            x, y = slot["x"] * mm, (PAGE_H - slot["y"] - ch) * mm
            w, h = cw * mm, ch * mm
            draw_label(c, x, y, w, h, lb)
            if cut_lines:
                c.setStrokeColor(HexColor("#a1a1aa"))
                c.setLineWidth(0.25)
                c.setDash(2, 2)
                c.rect(x, y, w, h, stroke=1, fill=0)
                c.setDash()
        if layout["marks"]:
            c.setStrokeColor(HexColor("#000000"))
            c.setLineWidth(0.3)
            for mk in layout["marks"]:
                c.line(mk["x1"] * mm, (PAGE_H - mk["y1"]) * mm, mk["x2"] * mm, (PAGE_H - mk["y2"]) * mm)
        c.showPage()
    c.save()
    return buf.getvalue()
