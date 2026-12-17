"""Estúdio de fotos: folha, efeitos, sessões e PDF."""

import io
import json
import time

import pytest
from PIL import Image

from app.photos import GROUPS, STYLES, STYLES_BY_ID, PhotoItem, PhotoStyle, Source, compute_photo_layout, pieces_of, render_photo_pdf, render_piece
from tests.conftest import create_user

EXPECTED_PER_PAGE = {
    # ímãs
    "ima-quadrado": 20, "ima-retangular": 16, "ima-mini": 35, "ima-grande": 8, "ima-redondo": 15, "ima-coracao": 15,
    "ima-hexagono": 15, "ima-moldura-colorida": 12, "ima-classico": 9, "ima-polaroid": 12, "ima-legenda": 16, "ima-selo": 12,
    "ima-4-fotos": 12,
    # instantâneas
    "polaroid": 4, "polaroid-fita": 4, "instax": 10, "instax-square": 6, "instax-wide": 4,
    # montagens
    "mont-10x15-2": 2, "mont-10x15-4": 2, "mont-10x15-destaque": 2, "mont-filme": 6, "cabine": 6, "mont-a4-grade": 1,
    "mont-a4-destaque": 1, "mont-a4-mosaico": 1, "mont-a4-titulo": 1, "mont-a4-mural": 1,
    # álbuns
    "album-a4-classico": 1, "album-a4-preto": 1, "album-a4-scrapbook": 1, "album-a4-moderno": 1, "album-a4-viagem": 1,
    "album-a4-bebe": 1, "album-a4-circulos": 1, "album-a4-revista": 1, "album-paisagem-panorama": 1, "album-paisagem-galeria": 1,
    "album-20-4": 1, "album-20-destaque": 1, "album-20-9": 1, "album-14-1": 2, "album-14-4": 2, "album-a5-2": 2, "album-a5-3": 2,
    # álbuns temáticos: uma página A4 por folha
    **{sid: 1 for sid in ("tema-formatura", "tema-casamento", "tema-aliancas", "tema-aniversario", "tema-infantil", "tema-15-anos",
                          "tema-cha-bebe", "tema-natal", "tema-reveillon", "tema-maes", "tema-pais", "tema-namorados", "tema-junina",
                          "tema-pascoa", "tema-pet")},
    # retrô, adesivos, revelação, papelaria
    "retro": 6, "sepia-antiga": 4, "pb-classico": 6, "lomo": 12,
    "adesivo-redondo": 15, "adesivo-oval": 18, "adesivo-coracao": 15, "adesivo-estrela": 15, "adesivo-contorno": 15,
    "foto-10x15": 2, "foto-13x18": 2, "foto-3x4": 36,
    "carta-tcg": 9, "postal": 4, "marcador": 8, "contato": 35,
}


def _jpeg(w: int = 400, h: int = 300, color=(200, 40, 40), orientation: int | None = None) -> bytes:
    img = Image.new("RGB", (w, h), color)
    img.paste((20, 120, 220), (0, 0, w // 2, h))
    out = io.BytesIO()
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        img.save(out, "JPEG", exif=exif)
    else:
        img.save(out, "JPEG")
    return out.getvalue()


def test_every_style_fills_the_sheet_as_documented():
    assert set(EXPECTED_PER_PAGE) == set(STYLES_BY_ID)
    for sid, expected in EXPECTED_PER_PAGE.items():
        layout = compute_photo_layout(STYLES_BY_ID[sid])
        assert layout["per_page"] == expected, sid
        assert not layout["warnings"], sid
        for slot in layout["slots"]:  # tudo dentro da folha
            assert 0 <= slot["x"] and slot["x"] + layout["piece"]["width"] <= 210.001
            assert 0 <= slot["y"] and slot["y"] + layout["piece"]["height"] <= 297.001


def test_layout_rotates_when_more_fit_and_warns_when_nothing_fits():
    style = STYLES_BY_ID["foto-10x15"].model_copy(update={"width_mm": 150, "height_mm": 100})
    assert compute_photo_layout(style)["per_page"] == 2
    big = STYLES_BY_ID["foto-10x15"].model_copy(update={"width_mm": 200, "height_mm": 287, "margin_mm": 10})
    assert compute_photo_layout(big)["per_page"] == 0 and compute_photo_layout(big)["warnings"]


def test_piece_has_real_size_frame_and_effects():
    src = Source(Image.open(io.BytesIO(_jpeg())).convert("RGB"), "praia.jpg")
    polaroid = render_piece(STYLES_BY_ID["polaroid"], [(PhotoItem(photo_id="a", caption="Férias"), src)], 300)
    assert polaroid.size == (round(88 / 25.4 * 300), round(107 / 25.4 * 300))
    assert polaroid.getpixel((10, 10)) == (251, 250, 247)  # moldura
    sticker = render_piece(STYLES_BY_ID["adesivo-redondo"], [(PhotoItem(photo_id="a"), src)], 100)
    assert sticker.getpixel((1, 1)) == (255, 255, 255)  # fora do círculo: papel
    bw = render_piece(STYLES_BY_ID["pb-classico"], [(PhotoItem(photo_id="a"), src)], 60)
    r, g, b = bw.getpixel((bw.width // 2, bw.height // 2))
    assert r == g == b
    strip = STYLES_BY_ID["cabine"]
    assert [len(p) for p in pieces_of(strip, [PhotoItem(photo_id="a", copies=5), PhotoItem(photo_id="b", copies=2)])] == [4, 3]


def test_crop_offset_moves_the_photo():
    src = Source(Image.open(io.BytesIO(_jpeg(400, 200))).convert("RGB"), "x.jpg")  # metade esquerda azul
    style = STYLES_BY_ID["foto-3x4"]
    left = render_piece(style, [(PhotoItem(photo_id="a", offset_x=-1), src)], 60)
    right = render_piece(style, [(PhotoItem(photo_id="a", offset_x=1), src)], 60)
    assert left.getpixel((left.width // 2, 5))[2] > 150 and right.getpixel((right.width // 2, 5))[0] > 150



def test_styles_are_grouped_and_montage_cells_stay_inside():
    assert GROUPS[0] == "Ímãs de geladeira" and "Montagens" in GROUPS
    assert all(s.group in GROUPS for s in STYLES)
    for s in STYLES:
        assert s.photos_per_piece == (len(s.cells) or s.photos_per_piece)
        for c in s.cells:
            assert c.x + c.w <= 1.0001 and c.y + c.h <= 1.0001, s.id
    assert PhotoStyle(cells=[{"x": 0, "y": 0, "w": 0.5, "h": 1}, {"x": 0.5, "y": 0, "w": 0.5, "h": 1}]).photos_per_piece == 2


def _photo(color) -> Source:
    return Source(Image.new("RGB", (300, 200), color), "x.jpg")


def test_montage_puts_each_photo_in_its_cell():
    style = STYLES_BY_ID["mont-10x15-4"]
    colors = [(250, 0, 0), (0, 250, 0), (0, 0, 250), (250, 250, 0)]
    img = render_piece(style, [(PhotoItem(photo_id=str(i)), _photo(c)) for i, c in enumerate(colors)], 60)
    w, h = img.size
    for (fx, fy), color in zip([(0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)], colors):
        assert img.getpixel((int(w * fx), int(h * fy))) == color
    assert img.getpixel((1, 1)) == (255, 255, 255)  # borda branca
    mural = render_piece(STYLES_BY_ID["mont-a4-mural"], [(PhotoItem(photo_id="a"), _photo((0, 0, 250)))] * 6, 40)
    assert mural.getpixel((3, 3)) == (217, 196, 160)  # fundo kraft


def test_shapes_frames_and_decorations():
    red = _photo((250, 0, 0))
    heart = render_piece(STYLES_BY_ID["ima-coracao"], [(PhotoItem(photo_id="a"), red)], 100)
    assert heart.getpixel((heart.width // 2, 2)) == (255, 255, 255)  # vão entre as duas curvas do coração
    assert heart.getpixel((heart.width // 2, heart.height // 2))[0] > 200
    star = compute_photo_layout(STYLES_BY_ID["adesivo-estrela"])
    assert len(star["outline"]) == 10 and compute_photo_layout(STYLES_BY_ID["ima-quadrado"])["outline"] == []
    outline = render_piece(STYLES_BY_ID["adesivo-contorno"], [(PhotoItem(photo_id="a"), red)], 100)
    assert outline.getpixel((outline.width // 2, 2)) == (245, 158, 11)  # contorno laranja
    classic = render_piece(STYLES_BY_ID["ima-classico"], [(PhotoItem(photo_id="a"), red)], 100)
    line_y = round(3.5 / 25.4 * 100)  # filete no meio da borda de 7 mm
    assert classic.getpixel((classic.width // 2, line_y)) == (161, 98, 7)
    film = render_piece(STYLES_BY_ID["mont-filme"], [(PhotoItem(photo_id="a"), red)] * 4, 100)
    top_band = [film.getpixel((x, round(3.5 / 25.4 * 100))) for x in range(film.width)]
    assert (24, 24, 27) in top_band and (244, 244, 245) in top_band  # negativo com furos
    for sid, n in (("ima-coracao", 1), ("mont-a4-mural", 6), ("ima-selo", 1)):  # corte em forma e montagem no PDF
        assert render_photo_pdf(STYLES_BY_ID[sid], [[(PhotoItem(photo_id="a"), red)] * n]).startswith(b"%PDF")


def test_album_pages_corners_pattern_captions_and_title():
    red = _photo((250, 0, 0))
    classic = render_piece(STYLES_BY_ID["album-a4-classico"], [(PhotoItem(photo_id="a"), red)] * 6, 40)
    corner = round(10 / 25.4 * 40) + 1  # primeira foto começa depois da moldura de 10 mm
    assert classic.getpixel((corner, corner)) == (39, 39, 42)  # cantoneira escura
    assert classic.getpixel((3, 3)) == (245, 239, 226)  # fundo creme
    dots = render_piece(STYLES_BY_ID["album-a4-bebe"], [(PhotoItem(photo_id="a"), red)] * 4, 40)
    assert (251, 207, 232) in {dots.getpixel((x, y)) for x in range(0, 30) for y in range(0, 30)}  # bolinhas
    landscape = compute_photo_layout(STYLES_BY_ID["album-paisagem-panorama"])
    assert landscape["rotated"] and landscape["per_page"] == 1  # A4 deitado gira para caber

    title = STYLES_BY_ID["album-a5-2"].model_copy(update={"title_text": "Fim de semana"})
    with_title = render_piece(title, [(PhotoItem(photo_id="a", caption="ignorada"), red)] * 2, 100)
    no_title = render_piece(title.model_copy(update={"title_text": ""}), [(PhotoItem(photo_id="a", caption="ignorada"), red)] * 2, 100)
    assert with_title.tobytes() != no_title.tobytes()  # o título vem do estilo, não da legenda da foto
    viagem = STYLES_BY_ID["album-a4-viagem"].model_copy(update={"title_text": ""})
    with_caps = render_piece(viagem, [(PhotoItem(photo_id="a", caption="Praia"), red)] * 4, 40)
    without = render_piece(viagem, [(PhotoItem(photo_id="a"), red)] * 4, 40)
    assert with_caps.tobytes() != without.tobytes()  # legenda embaixo de cada foto


def test_theme_ornaments_are_stable_and_stay_off_the_photos():
    red = _photo((250, 0, 0))
    for sid in ("tema-aniversario", "tema-natal", "tema-formatura", "tema-infantil", "tema-junina", "tema-pet"):
        style = STYLES_BY_ID[sid]
        cells = [(PhotoItem(photo_id="a"), red)] * style.photos_per_piece
        first, again = render_piece(style, cells, 40), render_piece(style, cells, 40)
        assert first.tobytes() == again.tobytes(), sid  # semente fixa: a prévia e o PDF saem iguais
        plain = render_piece(style.model_copy(update={"ornament": "none"}), cells, 40)
        assert first.tobytes() != plain.tobytes(), sid  # o tema desenha alguma coisa
    natal = STYLES_BY_ID["tema-natal"]
    img = render_piece(natal, [(PhotoItem(photo_id="a"), red)] * 6, 60)
    x = round((10 + 180 / 4) / 25.4 * 60)
    y = round((10 + 245 / 6) / 25.4 * 60)
    assert img.getpixel((x, y)) == (250, 0, 0)  # centro da primeira foto sem floco de neve por cima
    serif = STYLES_BY_ID["tema-casamento"]
    assert serif.caption_font == "serif"
    other = serif.model_copy(update={"caption_font": "sans"})
    one = render_piece(serif, [(PhotoItem(photo_id="a"), red)] * 3, 60)
    two = render_piece(other, [(PhotoItem(photo_id="a"), red)] * 3, 60)
    assert one.tobytes() != two.tobytes()  # letra com serifa no título


@pytest.mark.anyio
async def test_session_upload_preview_and_pdf(admin, make_client):
    r = await admin.post("/api/photos/sessions")
    assert r.status_code == 201
    sid = r.json()["id"]
    r = await admin.post(f"/api/photos/sessions/{sid}/photos", files={"file": ("celular.jpg", _jpeg(400, 300, orientation=6), "image/jpeg")})
    assert r.status_code == 201, r.text
    photo = r.json()
    assert (photo["width"], photo["height"]) == (300, 400)  # girada pela orientação do celular
    assert (await admin.post(f"/api/photos/sessions/{sid}/photos", files={"file": ("nota.txt", b"oi", "text/plain")})).status_code == 422
    assert (await admin.post(f"/api/photos/sessions/{sid}/photos", files={"file": ("quebrada.jpg", b"nada", "image/jpeg")})).status_code == 422
    assert [p["id"] for p in (await admin.get(f"/api/photos/sessions/{sid}")).json()["photos"]] == [photo["id"]]

    styles = (await admin.get("/api/photos/styles")).json()["styles"]
    ima = next(s for s in styles if s["id"] == "ima-quadrado")
    assert ima["per_page"] == 20
    r = await admin.post("/api/photos/piece", json={"session_id": sid, "style": ima, "items": [{"photo_id": photo["id"]}], "dpi": 50})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(r.content)).size == (round(50 / 25.4 * 50), round(50 / 25.4 * 50))

    r = await admin.post("/api/photos/pdf", json={"session_id": sid, "style": ima, "items": [{"photo_id": photo["id"], "copies": 21}]})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.content.count(b"/Type /Page\n") + r.content.count(b"/Type /Page ") >= 2 or b"/Count 2" in r.content

    other = await create_user(admin, make_client, "eva@example.com")
    assert (await other.get(f"/api/photos/sessions/{sid}")).status_code == 404
    assert (await other.post("/api/photos/piece", json={"session_id": sid, "style": ima, "items": [{"photo_id": photo["id"]}]})).status_code == 404

    assert (await admin.delete(f"/api/photos/sessions/{sid}")).status_code == 204
    assert (await admin.get(f"/api/photos/sessions/{sid}")).status_code == 404


@pytest.mark.anyio
async def test_old_sessions_are_cleaned(admin):
    from app import photo_sessions

    sid = (await admin.post("/api/photos/sessions")).json()["id"]
    meta = photo_sessions.base_dir() / "1" / sid / "session.json"
    meta.write_text(json.dumps({"created_at": time.time() - 25 * 3600}), "utf-8")
    assert photo_sessions.cleanup() >= 1
    assert (await admin.get(f"/api/photos/sessions/{sid}")).status_code == 404


@pytest.mark.anyio
async def test_photo_presets_are_separate_from_card_presets(admin):
    style = (await admin.get("/api/photos/styles")).json()["styles"][0]
    r = await admin.post("/api/photos/presets", json={"name": "Meu ímã sépia", "style": {**style, "filter": "sepia"}})
    assert r.status_code == 201 and r.json()["style"]["filter"] == "sepia"
    assert [p["name"] for p in (await admin.get("/api/photos/presets")).json()] == ["Meu ímã sépia"]
    assert (await admin.get("/api/print/presets")).json() == []
    assert (await admin.delete(f"/api/photos/presets/{r.json()['id']}")).status_code == 204
    assert (await admin.get("/api/photos/presets")).json() == []
