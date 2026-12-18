import pytest

from app.suggestions import card_style, era_of
from tests.conftest import create_user
from tests.test_collections import _list


def test_card_style_and_era():
    assert card_style("Illustration rare", "Dragonair") == "illustration"
    assert card_style("Special Illustration Rare", "Mega Dragonite ex") == "illustration"
    assert card_style("Rare Ultra", "Dragonite V") == "fullart"
    assert card_style("Rare Holo V", "Dragonite V") == "ex"
    assert card_style(None, "Mewtwo ex") == "ex"
    assert card_style("Shiny Rare", "Gengar") == "shiny"
    assert card_style("Rare Holo", "Dragonite") == "holo"
    assert card_style("Common", "Dratini") is None
    assert (era_of("1999-01-09"), era_of("2010-05-01"), era_of("2023-03-31"), era_of(None)) == ("classic", "middle", "modern", "modern")


@pytest.fixture
def no_jobs(monkeypatch):
    from app import pipelines

    started: list[str] = []
    monkeypatch.setattr(pipelines, "start", lambda kind, meta=None: started.append(kind))
    return started


async def _dragon_catalog() -> None:
    """Família do Dratini na Pokédex e algumas cartas no catálogo (nada vai à internet)."""
    from datetime import UTC, datetime

    from app.db import SessionLocal
    from app.models import CatalogCard, Image, Set, Species

    async with SessionLocal() as s:
        s.add_all([
            Species(dex=147, name="Dratini", generation=1, types=["dragon"], evolution_chain=76),
            Species(dex=148, name="Dragonair", generation=1, types=["dragon"], evolution_chain=76, evolves_from=147),
            Species(dex=149, name="Dragonite", generation=1, types=["dragon", "flying"], evolution_chain=76, evolves_from=148),
            Set(id="sv3.5", code="MEW", name_en="151", release_date="2023-09-22"),
            Set(id="base3", code="FO", name_en="Fossil", release_date="1999-10-10"),
            Image(id="b" * 64, path="b.png", mime="image/png"),
        ])
        await s.flush()
        cards = [
            ("sv3.5-147", "Dratini", [147], "Common", "sv3.5"),
            ("sv3.5-181", "Dragonair", [148], "Illustration rare", "sv3.5"),
            ("sv3.5-149", "Dragonite", [149], "Rare", "sv3.5"),
            ("sv3.5-201", "Dragonite ex", [149], "Special Illustration Rare", "sv3.5"),
            ("sv3.5-202", "Dragonite", [149], "Illustration rare", "sv3.5"),
            ("sv3.5-203", "Dragonite", [149], "Illustration rare", "sv3.5"),
            ("base3-4", "Dragonite", [149], "Rare Holo", "base3"),
            ("base3-50", "Dratini", [147], "Common", "base3"),
        ]
        for cid, name, dex, rarity, set_id in cards:  # com imagem e detalhes: adicionar à lista não vai à internet
            s.add(CatalogCard(id=cid, set_id=set_id, local_id=cid.split("-")[1], number_norm=cid.split("-")[1],
                              name_en=name, dex_ids=dex, rarity=rarity, image_id="b" * 64, detail_synced_at=datetime.now(UTC)))
        await s.commit()


@pytest.mark.anyio
async def test_taste_validation_and_me(admin, no_jobs):
    await _dragon_catalog()
    assert (await admin.get("/api/me/taste")).json() == {"taste": None}
    for bad in ({"favorites": []}, {"favorites": [1, 2, 3, 4]}, {"favorites": [149, 149]}, {"favorites": [0]},
                {"favorites": [149], "types": ["laser"]}, {"favorites": [149], "generations": [10]}):
        assert (await admin.put("/api/me/taste", json=bad)).status_code == 422, bad

    r = await admin.put("/api/me/taste", json={"favorites": [149, 147], "styles": ["illustration"], "accent_from_favorite": True})
    assert r.status_code == 200, r.text
    assert r.json()["accent_type"] == "dragon"
    assert no_jobs == ["taste"]
    me = (await admin.get("/api/auth/me")).json()
    assert me["favorites"] == [149, 147] and me["accent_type"] == "dragon"
    assert (await admin.get("/api/me/taste")).json()["taste"]["styles"] == ["illustration"]

    r = await admin.put("/api/me/taste", json={"favorites": [149]})  # sem a cor do favorito: volta ao padrão
    assert r.json()["accent_type"] is None


@pytest.mark.anyio
async def test_suggestions_and_apply(admin, make_client, no_jobs):
    await _dragon_catalog()
    col = await _list(admin, "Principal", "collection")
    assert (await admin.get("/api/suggestions")).json() == {"taste": None, "suggestions": []}
    r = await admin.post("/api/suggestions/apply", json={"items": [{"key": "fav:149"}]})
    assert r.status_code == 422  # sem favoritos ainda

    await admin.post(f"/api/lists/{col['id']}/cards", json={"card_cache_id": "sv3.5-147"})  # já tenho um Dratini
    await admin.put("/api/me/taste", json={"favorites": [149], "styles": ["illustration"]})
    data = (await admin.get("/api/suggestions")).json()
    by_key = {s["key"]: s for s in data["suggestions"]}
    fav = by_key["fav:149"]
    assert fav["title"] == "Dragonite: artes ilustradas"
    assert {c["id"] for c in fav["cards"]} == {"sv3.5-201", "sv3.5-202", "sv3.5-203"} and fav["count"] == 3
    line = by_key["line:149"]
    assert "sv3.5-181" in {c["id"] for c in line["cards"]} and "Dratini → Dragonair → Dragonite" in line["title"]
    assert "sv3.5-147" not in {c["id"] for c in line["cards"]}  # o Dratini que já tenho fica de fora
    assert by_key["dex:1"]["title"] == "Pokédex de Kanto: os 2 que faltam"  # Dratini já está na coleção
    assert by_key["dex:1"]["dex_slots"] == "1-151"

    r = await admin.post("/api/suggestions/apply", json={
        "collection_id": col["id"],
        "items": [{"key": "fav:149", "exclude": ["sv3.5-203"]}, {"key": "dex:1", "create_collection": True}],
    })
    assert r.status_code == 200, r.text
    made = r.json()["lists"]
    assert made[0]["count"] == 2 and made[0]["collection_id"] == col["id"]
    lists = {l["id"]: l for l in (await admin.get("/api/lists")).json()}
    assert lists[made[0]["id"]]["kind"] == "wishlist" and lists[made[0]["id"]]["count"] == 2
    new_col = lists[made[1]["collection_id"]]
    assert new_col["kind"] == "collection" and new_col["dex_slots"] == "1-151"
    assert no_jobs[-2:] == ["images", "sprites"]

    assert (await admin.post("/api/suggestions/apply", json={"items": [{"key": "nada"}]})).status_code == 404
    other = await create_user(admin, make_client, "outra@example.com")
    await other.put("/api/me/taste", json={"favorites": [149]})
    r = await other.post("/api/suggestions/apply", json={"collection_id": col["id"], "items": [{"key": "fav:149"}]})
    assert r.status_code == 404  # coleção de outra pessoa
