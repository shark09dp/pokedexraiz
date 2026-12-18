"""Layout A4 (fonte única para preview e PDF) + geração de PDF com ReportLab."""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field
from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

log = logging.getLogger(__name__)

PAGE_W, PAGE_H = 210.0, 297.0
CARD_W, CARD_H = 63.0, 88.0
GRIDS: dict[str, tuple[int, int]] = {
    "2x2": (2, 2),
    "2x3": (2, 3),
    "2x4": (2, 4),
    "3x3": (3, 3),
    "3x4": (3, 4),
    "4x4": (4, 4),
}


class PrintConfig(BaseModel):
    grid: Literal["2x2", "2x3", "2x4", "3x3", "3x4", "4x4"] = "3x3"
    size_mode: Literal["real", "fit"] = "real"
    gap_mm: float = Field(3.0, ge=0, le=20)
    margin_mm: float = Field(5.0, ge=0, le=30)
    crop_marks: bool = True
    cut_lines: bool = False
    footer: bool = False
    footer_price: bool = True
    footer_set: bool = True


def compute_layout(cfg: PrintConfig) -> dict:
    cols, rows = GRIDS[cfg.grid]
    m, gap = cfg.margin_mm, cfg.gap_mm
    warnings: list[str] = []
    mode = cfg.size_mode
    w = h = 0.0
    if mode == "real":
        w, h = CARD_W, CARD_H
        max_gap_x = (PAGE_W - 2 * m - cols * w) / (cols - 1) if cols > 1 else gap
        max_gap_y = (PAGE_H - 2 * m - rows * h) / (rows - 1) if rows > 1 else gap
        if max_gap_x < 0 or max_gap_y < 0:
            warnings.append("Tamanho real 63×88 mm não cabe nesta grade; usando 'ajustar à folha'.")
            mode = "fit"
        elif gap > min(max_gap_x, max_gap_y):
            gap = max(0.0, round(min(max_gap_x, max_gap_y), 2))
            warnings.append(f"Espaçamento reduzido para {gap} mm para caber em tamanho real.")
    if mode == "fit":
        avail_w = (PAGE_W - 2 * m - (cols - 1) * gap) / cols
        avail_h = (PAGE_H - 2 * m - (rows - 1) * gap) / rows
        w = min(avail_w, avail_h * CARD_W / CARD_H)
        h = w * CARD_H / CARD_W
    grid_w = cols * w + (cols - 1) * gap
    grid_h = rows * h + (rows - 1) * gap
    ox, oy = (PAGE_W - grid_w) / 2, (PAGE_H - grid_h) / 2
    slots = [
        {"x": round(ox + c * (w + gap), 3), "y": round(oy + r * (h + gap), 3)}
        for r in range(rows)
        for c in range(cols)
    ]

    marks: list[dict[str, float]] = []
    if cfg.crop_marks:
        offset = 1.0
        len_x = min(5.0, ox - offset - 0.5)
        len_y = min(5.0, oy - offset - 0.5)
        xs = sorted({round(ox + c * (w + gap) + d, 3) for c in range(cols) for d in (0, w)})
        ys = sorted({round(oy + r * (h + gap) + d, 3) for r in range(rows) for d in (0, h)})
        if len_y > 1:
            for x in xs:
                marks.append({"x1": x, "y1": oy - offset - len_y, "x2": x, "y2": oy - offset})
                marks.append({"x1": x, "y1": oy + grid_h + offset, "x2": x, "y2": oy + grid_h + offset + len_y})
        if len_x > 1:
            for y in ys:
                marks.append({"x1": ox - offset - len_x, "y1": y, "x2": ox - offset, "y2": y})
                marks.append({"x1": ox + grid_w + offset, "y1": y, "x2": ox + grid_w + offset + len_x, "y2": y})
        if len_x <= 1 and len_y <= 1:
            warnings.append("Margem pequena demais para marcas de corte.")

    return {
        "page": {"width": PAGE_W, "height": PAGE_H},
        "card": {"width": round(w, 3), "height": round(h, 3)},
        "grid": {"cols": cols, "rows": rows, "x": round(ox, 3), "y": round(oy, 3), "width": round(grid_w, 3), "height": round(grid_h, 3)},
        "gap": gap,
        "size_mode": mode,
        "per_page": cols * rows,
        "slots": slots,
        "marks": marks,
        "warnings": warnings,
    }


@dataclass
class PrintCard:
    image: Path | None
    title: str
    subtitle: str
    price: str | None
    label: Any = None  # labels.Label: espaço vazio da Pokédex, desenhado como etiqueta


_FONT = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"


def _register_fonts() -> None:
    global _FONT, _FONT_BOLD
    if _FONT != "Helvetica":
        return
    for regular, bold in [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ]:
        if Path(regular).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("CardSans", regular))
            pdfmetrics.registerFont(TTFont("CardSans-Bold", bold))
            _FONT, _FONT_BOLD = "CardSans", "CardSans-Bold"
            return


def _fit_text(text: str, font: str, size: float, max_w: float) -> str:
    if pdfmetrics.stringWidth(text, font, size) <= max_w:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > max_w:
        text = text[:-1]
    return text + "…"


def render_pdf(cfg: PrintConfig, cards: list[PrintCard], title: str = "Pokédex TCG") -> bytes:
    _register_fonts()
    layout = compute_layout(cfg)
    cw, ch = layout["card"]["width"], layout["card"]["height"]
    per_page = layout["per_page"]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W * mm, PAGE_H * mm))
    c.setTitle(title)
    c.setAuthor("Pokédex TCG (local)")

    def Y(y_top: float, height: float = 0.0) -> float:  # topo (mm) -> coordenada PDF (pt)
        return (PAGE_H - y_top - height) * mm

    pages = [cards[i : i + per_page] for i in range(0, len(cards), per_page)] or [[]]
    for page_cards in pages:
        for slot, card in zip(layout["slots"], page_cards):
            x, y = slot["x"] * mm, Y(slot["y"], ch)
            w, h = cw * mm, ch * mm
            if card.label is not None:
                from .labels import draw_label  # labels importa este módulo

                draw_label(c, x, y, w, h, card.label)
            elif card.image and card.image.exists():
                c.drawImage(str(card.image), x, y, width=w, height=h, preserveAspectRatio=False)
            else:
                c.setFillColor(HexColor("#f4f4f5"))
                c.setStrokeColor(HexColor("#a1a1aa"))
                c.setLineWidth(0.6)
                c.roundRect(x, y, w, h, 3 * mm, stroke=1, fill=1)
                c.setFillColor(HexColor("#18181b"))
                size = max(7.0, min(13.0, cw / 5.2))
                c.setFont(_FONT_BOLD, size)
                c.drawCentredString(x + w / 2, y + h * 0.55, _fit_text(card.title, _FONT_BOLD, size, w - 6 * mm))
                c.setFont(_FONT, size * 0.7)
                c.setFillColor(HexColor("#52525b"))
                c.drawCentredString(x + w / 2, y + h * 0.55 - size * 1.3, _fit_text(card.subtitle, _FONT, size * 0.7, w - 6 * mm))
            if cfg.footer and card.label is None:
                band = min(5.0, ch * 0.08) * mm
                c.setFillColor(Color(1, 1, 1, alpha=0.88))
                c.rect(x, y, w, band, stroke=0, fill=1)
                fs = max(4.5, min(6.5, band / mm * 1.15))
                c.setFillColor(HexColor("#18181b"))
                right = card.price if (cfg.footer_price and card.price) else ""
                right_w = pdfmetrics.stringWidth(right, _FONT_BOLD, fs) if right else 0
                left = card.title + (f" · {card.subtitle}" if cfg.footer_set and card.subtitle else "")
                c.setFont(_FONT, fs)
                c.drawString(x + 1.2 * mm, y + band / 2 - fs * 0.35, _fit_text(left, _FONT, fs, w - right_w - 3.5 * mm))
                if right:
                    c.setFont(_FONT_BOLD, fs)
                    c.drawRightString(x + w - 1.2 * mm, y + band / 2 - fs * 0.35, right)
            if cfg.cut_lines:
                c.setStrokeColor(HexColor("#a1a1aa"))
                c.setLineWidth(0.25)
                c.setDash(2, 2)
                c.rect(x, y, w, h, stroke=1, fill=0)
                c.setDash()
        if layout["marks"]:
            c.setStrokeColor(HexColor("#000000"))
            c.setLineWidth(0.3)
            for mk in layout["marks"]:
                c.line(mk["x1"] * mm, Y(mk["y1"]), mk["x2"] * mm, Y(mk["y2"]))
        c.setFillColor(white)
        c.showPage()
    c.save()
    return buf.getvalue()
