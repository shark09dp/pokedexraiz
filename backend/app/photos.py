"""Estúdio de fotos: estilos prontos, folha A4, efeitos (Pillow) e PDF (ReportLab).

Cada peça (ímã, Polaroid, adesivo...) é desenhada inteira como imagem, com moldura, efeito e legenda,
por `render_piece`. A prévia usa a mesma função em resolução baixa e o PDF em 300 dpi: o que aparece
na tela é o que sai na folha.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFont, ImageOps
from pydantic import BaseModel, Field
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

PAGE_W, PAGE_H = 210.0, 297.0
PDF_DPI = 300
FONTS = Path(__file__).parent / "fonts"
SANS_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"]

Filter = Literal["none", "vivid", "bw", "sepia", "vintage", "seventies", "lomo", "warm", "cool", "high_contrast"]
FILTER_LABEL: dict[str, str] = {
    "none": "Sem efeito", "vivid": "Cores vivas", "bw": "Preto e branco", "sepia": "Sépia", "vintage": "Vintage desbotado",
    "seventies": "Anos 70", "lomo": "Lomo", "warm": "Quente", "cool": "Fria", "high_contrast": "Alto contraste",
}
HEX = r"^#[0-9a-fA-F]{6}$"


class PhotoStyle(BaseModel):
    """Como cada peça é desenhada e distribuída na folha. Medidas em mm."""

    id: str = Field("custom", max_length=40)
    name: str = Field("Estilo", max_length=80)
    description: str = Field("", max_length=300)
    width_mm: float = Field(50, ge=10, le=200)
    height_mm: float = Field(50, ge=10, le=287)
    shape: Literal["rect", "rounded", "circle"] = "rect"
    corner_mm: float = Field(3, ge=0, le=20)
    frame_top: float = Field(0, ge=0, le=80)
    frame_right: float = Field(0, ge=0, le=80)
    frame_bottom: float = Field(0, ge=0, le=80)
    frame_left: float = Field(0, ge=0, le=80)
    frame_color: str = Field("#ffffff", pattern=HEX)
    fit: Literal["cover", "contain"] = "cover"
    filter: Filter = "none"
    grain: float = Field(0, ge=0, le=1)
    vignette: float = Field(0, ge=0, le=1)
    caption: Literal["none", "text", "filename"] = "none"
    caption_font: Literal["hand", "sans"] = "sans"
    caption_size_mm: float = Field(4, ge=1.5, le=15)
    caption_color: str = Field("#27272a", pattern=HEX)
    photos_per_piece: int = Field(1, ge=1, le=6)  # cabine de fotos: várias fotos na mesma tira
    cell_gap_mm: float = Field(3, ge=0, le=20)
    gap_mm: float = Field(3, ge=0, le=20)
    margin_mm: float = Field(5, ge=0, le=30)
    cut: Literal["marks", "lines", "none"] = "marks"
    rotate_to_fit: bool = True


class PhotoItem(BaseModel):
    """Uma foto escolhida e seus ajustes."""

    photo_id: str = Field(min_length=1, max_length=40)
    copies: int = Field(1, ge=1, le=100)
    rotate: Literal[0, 90, 180, 270] = 0
    zoom: float = Field(1, ge=1, le=4)
    offset_x: float = Field(0, ge=-1, le=1)  # -1 = encosta à esquerda, 1 = à direita
    offset_y: float = Field(0, ge=-1, le=1)
    caption: str = Field("", max_length=120)


def _style(sid: str, name: str, description: str, **kw) -> PhotoStyle:
    return PhotoStyle(id=sid, name=name, description=description, **kw)


STYLES: list[PhotoStyle] = [
    _style("ima-quadrado", "Ímã de geladeira quadrado", "5×5 cm, cores vivas e cantos arredondados; cortes em linha reta compartilhada.",
           width_mm=50, height_mm=50, shape="rounded", corner_mm=3, filter="vivid", gap_mm=0, cut="marks"),
    _style("ima-retangular", "Ímã de geladeira retangular", "5×7 cm, cores vivas; gira sozinho para retrato ou paisagem.",
           width_mm=50, height_mm=70, shape="rounded", corner_mm=3, filter="vivid", gap_mm=0, cut="marks"),
    _style("polaroid", "Polaroid", "Foto quadrada de 79 mm com a borda de baixo larga e legenda manuscrita.",
           width_mm=88, height_mm=107, frame_top=4.5, frame_right=4.5, frame_bottom=23.5, frame_left=4.5, frame_color="#fbfaf7",
           caption="text", caption_font="hand", caption_size_mm=8, gap_mm=4, cut="lines"),
    _style("instax", "Instax Mini", "Foto de 46×62 mm em moldura branca fina, com legenda.",
           width_mm=54, height_mm=86, frame_top=7, frame_right=4, frame_bottom=17, frame_left=4, frame_color="#fbfaf7",
           caption="text", caption_font="hand", caption_size_mm=6, gap_mm=3, cut="lines"),
    _style("retro", "Retrô anos 70", "Sépia desbotado e quente, granulado, vinheta e cantos arredondados.",
           width_mm=89, height_mm=89, shape="rounded", corner_mm=4, frame_top=4, frame_right=4, frame_bottom=4, frame_left=4,
           frame_color="#f3ecdc", filter="vintage", grain=0.2, vignette=0.3, gap_mm=3, cut="lines"),
    _style("pb-classico", "Preto e branco clássico", "P&B com alto contraste e borda branca.",
           width_mm=89, height_mm=89, frame_top=4, frame_right=4, frame_bottom=4, frame_left=4, filter="bw", gap_mm=3, cut="marks"),
    _style("lomo", "Lomo", "Vinheta forte e saturação alta, quadrado de 64 mm.",
           width_mm=64, height_mm=64, filter="lomo", vignette=0.55, gap_mm=3, cut="marks"),
    _style("foto-10x15", "Foto 10×15", "Tamanho de revelação, sem efeito.", width_mm=100, height_mm=150, gap_mm=0, cut="marks"),
    _style("foto-3x4", "Foto 3×4 (documento)", "30×40 mm com marcas de corte.", width_mm=30, height_mm=40, gap_mm=2, cut="marks"),
    _style("carta-tcg", "Carta TCG", "63×88 mm com cantos de carta: artes próprias e proxies.",
           width_mm=63, height_mm=88, shape="rounded", corner_mm=3, gap_mm=3, cut="marks", rotate_to_fit=False),
    _style("adesivo-redondo", "Adesivo redondo", "Círculo de 5 cm com borda branca de 2 mm.",
           width_mm=50, height_mm=50, shape="circle", frame_top=2, frame_right=2, frame_bottom=2, frame_left=2,
           filter="vivid", gap_mm=4, cut="lines"),
    _style("cabine", "Cabine de fotos", "Tira de 50×140 mm com 4 fotos seguidas.",
           width_mm=50, height_mm=140, frame_top=3, frame_right=3, frame_bottom=12, frame_left=3, photos_per_piece=4, cell_gap_mm=3,
           filter="bw", caption="text", caption_size_mm=4, gap_mm=3, cut="lines", rotate_to_fit=False),
    _style("postal", "Cartão-postal", "100×140 mm com área de legenda.",
           width_mm=100, height_mm=140, frame_top=4, frame_right=4, frame_bottom=20, frame_left=4,
           caption="text", caption_font="hand", caption_size_mm=8, gap_mm=0, cut="marks", rotate_to_fit=False),
    _style("marcador", "Marcador de página", "45×140 mm: foto em cima e faixa de texto embaixo.",
           width_mm=45, height_mm=140, frame_top=3, frame_right=3, frame_bottom=40, frame_left=3,
           caption="text", caption_font="hand", caption_size_mm=7, gap_mm=3, cut="lines", rotate_to_fit=False),
    _style("contato", "Folha de contato", "Miniaturas com o nome do arquivo, para revisar a pasta.",
           width_mm=37, height_mm=38, frame_top=1, frame_right=1, frame_bottom=5, frame_left=1, fit="contain",
           caption="filename", caption_size_mm=2.4, gap_mm=3, cut="none", rotate_to_fit=False),
]
STYLES_BY_ID = {s.id: s for s in STYLES}


# ---------- folha ----------


def _fit_count(w: float, h: float, style: PhotoStyle) -> tuple[int, int]:
    avail_w, avail_h = PAGE_W - 2 * style.margin_mm, PAGE_H - 2 * style.margin_mm
    cols = int((avail_w + style.gap_mm + 1e-6) // (w + style.gap_mm))
    rows = int((avail_h + style.gap_mm + 1e-6) // (h + style.gap_mm))
    return max(cols, 0), max(rows, 0)


def compute_photo_layout(style: PhotoStyle) -> dict:
    """Quantas peças cabem na folha (girando 90° quando couber mais) e onde fica cada uma."""
    w, h = style.width_mm, style.height_mm
    cols, rows = _fit_count(w, h, style)
    rotated = False
    if style.rotate_to_fit and w != h:
        rc, rr = _fit_count(h, w, style)
        if rc * rr > cols * rows:
            cols, rows, rotated, w, h = rc, rr, True, h, w
    warnings: list[str] = []
    if cols * rows == 0:
        warnings.append("Esta peça não cabe na folha com essa margem. Diminua o tamanho ou a margem.")
    gap = style.gap_mm
    grid_w, grid_h = cols * w + max(cols - 1, 0) * gap, rows * h + max(rows - 1, 0) * gap
    ox, oy = (PAGE_W - grid_w) / 2, (PAGE_H - grid_h) / 2
    slots = [{"x": round(ox + c * (w + gap), 3), "y": round(oy + r * (h + gap), 3)} for r in range(rows) for c in range(cols)]
    marks: list[dict[str, float]] = []
    if style.cut == "marks" and slots:
        offset = 1.0
        len_x, len_y = min(5.0, ox - offset - 0.5), min(5.0, oy - offset - 0.5)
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
        "piece": {"width": round(w, 3), "height": round(h, 3)},
        "rotated": rotated,
        "per_page": cols * rows,
        "cols": cols,
        "rows": rows,
        "slots": slots,
        "marks": marks,
        "warnings": warnings,
    }


def pieces_of(style: PhotoStyle, items: list[PhotoItem]) -> list[list[PhotoItem]]:
    """Cópias em sequência; na cabine de fotos, cada peça leva `photos_per_piece` fotos seguidas."""
    flat = [it for it in items for _ in range(it.copies)]
    n = style.photos_per_piece
    return [flat[i : i + n] for i in range(0, len(flat), n)]


# ---------- efeitos ----------


def _tint(img: Image.Image, r: float, g: float, b: float) -> Image.Image:
    cr, cg, cb = img.split()
    return Image.merge("RGB", (cr.point(lambda v: min(255, int(v * r))), cg.point(lambda v: min(255, int(v * g))),
                               cb.point(lambda v: min(255, int(v * b)))))


def apply_filter(img: Image.Image, name: str) -> Image.Image:
    if name == "vivid":
        return ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.25)).enhance(1.08)
    if name == "bw":
        return ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=1).convert("RGB")
    if name == "high_contrast":
        return ImageEnhance.Sharpness(ImageEnhance.Contrast(img).enhance(1.5)).enhance(1.3)
    if name == "sepia":
        return ImageOps.colorize(ImageOps.grayscale(img), black="#2b1d0e", white="#f5e9cf", mid="#a37f55")
    if name == "vintage":
        sep = ImageOps.colorize(ImageOps.grayscale(img), black="#2b1d0e", white="#f5e9cf", mid="#a37f55")
        mixed = Image.blend(ImageEnhance.Color(img).enhance(0.6), sep, 0.55)
        faded = mixed.point(lambda v: int(28 + v * 0.82))  # pretos levantados
        return ImageEnhance.Contrast(_tint(faded, 1.04, 1.0, 0.9)).enhance(0.9)
    if name == "seventies":
        warm = _tint(ImageEnhance.Color(img).enhance(1.1), 1.08, 1.0, 0.82)
        return ImageEnhance.Contrast(warm.point(lambda v: int(18 + v * 0.88))).enhance(0.92)
    if name == "lomo":
        return ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.4)).enhance(1.25)
    if name == "warm":
        return _tint(img, 1.06, 1.0, 0.9)
    if name == "cool":
        return _tint(img, 0.92, 1.0, 1.07)
    return img


def apply_vignette(img: Image.Image, strength: float) -> Image.Image:
    if strength <= 0:
        return img
    grad = Image.radial_gradient("L").resize(img.size)  # 0 no centro, 255 nas bordas
    mask = grad.point(lambda v: min(255, int(max(0, v - 70) * strength * 1.9)))
    return Image.composite(Image.new("RGB", img.size, (0, 0, 0)), img, mask)


def apply_grain(img: Image.Image, strength: float) -> Image.Image:
    if strength <= 0:
        return img
    noise = Image.effect_noise(img.size, 40 * strength).convert("RGB")
    return ImageChops.add(img, noise, scale=1.0, offset=-128)


# ---------- peça ----------


def _px(value_mm: float, dpi: int) -> int:
    return max(1, round(value_mm / 25.4 * dpi))


def _font(style: PhotoStyle, size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    paths = [str(FONTS / "Caveat.ttf")] if style.caption_font == "hand" else SANS_FONTS
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size_px)
    return ImageFont.load_default(size_px)


def _place(src: Image.Image, item: PhotoItem, size: tuple[int, int], fit: str, bg: str) -> Image.Image:
    """Recorta/encaixa a foto na célula respeitando zoom, deslocamento e giro."""
    if item.rotate:
        src = src.rotate(-item.rotate, expand=True)
    cw, ch = size
    iw, ih = src.size
    base = max(cw / iw, ch / ih) if fit == "cover" else min(cw / iw, ch / ih)
    scale = base * item.zoom
    nw, nh = iw * scale, ih * scale
    x = (cw - nw) / 2 - item.offset_x * max(0.0, (nw - cw) / 2)
    y = (ch - nh) / 2 - item.offset_y * max(0.0, (nh - ch) / 2)
    if nw >= cw and nh >= ch:  # cobre a célula: recorta direto da foto (rápido e sem perder resolução)
        box = (-x / scale, -y / scale, (cw - x) / scale, (ch - y) / scale)
        return src.resize((cw, ch), Image.Resampling.LANCZOS, box=box)
    cell = Image.new("RGB", size, bg)
    cell.paste(src.resize((max(1, round(nw)), max(1, round(nh))), Image.Resampling.LANCZOS), (round(x), round(y)))
    return cell


def _shape_mask(size: tuple[int, int], shape: str, radius: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    w, h = size
    if shape == "circle":
        d.ellipse((0, 0, w - 1, h - 1), fill=255)
    elif shape == "rounded" and radius > 0:
        d.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    else:
        mask.paste(255, (0, 0, w, h))
    return mask


def _draw_caption(piece: Image.Image, text: str, style: PhotoStyle, dpi: int, area: tuple[int, int, int, int]) -> None:
    if not text.strip():
        return
    x0, y0, x1, y1 = area
    draw = ImageDraw.Draw(piece)
    size = _px(style.caption_size_mm, dpi)
    if y1 - y0 < size:  # sem borda embaixo: faixa clara sobre a foto
        y0 = y1 - round(size * 1.5)
        draw.rectangle((x0, y0, x1, y1), fill=(255, 255, 255))
    max_w = (x1 - x0) * 0.92
    font = _font(style, size)
    text = text.strip()
    while size > 6 and draw.textlength(text, font=font) > max_w:
        size -= 1
        font = _font(style, size)
    while len(text) > 1 and draw.textlength(text, font=font) > max_w:
        text = text[:-2] + "…"
    draw.text(((x0 + x1) / 2, (y0 + y1) / 2), text, font=font, fill=style.caption_color, anchor="mm")


@dataclass
class Source:
    image: Image.Image
    name: str


def render_piece(style: PhotoStyle, cells: list[tuple[PhotoItem, Source]], dpi: int) -> Image.Image:
    """Uma peça inteira (moldura, fotos com efeito, legenda) como imagem RGB, no tamanho real em `dpi`."""
    W, H = _px(style.width_mm, dpi), _px(style.height_mm, dpi)
    piece = Image.new("RGB", (W, H), "white")
    radius = _px(style.corner_mm, dpi) if style.shape == "rounded" else 0
    piece.paste(Image.new("RGB", (W, H), style.frame_color), (0, 0), _shape_mask((W, H), style.shape, radius))
    left, top = _px(style.frame_left, dpi) if style.frame_left else 0, _px(style.frame_top, dpi) if style.frame_top else 0
    right = W - (_px(style.frame_right, dpi) if style.frame_right else 0)
    bottom = H - (_px(style.frame_bottom, dpi) if style.frame_bottom else 0)
    n = style.photos_per_piece
    gap = _px(style.cell_gap_mm, dpi) if n > 1 else 0
    cell_h = max(1, (bottom - top - gap * (n - 1)) // n)
    cell_w = max(1, right - left)
    no_frame = not (style.frame_top or style.frame_right or style.frame_bottom or style.frame_left)
    for i, (item, src) in enumerate(cells[:n]):
        cell = _place(src.image, item, (cell_w, cell_h), style.fit, style.frame_color)
        cell = apply_filter(cell, style.filter)
        cell = apply_vignette(cell, style.vignette)
        cell = apply_grain(cell, style.grain)
        y = top + i * (cell_h + gap)
        if style.shape == "circle":
            mask = _shape_mask((cell_w, cell_h), "circle", 0)
        elif style.shape == "rounded" and no_frame:
            mask = _shape_mask((cell_w, cell_h), "rounded", radius)
        else:
            mask = None
        piece.paste(cell, (left, y), mask)
    if style.caption != "none" and cells:
        first = cells[0]
        text = first[1].name.rsplit(".", 1)[0] if style.caption == "filename" else first[0].caption
        _draw_caption(piece, text, style, dpi, (left, bottom, right, H))
    return piece


# ---------- PDF ----------


def render_photo_pdf(style: PhotoStyle, pieces: list[list[tuple[PhotoItem, Source]]], title: str = "Estúdio de fotos") -> bytes:
    layout = compute_photo_layout(style)
    per_page = layout["per_page"]
    if per_page == 0:
        raise ValueError(layout["warnings"][0])
    pw, ph = layout["piece"]["width"], layout["piece"]["height"]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W * mm, PAGE_H * mm))
    c.setTitle(title)
    c.setAuthor("Pokédex TCG (local)")
    radius = style.corner_mm * mm if style.shape == "rounded" else 0
    pages = [pieces[i : i + per_page] for i in range(0, len(pieces), per_page)] or [[]]
    for page in pages:
        for slot, cells in zip(layout["slots"], page):
            img = render_piece(style, cells, PDF_DPI)
            if layout["rotated"]:
                img = img.rotate(90, expand=True)
            data = io.BytesIO()
            img.save(data, "JPEG", quality=92, dpi=(PDF_DPI, PDF_DPI))
            data.seek(0)
            x, y = slot["x"] * mm, (PAGE_H - slot["y"] - ph) * mm
            c.drawImage(ImageReader(data), x, y, width=pw * mm, height=ph * mm)
            if style.cut == "lines":
                c.setStrokeColor(HexColor("#a1a1aa"))
                c.setLineWidth(0.25)
                c.setDash(2, 2)
                if style.shape == "circle":
                    c.ellipse(x, y, x + pw * mm, y + ph * mm, stroke=1, fill=0)
                elif radius:
                    c.roundRect(x, y, pw * mm, ph * mm, radius, stroke=1, fill=0)
                else:
                    c.rect(x, y, pw * mm, ph * mm, stroke=1, fill=0)
                c.setDash()
        if layout["marks"]:
            c.setStrokeColor(HexColor("#000000"))
            c.setLineWidth(0.3)
            for mk in layout["marks"]:
                c.line(mk["x1"] * mm, (PAGE_H - mk["y1"]) * mm, mk["x2"] * mm, (PAGE_H - mk["y2"]) * mm)
        c.showPage()
    c.save()
    return buf.getvalue()
