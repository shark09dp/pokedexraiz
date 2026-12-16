import io
import json
from datetime import UTC, datetime

import pytest

from tests.conftest import create_user

pytestmark = pytest.mark.anyio


async def _catalog_card(card_id: str = "sv1-1") -> str:
    """Carta no catálogo do banco de teste, já com imagem e detalhes (assim nada vai à internet)."""
    from app.db import SessionLocal
    from app.models import CatalogCard, Image, Set

    async with SessionLocal() as s:
        if not await s.get(Set, "sv1"):
            s.add(Set(id="sv1", code="SVI", name_en="Scarlet & Violet", printed_total=198))
            s.add(Image(id="a" * 64, path="a.png", mime="image/png"))
            await s.flush()
        s.add(CatalogCard(id=card_id, set_id="sv1", local_id=card_id.split("-")[1], number_norm=card_id.split("-")[1],
                          name_en="Sprigatito", dex_ids=[906], image_id="a" * 64, detail_synced_at=datetime.now(UTC)))
        await s.commit()
    return card_id


async def _list(client, name: str, kind: str, **extra) -> dict:
    r = await client.post("/api/lists", json={"name": name, "kind": kind, **extra})
    assert r.status_code == 200, r.text
    return r.json()


async def test_bought_creates_copy_in_linked_collection(admin):
    cat = await _catalog_card()
    main = await _list(admin, "Principal", "collection")
    retro = await _list(admin, "Retrô", "collection")
    wish = await _list(admin, "Desejos Retrô", "wishlist", collection_id=retro["id"])
    assert wish["collection_id"] == retro["id"]
    card = (await admin.post(f"/api/lists/{wish['id']}/cards", json={"card_cache_id": cat})).json()
    assert card["in_collection"] is False and card["copies"] == 0

    r = await admin.post(f"/api/cards/{card['id']}/bought", json={
        "paid_price": 12.5, "acquired_at": "2026-12-10", "acquired_from": "Loja X", "condition": "NM", "language": "pt",
    })
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["collection"]["id"] == retro["id"]
    assert out["card"]["in_collection"] is True and out["card"]["status"] == "owned" and out["card"]["copies"] == 1
    copy = out["copy"]
    assert copy["list_id"] == retro["id"] and copy["status"] == "owned"
    assert (copy["paid_price"], copy["acquired_at"], copy["acquired_from"], copy["condition"], copy["language"]) == (
        12.5, "2026-12-10", "Loja X", "NM", "pt")

    await admin.post(f"/api/cards/{card['id']}/bought", json={})  # mais uma cópia
    assert (await admin.get(f"/api/cards/{card['id']}")).json()["copies"] == 2
    lists = {l["name"]: l for l in (await admin.get("/api/lists")).json()}
    assert lists["Retrô"]["count"] == 2 and lists["Principal"]["count"] == 0
    assert main["id"] != retro["id"]


async def test_unlinked_wish_counts_any_collection(admin):
    cat = await _catalog_card()
    await _list(admin, "Principal", "collection")
    retro = await _list(admin, "Retrô", "collection")
    wish = await _list(admin, "Desejos", "wishlist")
    await admin.post(f"/api/lists/{retro['id']}/cards", json={"card_cache_id": cat})
    card = (await admin.post(f"/api/lists/{wish['id']}/cards", json={"card_cache_id": cat})).json()
    assert card["in_collection"] is True and card["copies"] == 1

    # ligada a outra coleção, onde a carta não está: deixa de contar
    linked = await admin.patch(f"/api/lists/{wish['id']}", json={"collection_id": (await _list(admin, "Kanto", "collection"))["id"]})
    assert linked.status_code == 200
    assert (await admin.get(f"/api/cards/{card['id']}")).json()["in_collection"] is False


async def test_collection_link_validation(admin, make_client):
    plain = await _list(admin, "Desejos", "wishlist")
    coll = await _list(admin, "Principal", "collection")
    r = await admin.post("/api/lists", json={"name": "x", "kind": "wishlist", "collection_id": plain["id"]})
    assert r.status_code == 422
    r = await admin.patch(f"/api/lists/{coll['id']}", json={"collection_id": coll["id"]})
    assert r.status_code == 200 and r.json()["collection_id"] is None  # coleção não se liga a outra

    bia = await create_user(admin, make_client, "bia@example.com")
    r = await bia.post("/api/lists", json={"name": "y", "kind": "wishlist", "collection_id": coll["id"]})
    assert r.status_code == 404

    # coleção que deixa de ser coleção desfaz os vínculos
    wish = await _list(admin, "Ligada", "wishlist", collection_id=coll["id"])
    await admin.patch(f"/api/lists/{coll['id']}", json={"kind": "custom"})
    assert (await admin.get(f"/api/lists/{wish['id']}")).json()["list"]["collection_id"] is None


async def test_copy_details_and_backup_roundtrip(admin):
    cat = await _catalog_card()
    coll = await _list(admin, "Principal", "collection")
    wish = await _list(admin, "Desejos", "wishlist", collection_id=coll["id"])
    copy = (await admin.post(f"/api/lists/{coll['id']}/cards", json={"card_cache_id": cat})).json()
    r = await admin.patch(f"/api/cards/{copy['id']}", json={"condition": "LP", "finish": "reverse", "grade_company": "PSA", "grade": "9",
                                                            "acquired_at": "2025-01-02"})
    assert r.status_code == 200 and r.json()["condition"] == "LP" and r.json()["grade"] == "9"
    assert (await admin.patch(f"/api/cards/{copy['id']}", json={"condition": "novo"})).status_code == 422
    another = (await admin.post(f"/api/cards/{copy['id']}/copy", json={"list_id": coll["id"]})).json()
    assert another["condition"] == "LP" and another["copies"] == 2

    backup = (await admin.get("/api/export")).content
    restored = await admin.post("/api/import/backup", files={"file": ("b.json", io.BytesIO(backup), "application/json")})
    assert restored.status_code == 200, restored.text
    lists = {l["name"]: l for l in (await admin.get("/api/lists")).json()}
    assert lists["Desejos"]["collection_id"] == lists["Principal"]["id"]
    cards = (await admin.get(f"/api/lists/{lists['Principal']['id']}")).json()["cards"]
    assert {(c["condition"], c["acquired_at"]) for c in cards} == {("LP", "2025-01-02")}
    assert json.loads(backup)["lists"][1]["collection_index"] == 0
    assert wish["id"] not in {l["id"] for l in lists.values()}
