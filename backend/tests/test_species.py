import pytest
from PIL import Image as PILImage

from app.species import format_slots, generation_dexes, parse_slots
from tests.conftest import create_user
from tests.test_collections import _catalog_card, _list


def test_parse_and_format_slots():
    assert parse_slots("151-1, 25 25") == list(range(1, 152))
    assert parse_slots("") == []
    assert format_slots(parse_slots("1-3; 25,7-9")) == "1-3, 7-9, 25"
    for bad in ("abc", "0-5", "1-2000", "1--3"):
        with pytest.raises(ValueError):
            parse_slots(bad)


def test_generation_dexes():
    assert generation_dexes([1]) == list(range(1, 152))
    assert len(generation_dexes([1, 9])) == 151 + 120
    assert generation_dexes([42]) == []


@pytest.fixture
def no_jobs(monkeypatch):
    """Ligar a faixa dispara o download dos sprites; nos testes só registra a chamada."""
    from app import pipelines

    started: list[str] = []
    monkeypatch.setattr(pipelines, "start", lambda kind, meta=None: started.append(kind))
    return started


@pytest.mark.anyio
async def test_dex_slots_only_on_collections(admin, no_jobs):
    col = await _list(admin, "Principal", "collection", dex_slots="151-1, 25")
    assert col["dex_slots"] == "1-151"
    assert no_jobs == ["sprites"]

    r = await admin.post("/api/lists", json={"name": "Desejos", "kind": "wishlist", "dex_slots": "1-9"})
    assert r.status_code == 422

    for bad in ("abc", "0-3", "1-5000"):
        r = await admin.patch(f"/api/lists/{col['id']}", json={"dex_slots": bad})
        assert r.status_code == 422, bad

    r = await admin.patch(f"/api/lists/{col['id']}", json={"dex_slots": "1-9"})
    assert r.json()["dex_slots"] == "1-9"
    r = await admin.patch(f"/api/lists/{col['id']}", json={"name": "Outro nome"})
    assert r.json()["dex_slots"] == "1-9"  # sem o campo, a faixa fica
    assert no_jobs == ["sprites", "sprites"]  # renomear não baixa de novo

    r = await admin.patch(f"/api/lists/{col['id']}", json={"kind": "wishlist"})
    assert r.json()["dex_slots"] is None  # deixou de ser coleção
    r = await admin.patch(f"/api/lists/{col['id']}", json={"kind": "collection", "dex_slots": ""})
    assert r.json()["dex_slots"] is None


@pytest.mark.anyio
async def test_species_endpoint(admin):
    from app.db import SessionLocal
    from app.models import Species

    async with SessionLocal() as s:
        s.add(Species(dex=147, name="Dratini"))
        await s.commit()
    data = (await admin.get("/api/species")).json()
    assert len(data["species"]) == 1025
    assert len(data["generations"]) == 9
    dratini = data["species"][146]
    assert (dratini["dex"], dratini["name"], dratini["generation"]) == (147, "Dratini", 1)
    assert data["species"][905]["generation"] == 9


@pytest.mark.anyio
async def test_labels_pdf(admin, make_client, monkeypatch, tmp_path):
    from app import species
    from app.db import SessionLocal
    from app.models import Species

    async def no_download(dexes, job=None):
        return {"names": 0, "sprites": 0, "missing": 0}

    monkeypatch.setattr(species, "ensure", no_download)
    monkeypatch.setattr(species, "sprite_path", lambda dex: tmp_path / f"{dex}.png")
    PILImage.new("RGBA", (96, 96), (0, 0, 0, 0)).save(tmp_path / "907.png")
    async with SessionLocal() as s:
        s.add_all([Species(dex=906, name="Sprigatito"), Species(dex=907, name="Floragato")])
        await s.commit()

    col = await _list(admin, "Principal", "collection")
    cat = await _catalog_card()  # Sprigatito, nº 906 (9ª geração)
    assert (await admin.post(f"/api/lists/{col['id']}/cards", json={"card_cache_id": cat})).status_code == 200

    r = await admin.post("/api/print/labels", json={"generations": [9]})
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF") and r.content.count(b"/Type /Page\n") == 14  # 120 etiquetas, 9 por folha

    r = await admin.post("/api/print/labels", json={"generations": [9], "missing_in": col["id"]})
    assert r.status_code == 200 and r.content.count(b"/Type /Page\n") == 14  # 119 etiquetas

    assert (await admin.post("/api/print/labels", json={"generations": [42]})).status_code == 422
    assert (await admin.post("/api/print/labels", json={"generations": []})).status_code == 422

    # impressão da lista com os espaços vazios na ordem da Pokédex
    card_id = (await admin.get(f"/api/lists/{col['id']}")).json()["cards"][0]["id"]
    items = [{"card_id": card_id}, {"dex": 907}] + [{"dex": d} for d in range(908, 917)]
    r = await admin.post("/api/print/pdf", json={"items": items})
    assert r.status_code == 200, r.text
    assert r.content.count(b"/Type /Page\n") == 2  # 1 carta + 10 espaços, 9 por folha
    assert (await admin.post("/api/print/pdf", json={"items": [{"card_id": card_id, "dex": 907}]})).status_code == 422
    assert (await admin.post("/api/print/pdf", json={"items": [{"dex": 2000}]})).status_code == 422

    other = await create_user(admin, make_client, "outra@example.com")
    r = await other.post("/api/print/labels", json={"generations": [9], "missing_in": col["id"]})
    assert r.status_code == 404
    r = await other.post("/api/print/pdf", json={"items": [{"card_id": card_id}, {"dex": 907}]})
    assert r.status_code == 200 and r.content.count(b"/Type /Page\n") == 1  # a carta alheia fica de fora


def test_species_matcher():
    from app.species import SpeciesMatcher

    m = SpeciesMatcher({29: "Nidoran♀", 83: "Farfetch’d", 122: "Mr. Mime", 150: "Mewtwo", 151: "Mew", 25: "Pikachu",
                        644: "Zekrom", 474: "Porygon-Z", 137: "Porygon"})
    assert m.find("Team Rocket's Mewtwo ex") == [150]
    assert m.find("Mew ex") == [151]
    assert m.find("Nidoran ♀") == [29]
    assert m.find("Farfetch'd") == [83]
    assert m.find("Mr. Mime") == [122]
    assert m.find("Pikachu & Zekrom-GX") == [25, 644]
    assert m.find("Porygon-Z") == [474]
    assert m.find("Professor's Research") == []
