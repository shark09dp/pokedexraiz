"""Estúdio de fotos: estilos prontos, folha A4, efeitos (Pillow) e PDF (ReportLab).

Cada peça (ímã, Polaroid, adesivo, montagem...) é desenhada inteira como imagem, com moldura, efeito e
legenda, por `render_piece`. A prévia usa a mesma função em resolução baixa e o PDF em 300 dpi: o que
aparece na tela é o que sai na folha.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
from pydantic import BaseModel, Field, StringConstraints, model_validator
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .photo_ornaments import Ornament, draw_ornaments

PAGE_W, PAGE_H = 210.0, 297.0
PDF_DPI = 300
FONTS = Path(__file__).parent / "fonts"
SANS_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"]
SERIF_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "C:/Windows/Fonts/georgia.ttf"]

Filter = Literal["none", "vivid", "bw", "sepia", "vintage", "seventies", "lomo", "warm", "cool", "high_contrast"]
FILTER_LABEL: dict[str, str] = {
    "none": "Sem efeito", "vivid": "Cores vivas", "bw": "Preto e branco", "sepia": "Sépia", "vintage": "Vintage desbotado",
    "seventies": "Anos 70", "lomo": "Lomo", "warm": "Quente", "cool": "Fria", "high_contrast": "Alto contraste",
}
Shape = Literal["rect", "rounded", "circle", "heart", "hexagon", "star", "stamp"]
POLYGON_SHAPES = ("heart", "hexagon", "star")
HEX = r"^#[0-9a-fA-F]{6}$"
Color = Annotated[str, StringConstraints(pattern=HEX)]


class Cell(BaseModel):
    """Posição de uma foto numa montagem, em fração da área interna da peça (0 a 1), com inclinação."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)
    angle: float = Field(0, ge=-30, le=30)


class PhotoStyle(BaseModel):
    """Como cada peça é desenhada e distribuída na folha. Medidas em mm."""

    id: str = Field("custom", max_length=40)
    group: str = Field("Meus estilos", max_length=40)
    name: str = Field("Estilo", max_length=80)
    description: str = Field("", max_length=300)
    width_mm: float = Field(50, ge=10, le=287)  # até A4 deitado: gira para caber na folha
    height_mm: float = Field(50, ge=10, le=287)
    shape: Shape = "rect"
    corner_mm: float = Field(3, ge=0, le=20)
    frame_top: float = Field(0, ge=0, le=80)
    frame_right: float = Field(0, ge=0, le=80)
    frame_bottom: float = Field(0, ge=0, le=80)
    frame_left: float = Field(0, ge=0, le=80)
    frame_color: str = Field("#ffffff", pattern=HEX)
    pattern: Literal["none", "dots", "grid", "stripes"] = "none"  # estampa do fundo (páginas de álbum)
    pattern_color: str = Field("#e4e4e7", pattern=HEX)
    ornament: Ornament = "none"  # enfeites do tema: confete, balões, alianças, capelo...
    ornament_colors: list[Color] = Field(default_factory=list, max_length=6)
    ornament_density: float = Field(1, ge=0.2, le=3)
    outline_mm: float = Field(0, ge=0, le=10)  # contorno colorido por fora da moldura (adesivos)
    outline_color: str = Field("#18181b", pattern=HEX)
    inner_line_mm: float = Field(0, ge=0, le=3)  # filete no meio da moldura (moldura clássica)
    inner_line_color: str = Field("#a16207", pattern=HEX)
    decor: Literal["none", "film", "tape"] = "none"  # furos de filme ou fita adesiva no alto
    fit: Literal["cover", "contain"] = "cover"
    filter: Filter = "none"
    grain: float = Field(0, ge=0, le=1)
    vignette: float = Field(0, ge=0, le=1)
    caption: Literal["none", "text", "filename", "title"] = "none"  # title: texto fixo do estilo (título da página)
    title_text: str = Field("", max_length=80)
    caption_font: Literal["hand", "sans", "serif"] = "sans"
    caption_size_mm: float = Field(4, ge=1.5, le=15)
    caption_color: str = Field("#27272a", pattern=HEX)
    photos_per_piece: int = Field(1, ge=1, le=12)  # sem `cells`: fotos empilhadas (cabine de fotos)
    cells: list[Cell] = Field(default_factory=list, max_length=12)  # montagem: onde fica cada foto
    cell_shape: Literal["rect", "rounded", "circle"] = "rect"
    cell_border_mm: float = Field(0, ge=0, le=20)  # borda própria de cada foto da montagem
    cell_border_bottom_mm: float = Field(0, ge=0, le=40)
    cell_border_color: str = Field("#ffffff", pattern=HEX)
    cell_shadow: bool = False
    cell_captions: bool = False  # legenda de cada foto na borda de baixo dela
    cell_corners: bool = False  # cantoneiras de álbum antigo
    cell_corner_color: str = Field("#27272a", pattern=HEX)
    cell_tape: bool = False  # fita adesiva no alto de cada foto
    cell_gap_mm: float = Field(3, ge=0, le=20)
    gap_mm: float = Field(3, ge=0, le=20)
    margin_mm: float = Field(5, ge=0, le=30)
    cut: Literal["marks", "lines", "none"] = "marks"
    rotate_to_fit: bool = True

    @model_validator(mode="after")
    def _cells_set_count(self) -> PhotoStyle:
        if self.cells:
            self.photos_per_piece = len(self.cells)
        return self


class PhotoItem(BaseModel):
    """Uma foto escolhida e seus ajustes."""

    photo_id: str = Field(min_length=1, max_length=40)
    copies: int = Field(1, ge=1, le=100)
    rotate: Literal[0, 90, 180, 270] = 0
    zoom: float = Field(1, ge=1, le=4)
    offset_x: float = Field(0, ge=-1, le=1)  # -1 = encosta à esquerda, 1 = à direita
    offset_y: float = Field(0, ge=-1, le=1)
    caption: str = Field("", max_length=120)


# ---------- estilos prontos ----------


def _style(group: str, sid: str, name: str, description: str, **kw) -> PhotoStyle:
    return PhotoStyle(id=sid, group=group, name=name, description=description, **kw)


def _frame(all_mm: float = 0, *, top: float | None = None, bottom: float | None = None, sides: float | None = None) -> dict:
    s = all_mm if sides is None else sides
    return {"frame_top": all_mm if top is None else top, "frame_bottom": all_mm if bottom is None else bottom, "frame_left": s, "frame_right": s}


def _boxes(inner_w: float, inner_h: float, boxes: list[tuple[float, ...]]) -> list[Cell]:
    """Caixas em mm (x, y, largura, altura[, inclinação]) dentro da área interna → frações."""
    return [Cell(x=b[0] / inner_w, y=b[1] / inner_h, w=b[2] / inner_w, h=b[3] / inner_h, angle=b[4] if len(b) > 4 else 0) for b in boxes]


def _grid(inner_w: float, inner_h: float, cols: int, rows: int, gap: float) -> list[Cell]:
    cw, ch = (inner_w - gap * (cols - 1)) / cols, (inner_h - gap * (rows - 1)) / rows
    return _boxes(inner_w, inner_h, [(c * (cw + gap), r * (ch + gap), cw, ch) for r in range(rows) for c in range(cols)])


IMAS, INSTANT, MONT, ALBUM, TEMAS, RETRO, ADESIVOS, REVEL, PAPEL = (
    "Ímãs de geladeira", "Instantâneas", "Montagens", "Álbuns", "Álbuns temáticos", "Retrô e efeitos", "Adesivos",
    "Revelação e documentos", "Cartas e papelaria",
)

STYLES: list[PhotoStyle] = [
    # Ímãs: formatos e bordas diferentes; cores vivas porque a impressão em papel fotográfico escurece
    _style(IMAS, "ima-quadrado", "Ímã quadrado 5×5", "Cores vivas e cantos arredondados; cortes em linha reta compartilhada.",
           width_mm=50, height_mm=50, shape="rounded", filter="vivid", gap_mm=0),
    _style(IMAS, "ima-retangular", "Ímã retangular 5×7", "Cores vivas; gira sozinho para retrato ou paisagem.",
           width_mm=50, height_mm=70, shape="rounded", filter="vivid", gap_mm=0),
    _style(IMAS, "ima-mini", "Ímã mini 4×4", "Pequeno, para encher a geladeira: 35 por folha.",
           width_mm=40, height_mm=40, shape="rounded", corner_mm=2.5, filter="vivid", gap_mm=0),
    _style(IMAS, "ima-grande", "Ímã grande 7×10", "Para a foto principal da porta.",
           width_mm=70, height_mm=100, shape="rounded", corner_mm=4, filter="vivid", gap_mm=0),
    _style(IMAS, "ima-redondo", "Ímã redondo", "Círculo de 5,5 cm com cores vivas.",
           width_mm=55, height_mm=55, shape="circle", filter="vivid", cut="lines"),
    _style(IMAS, "ima-coracao", "Ímã coração", "Coração de 5,5 cm; a linha tracejada mostra onde cortar.",
           width_mm=55, height_mm=50, shape="heart", filter="vivid", cut="lines", rotate_to_fit=False),
    _style(IMAS, "ima-hexagono", "Ímã hexagonal", "Hexágono de 5,5 cm: fica bonito em colmeia.",
           width_mm=55, height_mm=48, shape="hexagon", filter="vivid", cut="lines", rotate_to_fit=False),
    _style(IMAS, "ima-moldura-colorida", "Ímã moldura colorida", "Borda grossa colorida (troque a cor nos ajustes).",
           width_mm=60, height_mm=60, shape="rounded", **_frame(6), frame_color="#f43f5e", filter="vivid", gap_mm=0),
    _style(IMAS, "ima-classico", "Ímã moldura clássica", "Borda branca com filete dourado, como porta-retrato.",
           width_mm=60, height_mm=75, **_frame(7), inner_line_mm=0.4, gap_mm=0),
    _style(IMAS, "ima-polaroid", "Ímã mini Polaroid", "Polaroid pequena com legenda manuscrita.",
           width_mm=54, height_mm=64, **_frame(3, bottom=12), frame_color="#fbfaf7",
           caption="text", caption_font="hand", caption_size_mm=5.5, gap_mm=0, rotate_to_fit=False),
    _style(IMAS, "ima-legenda", "Ímã com legenda", "Faixa branca embaixo para nome ou data.",
           width_mm=50, height_mm=70, shape="rounded", **_frame(0, bottom=13), filter="vivid",
           caption="text", caption_size_mm=4.5, gap_mm=0, rotate_to_fit=False),
    _style(IMAS, "ima-selo", "Ímã selo postal", "Borda picotada de selo, com moldura branca.",
           width_mm=50, height_mm=62, shape="stamp", **_frame(4.5), outline_mm=0.3, outline_color="#a1a1aa", cut="lines", rotate_to_fit=False),
    _style(IMAS, "ima-4-fotos", "Ímã com 4 fotos", "Quatro fotos num ímã quadrado de 6 cm.",
           width_mm=60, height_mm=60, shape="rounded", **_frame(2), filter="vivid", gap_mm=0,
           cells=_grid(56, 56, 2, 2, 1.5)),
    # Instantâneas
    _style(INSTANT, "polaroid", "Polaroid", "Foto quadrada de 79 mm com a borda de baixo larga e legenda manuscrita.",
           width_mm=88, height_mm=107, **_frame(4.5, bottom=23.5), frame_color="#fbfaf7",
           caption="text", caption_font="hand", caption_size_mm=8, gap_mm=4, cut="lines"),
    _style(INSTANT, "polaroid-fita", "Polaroid com fita", "Polaroid com um pedaço de fita adesiva no alto, para mural.",
           width_mm=88, height_mm=107, **_frame(4.5, bottom=23.5), frame_color="#fbfaf7", decor="tape",
           caption="text", caption_font="hand", caption_size_mm=8, gap_mm=4, cut="lines"),
    _style(INSTANT, "instax", "Instax Mini", "Foto de 46×62 mm em moldura branca fina, com legenda.",
           width_mm=54, height_mm=86, **_frame(4, top=7, bottom=17), frame_color="#fbfaf7",
           caption="text", caption_font="hand", caption_size_mm=6, cut="lines"),
    _style(INSTANT, "instax-square", "Instax Square", "Foto quadrada de 62 mm com moldura de instantânea.",
           width_mm=72, height_mm=86, **_frame(5, top=7, bottom=17), frame_color="#fbfaf7",
           caption="text", caption_font="hand", caption_size_mm=6.5, cut="lines"),
    _style(INSTANT, "instax-wide", "Instax Wide", "Foto larga de 99×62 mm, boa para paisagens e grupos.",
           width_mm=108, height_mm=86, **_frame(4.5, top=7, bottom=17), frame_color="#fbfaf7",
           caption="text", caption_font="hand", caption_size_mm=6.5, cut="lines"),
    # Montagens: várias fotos na mesma peça, na ordem da lista
    _style(MONT, "mont-10x15-2", "10×15 com 2 fotos", "Duas fotos uma sobre a outra.",
           width_mm=100, height_mm=150, **_frame(4), gap_mm=0, cells=_grid(92, 142, 1, 2, 3)),
    _style(MONT, "mont-10x15-4", "10×15 com 4 fotos", "Grade 2×2 com borda branca.",
           width_mm=100, height_mm=150, **_frame(4), gap_mm=0, cells=_grid(92, 142, 2, 2, 3)),
    _style(MONT, "mont-10x15-destaque", "10×15 destaque + 3", "Uma foto grande em cima e três pequenas embaixo.",
           width_mm=100, height_mm=150, **_frame(4), gap_mm=0,
           cells=_boxes(92, 142, [(0, 0, 92, 92), (0, 95, 28.67, 47), (31.67, 95, 28.67, 47), (63.33, 95, 28.67, 47)])),
    _style(MONT, "mont-filme", "Tira de filme 35 mm", "Quatro fotos numa tira de negativo, com os furos.",
           width_mm=190, height_mm=42, **_frame(3, top=7, bottom=7), frame_color="#18181b", decor="film",
           cell_gap_mm=3, cut="lines", rotate_to_fit=False, cells=_grid(184, 28, 4, 1, 3)),
    _style(MONT, "cabine", "Cabine de fotos", "Tira de 50×140 mm com 4 fotos seguidas.",
           width_mm=50, height_mm=140, **_frame(3, bottom=12), photos_per_piece=4, cell_gap_mm=3,
           filter="bw", caption="text", caption_size_mm=4, cut="lines", rotate_to_fit=False),
    _style(MONT, "mont-a4-grade", "Folha A4 com 9 fotos", "Grade 3×3 ocupando a folha inteira.",
           width_mm=200, height_mm=287, **_frame(6), gap_mm=0, cut="none", rotate_to_fit=False,
           cells=_grid(188, 275, 3, 3, 3)),
    _style(MONT, "mont-a4-destaque", "Folha A4 destaque + 4", "Uma foto grande e quatro menores.",
           width_mm=200, height_mm=287, **_frame(6), gap_mm=0, cut="none", rotate_to_fit=False,
           cells=_boxes(188, 275, [(0, 0, 188, 160), (0, 163, 92.5, 54.5), (95.5, 163, 92.5, 54.5),
                                   (0, 220.5, 92.5, 54.5), (95.5, 220.5, 92.5, 54.5)])),
    _style(MONT, "mont-a4-mosaico", "Folha A4 mosaico", "Oito fotos de tamanhos diferentes.",
           width_mm=200, height_mm=287, **_frame(6), gap_mm=0, cut="none", rotate_to_fit=False,
           cells=_boxes(188, 275, [(0, 0, 120, 130), (123, 0, 65, 63.5), (123, 66.5, 65, 63.5),
                                   (0, 133, 60.67, 70), (63.67, 133, 60.67, 70), (127.33, 133, 60.67, 70),
                                   (0, 206, 92.5, 69), (95.5, 206, 92.5, 69)])),
    _style(MONT, "mont-a4-titulo", "Folha A4 com título", "Quatro fotos e um título manuscrito embaixo.",
           width_mm=200, height_mm=287, **_frame(6, bottom=24), gap_mm=0, cut="none", rotate_to_fit=False,
           caption="text", caption_font="hand", caption_size_mm=11, cells=_grid(188, 257, 2, 2, 4)),
    _style(MONT, "mont-a4-mural", "Mural de Polaroids", "Seis Polaroids inclinadas sobre fundo kraft.",
           width_mm=200, height_mm=287, **_frame(6), frame_color="#d9c4a0", gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=3.5, cell_border_bottom_mm=12, cell_border_color="#fbfaf7", cell_shadow=True,
           cells=_boxes(188, 275, [(4, 4, 82, 86, -5), (100, 8, 82, 86, 4), (8, 96, 82, 86, 3),
                                   (96, 94, 82, 86, -4), (3, 186, 82, 86, -3), (101, 184, 82, 86, 5)])),
    # Álbuns: páginas inteiras em vários tamanhos; título fixo editável nos ajustes
    _style(ALBUM, "album-a4-classico", "Álbum clássico A4", "Fundo creme, seis fotos com borda branca e cantoneiras.",
           width_mm=200, height_mm=287, **_frame(10), frame_color="#f5efe2", gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=2.5, cell_corners=True, cells=_grid(180, 267, 2, 3, 10)),
    _style(ALBUM, "album-a4-preto", "Álbum antigo de página preta", "Página preta, cantoneiras prateadas e título em letra branca.",
           width_mm=200, height_mm=287, **_frame(12, bottom=30), frame_color="#1c1917", gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=2.5, cell_corners=True, cell_corner_color="#d6d3d1", caption="title", title_text="Nossas memórias",
           caption_font="hand", caption_size_mm=11, caption_color="#f5f5f4", cells=_grid(176, 245, 2, 2, 12)),
    _style(ALBUM, "album-a4-scrapbook", "Scrapbook kraft A4", "Fotos tortas presas com fita, legenda em cada foto e título.",
           width_mm=200, height_mm=287, **_frame(6, bottom=26), frame_color="#d9c4a0", gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=3, cell_border_bottom_mm=9, cell_border_color="#fbfaf7", cell_tape=True, cell_shadow=True, cell_captions=True,
           caption="title", title_text="Diário de viagem", caption_font="hand", caption_size_mm=11,
           cells=_boxes(188, 255, [(6, 6, 100, 82, -4), (112, 12, 72, 92, 5), (6, 98, 84, 86, 3), (96, 112, 88, 70, -3),
                                   (32, 190, 120, 62, 2)])),
    _style(ALBUM, "album-a4-moderno", "Moderno minimalista A4", "Branco, espaços finos, uma foto larga e quatro menores.",
           width_mm=200, height_mm=287, **_frame(12, bottom=28), gap_mm=0, cut="none", rotate_to_fit=False,
           caption="title", title_text="2026", caption_size_mm=7,
           cells=_boxes(176, 247, [(0, 0, 176, 110), (0, 114, 86, 64.5), (90, 114, 86, 64.5), (0, 182.5, 86, 64.5),
                                   (90, 182.5, 86, 64.5)])),
    _style(ALBUM, "album-a4-viagem", "Viagem A4", "Papel quadriculado azul, Polaroids inclinadas com legenda e título.",
           width_mm=200, height_mm=287, **_frame(6, bottom=30), frame_color="#e0f2fe", pattern="grid", pattern_color="#bae6fd",
           gap_mm=0, cut="none", rotate_to_fit=False, cell_border_mm=3.5, cell_border_bottom_mm=11, cell_border_color="#fbfaf7",
           cell_shadow=True, cell_captions=True, caption="title", title_text="Viagem 2026", caption_font="hand", caption_size_mm=12,
           caption_color="#0c4a6e",
           cells=_boxes(188, 251, [(4, 6, 88, 112, -3), (96, 2, 88, 112, 3), (2, 130, 88, 112, 2), (98, 126, 88, 112, -4)])),
    _style(ALBUM, "album-a4-bebe", "Álbum de bebê A4", "Rosa claro com bolinhas, cantos arredondados e título manuscrito.",
           width_mm=200, height_mm=287, **_frame(10, bottom=34), frame_color="#fdf2f8", pattern="dots", pattern_color="#fbcfe8",
           gap_mm=0, cut="none", rotate_to_fit=False, cell_shape="rounded", corner_mm=6, cell_border_mm=3,
           caption="title", title_text="Meu primeiro ano", caption_font="hand", caption_size_mm=12, caption_color="#be185d",
           cells=_grid(180, 243, 2, 2, 8)),
    _style(ALBUM, "album-a4-circulos", "Círculos A4", "Seis fotos redondas de tamanhos diferentes, fundo com bolinhas.",
           width_mm=200, height_mm=287, **_frame(6), frame_color="#fefce8", pattern="dots", pattern_color="#fde68a",
           gap_mm=0, cut="none", rotate_to_fit=False, cell_shape="circle", cell_border_mm=2.5,
           cells=_boxes(188, 275, [(39, 0, 110, 110), (0, 116, 88, 88), (100, 116, 88, 88), (0, 212, 60, 60), (64, 212, 60, 60),
                                   (128, 212, 60, 60)])),
    _style(ALBUM, "album-a4-revista", "Revista A4 (colunas)", "Nove fotos em três colunas de alturas diferentes, como revista.",
           width_mm=200, height_mm=287, **_frame(2), gap_mm=0, cut="none", rotate_to_fit=False,
           cells=_boxes(196, 283, [(0, 0, 64, 90), (0, 92, 64, 70), (0, 164, 64, 119), (66, 0, 64, 120), (66, 122, 64, 80),
                                   (66, 204, 64, 79), (132, 0, 64, 70), (132, 72, 64, 140), (132, 214, 64, 69)])),
    _style(ALBUM, "album-paisagem-panorama", "A4 deitado: panorama + 3", "Página na horizontal com uma foto larga e três embaixo.",
           width_mm=287, height_mm=200, **_frame(8), gap_mm=0, cut="none",
           cells=_boxes(271, 184, [(0, 0, 271, 112), (0, 116, 88.33, 68), (91.33, 116, 88.33, 68), (182.67, 116, 88.33, 68)])),
    _style(ALBUM, "album-paisagem-galeria", "A4 deitado: galeria escura", "Seis fotos em fundo quase preto, como galeria.",
           width_mm=287, height_mm=200, **_frame(10), frame_color="#18181b", gap_mm=0, cut="none",
           cells=_grid(267, 180, 3, 2, 5)),
    _style(ALBUM, "album-20-4", "Quadrado 20×20 com 4 fotos", "Página de álbum quadrado, grade 2×2.",
           width_mm=200, height_mm=200, **_frame(8), gap_mm=0, cells=_grid(184, 184, 2, 2, 4)),
    _style(ALBUM, "album-20-destaque", "Quadrado 20×20 destaque + 3", "Foto alta à esquerda e três à direita.",
           width_mm=200, height_mm=200, **_frame(8), gap_mm=0,
           cells=_boxes(184, 184, [(0, 0, 124, 184), (128, 0, 56, 58.67), (128, 62.67, 56, 58.67), (128, 125.33, 56, 58.67)])),
    _style(ALBUM, "album-20-9", "Quadrado 20×20 com 9 fotos", "Grade 3×3 bem justa.",
           width_mm=200, height_mm=200, **_frame(3), gap_mm=0, cells=_grid(194, 194, 3, 3, 2)),
    _style(ALBUM, "album-14-1", "Quadrado 14×14 com título", "Uma foto com borda larga e título; 2 por folha.",
           width_mm=140, height_mm=140, **_frame(12, bottom=28), gap_mm=3, caption="title", title_text="Nosso dia",
           caption_font="hand", caption_size_mm=10, rotate_to_fit=False),
    _style(ALBUM, "album-14-4", "Quadrado 14×14 com 4 fotos", "Grade 2×2; 2 páginas por folha.",
           width_mm=140, height_mm=140, **_frame(6), gap_mm=3, rotate_to_fit=False, cells=_grid(128, 128, 2, 2, 3)),
    _style(ALBUM, "album-a5-2", "14×20 com 2 fotos e título", "Meia folha: duas fotos e título; 2 por folha.",
           width_mm=140, height_mm=200, **_frame(6, bottom=22), gap_mm=3, caption="title", title_text="Fim de semana",
           caption_font="hand", caption_size_mm=9, cells=_grid(128, 172, 1, 2, 4)),
    _style(ALBUM, "album-a5-3", "14×20 destaque + 2", "Meia folha: uma grande e duas pequenas; 2 por folha.",
           width_mm=140, height_mm=200, **_frame(6), gap_mm=3,
           cells=_boxes(128, 188, [(0, 0, 128, 110), (0, 114, 62, 74), (66, 114, 62, 74)])),
    # Álbuns temáticos: A4 em pé, título editável, enfeites desenhados no fundo
    _style(TEMAS, "tema-formatura", "Formatura", "Azul-marinho com filete dourado e capelos ao lado do título.",
           width_mm=200, height_mm=287, **_frame(12, bottom=34), frame_color="#1e3a5f", inner_line_mm=0.5, inner_line_color="#d4af37",
           ornament="cap", ornament_colors=["#d4af37", "#f5e7b2"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=2, cell_border_color="#d4af37", caption="title", title_text="Formatura 2026", caption_font="serif",
           caption_size_mm=10, caption_color="#f5e7b2",
           cells=_boxes(176, 241, [(0, 0, 176, 130), (0, 136, 85, 105), (91, 136, 85, 105)])),
    _style(TEMAS, "tema-casamento", "Casamento", "Marfim com corações claros, filete dourado, alianças e título com serifa.",
           width_mm=200, height_mm=287, **_frame(18, bottom=36), frame_color="#fffaf2", inner_line_mm=0.4, inner_line_color="#c8a45c",
           ornament="hearts", ornament_colors=["#efc7c2", "#e6cba8"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_shape="rounded", corner_mm=3, cell_border_mm=2, caption="title", title_text="Nosso casamento", caption_font="serif",
           caption_size_mm=10, caption_color="#8a6d3b",
           cells=_boxes(164, 233, [(0, 0, 164, 136), (0, 142, 79, 91), (85, 142, 79, 91)])),
    _style(TEMAS, "tema-aliancas", "Casamento: alianças", "Branco com filete dourado duplo e alianças ao lado do título.",
           width_mm=200, height_mm=287, **_frame(14, bottom=36), inner_line_mm=0.4, inner_line_color="#c8a45c",
           ornament="rings", ornament_colors=["#c8a45c"], gap_mm=0, cut="none", rotate_to_fit=False,
           caption="title", title_text="Ana & Pedro", caption_font="serif", caption_size_mm=11, caption_color="#8a6d3b",
           cells=_grid(172, 237, 2, 2, 6)),
    _style(TEMAS, "tema-aniversario", "Aniversário", "Confete colorido, bandeirinhas e Polaroids tortas com legenda.",
           width_mm=200, height_mm=287, **_frame(6, top=28, bottom=30), ornament="confetti",
           ornament_colors=["#f43f5e", "#f59e0b", "#10b981", "#3b82f6", "#a855f7"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=3, cell_border_bottom_mm=9, cell_border_color="#ffffff", cell_shadow=True, cell_captions=True,
           caption="title", title_text="Feliz aniversário!", caption_font="hand", caption_size_mm=13, caption_color="#db2777",
           cells=_boxes(188, 229, [(4, 2, 88, 108, -3), (96, 4, 88, 108, 3), (2, 118, 88, 108, 2), (98, 116, 88, 108, -2)])),
    _style(TEMAS, "tema-infantil", "Aniversário infantil", "Amarelo com balões nos cantos e confete; título grande.",
           width_mm=200, height_mm=287, **_frame(8, top=44, bottom=30), frame_color="#fef9c3", ornament="balloons",
           ornament_colors=["#ef4444", "#3b82f6", "#22c55e", "#f97316", "#a855f7"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_shape="rounded", corner_mm=5, cell_border_mm=3, caption="title", title_text="Parabéns!", caption_font="hand",
           caption_size_mm=14, caption_color="#ea580c", cells=_grid(184, 213, 2, 2, 6)),
    _style(TEMAS, "tema-15-anos", "15 anos", "Lilás com estrelinhas douradas e fotos redondas.",
           width_mm=200, height_mm=287, **_frame(8, bottom=30), frame_color="#f3e8ff", ornament="stars",
           ornament_colors=["#d4af37", "#e9d5ff"], gap_mm=0, cut="none", rotate_to_fit=False, cell_shape="circle", cell_border_mm=2.5,
           caption="title", title_text="Meus 15 anos", caption_font="serif", caption_size_mm=10, caption_color="#7e22ce",
           cells=_boxes(184, 249, [(42, 0, 100, 100), (0, 104, 84, 84), (100, 104, 84, 84), (61, 190, 62, 59)])),
    _style(TEMAS, "tema-cha-bebe", "Chá de bebê / batizado", "Azul-claro com bandeirinhas e estrelas suaves.",
           width_mm=200, height_mm=287, **_frame(10, top=30, bottom=30), frame_color="#eff6ff", ornament="bunting",
           ornament_colors=["#bfdbfe", "#fbcfe8", "#fef08a", "#bbf7d0"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_shape="rounded", corner_mm=6, cell_border_mm=3, caption="title", title_text="Bem-vindo, bebê", caption_font="hand",
           caption_size_mm=12, caption_color="#1d4ed8", cells=_grid(180, 227, 2, 2, 8)),
    _style(TEMAS, "tema-natal", "Natal", "Verde-escuro com flocos de neve, cantoneiras vermelhas e título branco.",
           width_mm=200, height_mm=287, **_frame(10, bottom=32), frame_color="#14532d", ornament="snow",
           ornament_colors=["#ffffff", "#dcfce7"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=2.5, cell_corners=True, cell_corner_color="#dc2626", caption="title", title_text="Feliz Natal",
           caption_font="hand", caption_size_mm=14, caption_color="#ffffff", cells=_grid(180, 245, 2, 3, 8)),
    _style(TEMAS, "tema-reveillon", "Ano Novo", "Preto com confete e estrelas douradas, título com serifa.",
           width_mm=200, height_mm=287, **_frame(10, bottom=32), frame_color="#0a0a0a", ornament="confetti",
           ornament_colors=["#d4af37", "#f5e7b2", "#a3a3a3"], ornament_density=1.3, gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=1.5, cell_border_color="#d4af37", caption="title", title_text="Feliz 2027", caption_font="serif",
           caption_size_mm=11, caption_color="#d4af37",
           cells=_boxes(180, 245, [(0, 0, 180, 120), (0, 126, 87, 119), (93, 126, 87, 119)])),
    _style(TEMAS, "tema-maes", "Dia das Mães", "Rosa com florzinhas e cantos arredondados.",
           width_mm=200, height_mm=287, **_frame(16, bottom=34), frame_color="#fff1f2", ornament="flowers",
           ornament_colors=["#fb7185", "#f472b6", "#f9a8d4"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_shape="rounded", corner_mm=5, cell_border_mm=3, caption="title", title_text="Mãe, te amo", caption_font="hand",
           caption_size_mm=13, caption_color="#be123c",
           cells=_boxes(168, 237, [(0, 0, 168, 121), (0, 127, 81, 110), (87, 127, 81, 110)])),
    _style(TEMAS, "tema-pais", "Dia dos Pais", "Azul acinzentado em listras, fotos com borda branca e título simples.",
           width_mm=200, height_mm=287, **_frame(10, bottom=30), frame_color="#e2e8f0", pattern="stripes", pattern_color="#cbd5e1",
           gap_mm=0, cut="none", rotate_to_fit=False, cell_border_mm=3, cell_shadow=True,
           caption="title", title_text="Pai, meu herói", caption_size_mm=9, caption_color="#1e293b", cells=_grid(180, 247, 2, 2, 8)),
    _style(TEMAS, "tema-namorados", "Dia dos Namorados", "Rosa-claro com corações vermelhos e Polaroids inclinadas.",
           width_mm=200, height_mm=287, **_frame(6, bottom=30), frame_color="#ffe4e6", ornament="hearts",
           ornament_colors=["#e11d48", "#fb7185"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=3, cell_border_bottom_mm=9, cell_border_color="#ffffff", cell_shadow=True, cell_captions=True,
           caption="title", title_text="Nós dois", caption_font="hand", caption_size_mm=14, caption_color="#be123c",
           cells=_boxes(188, 251, [(6, 8, 92, 116, -4), (92, 2, 92, 116, 4), (4, 132, 92, 116, 3), (94, 126, 92, 116, -3)])),
    _style(TEMAS, "tema-junina", "Festa junina", "Bandeirinhas coloridas, fundo kraft e fotos com cantoneiras.",
           width_mm=200, height_mm=287, **_frame(10, top=30, bottom=30), frame_color="#f3e2c0", ornament="bunting",
           ornament_colors=["#ef4444", "#facc15", "#22c55e", "#3b82f6", "#f97316"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_border_mm=2.5, cell_corners=True, cell_corner_color="#7c2d12", caption="title", title_text="Arraiá 2026",
           caption_font="hand", caption_size_mm=14, caption_color="#7c2d12", cells=_grid(180, 227, 2, 2, 8)),
    _style(TEMAS, "tema-pascoa", "Páscoa", "Verde-claro com ovinhos coloridos e cantos arredondados.",
           width_mm=200, height_mm=287, **_frame(16, bottom=34), frame_color="#ecfdf5", ornament="eggs",
           ornament_colors=["#f9a8d4", "#93c5fd", "#fcd34d", "#a78bfa"], gap_mm=0, cut="none", rotate_to_fit=False,
           cell_shape="rounded", corner_mm=6, cell_border_mm=3, caption="title", title_text="Feliz Páscoa", caption_font="hand",
           caption_size_mm=13, caption_color="#047857", cells=_grid(168, 237, 2, 2, 10)),
    _style(TEMAS, "tema-pet", "Pet", "Laranja-claro com patinhas e fotos redondas.",
           width_mm=200, height_mm=287, **_frame(8, bottom=30), frame_color="#ffedd5", ornament="paws",
           ornament_colors=["#fdba74", "#fed7aa"], gap_mm=0, cut="none", rotate_to_fit=False, cell_shape="circle", cell_border_mm=3,
           caption="title", title_text="Meu melhor amigo", caption_font="hand", caption_size_mm=13, caption_color="#9a3412",
           cells=_boxes(184, 249, [(42, 0, 100, 100), (0, 104, 84, 84), (100, 104, 84, 84), (61, 190, 62, 59)])),
    # Retrô e efeitos
    _style(RETRO, "retro", "Retrô anos 70", "Sépia desbotado e quente, granulado, vinheta e cantos arredondados.",
           width_mm=89, height_mm=89, shape="rounded", corner_mm=4, **_frame(4), frame_color="#f3ecdc",
           filter="vintage", grain=0.2, vignette=0.3, cut="lines"),
    _style(RETRO, "sepia-antiga", "Foto antiga", "Sépia com moldura creme, filete marrom e granulado leve.",
           width_mm=80, height_mm=100, **_frame(7), frame_color="#efe4cc", inner_line_mm=0.5, inner_line_color="#6b4f2a",
           filter="sepia", grain=0.15, vignette=0.25, cut="lines"),
    _style(RETRO, "pb-classico", "Preto e branco clássico", "P&B com alto contraste e borda branca.",
           width_mm=89, height_mm=89, **_frame(4), filter="bw"),
    _style(RETRO, "lomo", "Lomo", "Vinheta forte e saturação alta, quadrado de 64 mm.",
           width_mm=64, height_mm=64, filter="lomo", vignette=0.55),
    # Adesivos
    _style(ADESIVOS, "adesivo-redondo", "Adesivo redondo", "Círculo de 5 cm com borda branca de 2 mm.",
           width_mm=50, height_mm=50, shape="circle", **_frame(2), filter="vivid", gap_mm=4, cut="lines"),
    _style(ADESIVOS, "adesivo-oval", "Adesivo oval", "Oval de 6×4,2 cm com borda branca.",
           width_mm=60, height_mm=42, shape="circle", **_frame(2), filter="vivid", gap_mm=4, cut="lines"),
    _style(ADESIVOS, "adesivo-coracao", "Adesivo coração", "Coração com borda branca.",
           width_mm=50, height_mm=46, shape="heart", **_frame(2.5), filter="vivid", gap_mm=4, cut="lines", rotate_to_fit=False),
    _style(ADESIVOS, "adesivo-estrela", "Adesivo estrela", "Estrela de 5,5 cm com borda branca.",
           width_mm=55, height_mm=55, shape="star", **_frame(3), filter="vivid", gap_mm=3, cut="lines"),
    _style(ADESIVOS, "adesivo-contorno", "Adesivo com contorno", "Contorno colorido em volta da borda branca.",
           width_mm=50, height_mm=50, shape="rounded", corner_mm=6, **_frame(2), outline_mm=1.5, outline_color="#f59e0b",
           filter="vivid", gap_mm=4, cut="lines"),
    # Revelação e documentos
    _style(REVEL, "foto-10x15", "Foto 10×15", "Tamanho de revelação, sem efeito.", width_mm=100, height_mm=150, gap_mm=0),
    _style(REVEL, "foto-13x18", "Foto 13×18", "Para porta-retrato médio.", width_mm=130, height_mm=180, gap_mm=0),
    _style(REVEL, "foto-3x4", "Foto 3×4 (documento)", "30×40 mm com marcas de corte.", width_mm=30, height_mm=40, gap_mm=2),
    # Cartas e papelaria
    _style(PAPEL, "carta-tcg", "Carta TCG", "63×88 mm com cantos de carta: artes próprias e proxies.",
           width_mm=63, height_mm=88, shape="rounded", rotate_to_fit=False),
    _style(PAPEL, "postal", "Cartão-postal", "100×140 mm com área de legenda.",
           width_mm=100, height_mm=140, **_frame(4, bottom=20),
           caption="text", caption_font="hand", caption_size_mm=8, gap_mm=0, rotate_to_fit=False),
    _style(PAPEL, "marcador", "Marcador de página", "45×140 mm: foto em cima e faixa de texto embaixo.",
           width_mm=45, height_mm=140, **_frame(3, bottom=40),
           caption="text", caption_font="hand", caption_size_mm=7, cut="lines", rotate_to_fit=False),
    _style(PAPEL, "contato", "Folha de contato", "Miniaturas com o nome do arquivo, para revisar a pasta.",
           width_mm=37, height_mm=38, **_frame(1, bottom=5), fit="contain",
           caption="filename", caption_size_mm=2.4, cut="none", rotate_to_fit=False),
]
STYLES_BY_ID = {s.id: s for s in STYLES}
GROUPS: list[str] = list(dict.fromkeys(s.group for s in STYLES))


# ---------- formas ----------


@cache
def shape_outline(shape: str) -> tuple[tuple[float, float], ...]:
    """Contorno das formas de polígono, em fração da caixa (0 a 1). Serve à máscara, ao corte e à tela."""
    if shape == "hexagon":
        return ((0, 0.5), (0.25, 0), (0.75, 0), (1, 0.5), (0.75, 1), (0.25, 1))
    if shape == "star":
        pts = []
        for k in range(10):
            r = 0.5 if k % 2 == 0 else 0.2
            a = math.radians(-90 + k * 36)
            pts.append((0.5 + r * math.cos(a), 0.5 + r * math.sin(a)))
    elif shape == "heart":
        pts = []
        for i in range(96):
            t = 2 * math.pi * i / 96
            pts.append((16 * math.sin(t) ** 3, -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))))
    else:
        return ()
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y0, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    return tuple((round((x - x0) / w, 4), round((y - y0) / h, 4)) for x, y in pts)


def _shape_mask(size: tuple[int, int], shape: str, radius: int, inset: int = 0) -> Image.Image:
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    w, h = size
    box = (inset, inset, w - 1 - inset, h - 1 - inset)
    if shape == "circle":
        d.ellipse(box, fill=255)
    elif shape == "rounded" and radius > 0:
        d.rounded_rectangle(box, radius=max(0, radius - inset), fill=255)
    elif shape in POLYGON_SHAPES:
        bw, bh = box[2] - box[0], box[3] - box[1]
        d.polygon([(box[0] + x * bw, box[1] + y * bh) for x, y in shape_outline(shape)], fill=255)
    else:
        d.rectangle(box, fill=255)
        if shape == "stamp":  # picote: meias-luas ao longo das bordas
            r = max(1, round(min(w, h) * 0.022))
            step = r * 3
            for x in range(step // 2 + inset, w - inset, step):
                d.ellipse((x - r, inset - r, x + r, inset + r), fill=0)
                d.ellipse((x - r, h - 1 - inset - r, x + r, h - 1 - inset + r), fill=0)
            for y in range(step // 2 + inset, h - inset, step):
                d.ellipse((inset - r, y - r, inset + r, y + r), fill=0)
                d.ellipse((w - 1 - inset - r, y - r, w - 1 - inset + r, y + r), fill=0)
    return mask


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
        "outline": [list(p) for p in shape_outline(style.shape)],  # linha de corte das formas de polígono
        "warnings": warnings,
    }


def pieces_of(style: PhotoStyle, items: list[PhotoItem]) -> list[list[PhotoItem]]:
    """Cópias em sequência; em montagens e na cabine, cada peça leva `photos_per_piece` fotos seguidas."""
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


def _px0(value_mm: float, dpi: int) -> int:
    return _px(value_mm, dpi) if value_mm > 0 else 0


def _font(style: PhotoStyle, size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    paths = {"hand": [str(FONTS / "Caveat.ttf")], "serif": SERIF_FONTS}.get(style.caption_font, SANS_FONTS)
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


def _draw_caption(piece: Image.Image, text: str, style: PhotoStyle, dpi: int, area: tuple[int, int, int, int],
                  size_mm: float | None = None) -> None:
    if not text.strip():
        return
    x0, y0, x1, y1 = area
    draw = ImageDraw.Draw(piece)
    size = _px(size_mm or style.caption_size_mm, dpi)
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


def _draw_line(piece: Image.Image, style: PhotoStyle, dpi: int, box: tuple[int, int, int, int], radius: int) -> None:
    """Filete da moldura clássica, acompanhando a forma da peça."""
    d = ImageDraw.Draw(piece)
    width = _px(style.inner_line_mm, dpi)
    color = style.inner_line_color
    if style.shape == "circle":
        d.ellipse(box, outline=color, width=width)
    elif style.shape in POLYGON_SHAPES:
        bw, bh = box[2] - box[0], box[3] - box[1]
        pts = [(box[0] + x * bw, box[1] + y * bh) for x, y in shape_outline(style.shape)]
        d.line([*pts, pts[0]], fill=color, width=width, joint="curve")
    elif style.shape == "rounded" and radius > 0:
        d.rounded_rectangle(box, radius=radius, outline=color, width=width)
    else:
        d.rectangle(box, outline=color, width=width)


def _draw_decor(piece: Image.Image, style: PhotoStyle, dpi: int) -> Image.Image:
    W, H = piece.size
    if style.decor == "film":  # furos do negativo nas faixas de cima e de baixo
        d = ImageDraw.Draw(piece)
        hw, hh, pitch = _px(2, dpi), _px(1.5, dpi), _px(4, dpi)
        for band_top, band_h in ((0, _px0(style.frame_top, dpi)), (H - _px0(style.frame_bottom, dpi), _px0(style.frame_bottom, dpi))):
            if band_h < hh * 1.6:
                continue
            y = band_top + (band_h - hh) // 2
            for x in range(pitch // 2, W - hw, pitch):
                d.rounded_rectangle((x, y, x + hw, y + hh), radius=max(1, hh // 4), fill="#f4f4f5")
    elif style.decor == "tape":
        return _tape(piece, dpi)
    return piece


def _tape(img: Image.Image, dpi: int) -> Image.Image:
    """Fita adesiva translúcida no alto, um pouco torta; um terço dela passa da borda."""
    W = img.width
    tw, th = round(W * 0.4), _px(9 if W > _px(60, dpi) else 6, dpi)
    tape = Image.new("RGBA", (tw, th), (224, 210, 172, 215)).rotate(-4, expand=True, resample=Image.Resampling.BICUBIC)
    tape = tape.crop((0, th // 3, tape.width, tape.height))
    base = img.convert("RGBA")
    base.alpha_composite(tape, ((W - tape.width) // 2, 0))
    return base.convert("RGB")


def _corners(img: Image.Image, dpi: int, color: str) -> None:
    """Cantoneiras de álbum: triângulos nos quatro cantos da foto."""
    d = ImageDraw.Draw(img)
    w, h = img.size
    k = min(_px(9, dpi), round(min(w, h) * 0.18))
    for (x, y), (sx, sy) in (((0, 0), (1, 1)), ((w - 1, 0), (-1, 1)), ((0, h - 1), (1, -1)), ((w - 1, h - 1), (-1, -1))):
        d.polygon([(x, y), (x + sx * k, y), (x, y + sy * k)], fill=color)


def _pattern(size: tuple[int, int], style: PhotoStyle, dpi: int) -> Image.Image:
    """Fundo com estampa (bolinhas, quadriculado ou listras) sobre a cor da moldura."""
    img = Image.new("RGB", size, style.frame_color)
    d = ImageDraw.Draw(img)
    W, H = size
    c = style.pattern_color
    if style.pattern == "dots":
        step, r = _px(7, dpi), _px(0.9, dpi)
        for row, y in enumerate(range(step // 2, H, step)):
            for x in range(step // 2 + (step // 2 if row % 2 else 0), W, step):
                d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    elif style.pattern == "grid":
        step, lw = _px(5, dpi), max(1, _px(0.25, dpi))
        for x in range(0, W, step):
            d.line((x, 0, x, H), fill=c, width=lw)
        for y in range(0, H, step):
            d.line((0, y, W, y), fill=c, width=lw)
    elif style.pattern == "stripes":
        step = _px(8, dpi)
        for x in range(0, W, 2 * step):
            d.rectangle((x, 0, x + step - 1, H), fill=c)
    return img


@dataclass
class Source:
    image: Image.Image
    name: str


def _cell_boxes(style: PhotoStyle, area: tuple[int, int, int, int], dpi: int) -> list[tuple[int, int, int, int, float]]:
    """Caixas (x, y, largura, altura, inclinação) em pixels de cada foto da peça."""
    left, top, right, bottom = area
    iw, ih = right - left, bottom - top
    if style.cells:
        return [(left + round(c.x * iw), top + round(c.y * ih), max(1, round(c.w * iw)), max(1, round(c.h * ih)), c.angle)
                for c in style.cells]
    n = style.photos_per_piece
    gap = _px(style.cell_gap_mm, dpi) if n > 1 else 0
    ch = max(1, (ih - gap * (n - 1)) // n)
    return [(left, top + i * (ch + gap), max(1, iw), ch, 0.0) for i in range(n)]


def render_piece(style: PhotoStyle, cells: list[tuple[PhotoItem, Source]], dpi: int) -> Image.Image:
    """Uma peça inteira (moldura, fotos com efeito, legenda, enfeites) como imagem RGB, no tamanho real em `dpi`."""
    W, H = _px(style.width_mm, dpi), _px(style.height_mm, dpi)
    piece = Image.new("RGB", (W, H), "white")
    radius = _px(style.corner_mm, dpi) if style.shape == "rounded" else 0
    outline = _px0(style.outline_mm, dpi)
    if outline:
        piece.paste(Image.new("RGB", (W, H), style.outline_color), (0, 0), _shape_mask((W, H), style.shape, radius))
    background = _pattern((W, H), style, dpi) if style.pattern != "none" else Image.new("RGB", (W, H), style.frame_color)
    piece.paste(background, (0, 0), _shape_mask((W, H), style.shape, radius, outline))
    left, top = outline + _px0(style.frame_left, dpi), outline + _px0(style.frame_top, dpi)
    right, bottom = W - outline - _px0(style.frame_right, dpi), H - outline - _px0(style.frame_bottom, dpi)
    if style.ornament != "none":
        band = (bottom, H - outline) if style.caption != "none" and H - outline - bottom > 0 else None
        photos = [(x, y, x + w, y + h) for x, y, w, h, _ in _cell_boxes(style, (left, top, right, bottom), dpi)]
        draw_ornaments(piece, style.ornament, style.ornament_colors or [style.pattern_color], style.ornament_density, dpi, band, style.id,
                       photos)
    framed = left > outline or top > outline or right < W - outline or bottom < H - outline
    montage = bool(style.cells)
    border, border_bottom = _px0(style.cell_border_mm, dpi), _px0(style.cell_border_mm + style.cell_border_bottom_mm, dpi)
    for (x, y, cw, ch, angle), (item, src) in zip(_cell_boxes(style, (left, top, right, bottom), dpi), cells):
        pw, ph = max(1, cw - 2 * border), max(1, ch - border - border_bottom)
        photo = _place(src.image, item, (pw, ph), style.fit, style.frame_color)
        photo = apply_grain(apply_vignette(apply_filter(photo, style.filter), style.vignette), style.grain)
        if montage:
            cell_radius = _px(style.corner_mm, dpi) if style.cell_shape == "rounded" else 0
            if border or border_bottom:  # cada foto com a própria borda (Polaroids do mural)
                card = Image.new("RGB", (cw, ch), style.cell_border_color)
                inner = None if style.cell_shape == "rect" else _shape_mask(photo.size, style.cell_shape, max(0, cell_radius - border))
                card.paste(photo, (border, border), inner)  # a foto acompanha a forma da borda
                photo = card
                if style.cell_captions and border_bottom > border:
                    size = min(style.caption_size_mm, (style.cell_border_bottom_mm + style.cell_border_mm) * 0.55)
                    _draw_caption(photo, item.caption, style, dpi, (border, border + ph, cw - border, ch), size)
            if style.cell_corners:
                _corners(photo, dpi, style.cell_corner_color)
            if style.cell_tape:
                photo = _tape(photo, dpi)
            mask = _shape_mask(photo.size, style.cell_shape, cell_radius)
        elif style.shape in ("circle", *POLYGON_SHAPES):
            mask = _shape_mask(photo.size, style.shape, 0)
        elif style.shape == "rounded" and not framed:
            mask = _shape_mask(photo.size, "rounded", max(0, radius - outline))
        else:
            mask = None
        if angle or style.cell_shadow:
            layer = photo.convert("RGBA")
            layer.putalpha(mask or Image.new("L", photo.size, 255))
            if angle:
                layer = layer.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)
            px, py = x + (cw - layer.width) // 2, y + (ch - layer.height) // 2
            if style.cell_shadow:
                blur = _px(1.2, dpi)
                shadow = Image.new("L", (layer.width + 4 * blur, layer.height + 4 * blur), 0)
                shadow.paste(layer.getchannel("A").point(lambda v: v * 0.45), (2 * blur, 2 * blur))
                shadow = shadow.filter(ImageFilter.GaussianBlur(blur))
                off = _px(0.8, dpi)
                piece.paste((0, 0, 0), (px - 2 * blur + off, py - 2 * blur + off), shadow)
            piece.paste(layer, (px, py), layer)
        else:
            piece.paste(photo, (x, y), mask)
    if style.inner_line_mm > 0:
        half = min(left - outline, top - outline, W - outline - right, H - outline - bottom) // 2
        _draw_line(piece, style, dpi, (left - half, top - half, right + half, bottom + half), max(0, radius - outline - half))
    if style.caption != "none" and cells:
        first = cells[0]
        text = {"filename": first[1].name.rsplit(".", 1)[0], "title": style.title_text}.get(style.caption, first[0].caption)
        _draw_caption(piece, text, style, dpi, (left, bottom, right, H - outline))
    return _draw_decor(piece, style, dpi)


# ---------- PDF ----------


def _cut_line(c: canvas.Canvas, style: PhotoStyle, x: float, y: float, w: float, h: float, rotated: bool) -> None:
    radius = style.corner_mm * mm if style.shape == "rounded" else 0
    if style.shape == "circle":
        c.ellipse(x, y, x + w, y + h, stroke=1, fill=0)
    elif style.shape in POLYGON_SHAPES:
        path = c.beginPath()
        for i, (px, py) in enumerate(shape_outline(style.shape)):
            if rotated:  # a peça foi girada 90° para caber mais na folha
                px, py = py, 1 - px
            pt = (x + px * w, y + (1 - py) * h)
            path.moveTo(*pt) if i == 0 else path.lineTo(*pt)
        path.close()
        c.drawPath(path, stroke=1, fill=0)
    elif radius:
        c.roundRect(x, y, w, h, radius, stroke=1, fill=0)
    else:
        c.rect(x, y, w, h, stroke=1, fill=0)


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
                _cut_line(c, style, x, y, pw * mm, ph * mm, layout["rotated"])
                c.setDash()
        if layout["marks"]:
            c.setStrokeColor(HexColor("#000000"))
            c.setLineWidth(0.3)
            for mk in layout["marks"]:
                c.line(mk["x1"] * mm, (PAGE_H - mk["y1"]) * mm, mk["x2"] * mm, (PAGE_H - mk["y2"]) * mm)
        c.showPage()
    c.save()
    return buf.getvalue()
