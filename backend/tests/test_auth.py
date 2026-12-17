import pytest
from sqlalchemy import select

from tests.conftest import create_user

pytestmark = pytest.mark.anyio


async def test_first_access_creates_admin_and_claims_existing_lists(make_client, database):
    from app.db import SessionLocal
    from app.models import CardList

    async with SessionLocal() as s:  # lista do seed, criada antes de existir usuário
        s.add(CardList(name="Seed", slug="seed", kind="collection"))
        await s.commit()

    client = make_client()
    assert (await client.get("/api/auth/status")).json() == {"needs_setup": True, "setup_code_required": False}
    r = await client.post("/api/auth/setup", json={"name": "Dono", "email": "Dono@Example.com", "password": "senha-forte-1"})
    assert r.status_code == 201
    assert r.json()["role"] == "admin" and r.json()["email"] == "dono@example.com"
    lists = (await client.get("/api/lists")).json()
    assert [l["name"] for l in lists] == ["Seed"]

    again = await make_client().post("/api/auth/setup", json={"name": "Outro", "email": "o@example.com", "password": "senha-forte-1"})
    assert again.status_code == 409
    async with SessionLocal() as s:
        assert (await s.scalar(select(CardList.owner_id))) == r.json()["id"]


async def test_data_routes_require_login(make_client, admin):
    anon = make_client()
    for path in ("/api/lists", "/api/stats", "/api/pending", "/api/print/presets", "/api/import/runs", "/api/jobs"):
        assert (await anon.get(path)).status_code == 401, path
    assert (await anon.get("/api/health")).status_code == 200


async def test_login_is_rate_limited(make_client, admin):
    client = make_client()
    for _ in range(5):
        assert (await client.post("/api/auth/login", json={"email": "admin@example.com", "password": "errada-123"})).status_code == 401
    r = await client.post("/api/auth/login", json={"email": "admin@example.com", "password": "senha-forte-1"})
    assert r.status_code == 429


async def test_temporary_password_must_be_changed(admin, make_client):
    r = await admin.post("/api/admin/users", json={"name": "Ana", "email": "ana@example.com"})
    temp = r.json()["temporary_password"]
    ana = make_client()
    assert (await ana.post("/api/auth/login", json={"email": "ana@example.com", "password": temp})).status_code == 200
    assert (await ana.get("/api/auth/me")).json()["must_change_password"] is True
    assert (await ana.get("/api/lists")).status_code == 403
    r = await ana.post("/api/auth/password", json={"current_password": temp, "new_password": "nova-senha-1"})
    assert r.status_code == 200
    assert (await ana.get("/api/lists")).status_code == 200


async def test_users_only_see_their_own_lists(admin, make_client):
    mine = (await admin.post("/api/lists", json={"name": "Do admin", "kind": "wishlist"})).json()
    card = (await admin.post(f"/api/lists/{mine['id']}/cards", json={"display_name": "Pikachu"})).json()
    bia = await create_user(admin, make_client, "bia@example.com")

    assert (await bia.get("/api/lists")).json() == []
    assert (await bia.get(f"/api/lists/{mine['id']}")).status_code == 404
    assert (await bia.patch(f"/api/lists/{mine['id']}", json={"name": "x"})).status_code == 404
    assert (await bia.get(f"/api/cards/{card['id']}")).status_code == 404
    assert (await bia.patch(f"/api/cards/{card['id']}", json={"notes": "x"})).status_code == 404
    assert (await bia.delete(f"/api/cards/{card['id']}")).status_code == 404
    assert (await bia.post("/api/cards/by-ids", json=[card["id"]])).json() == []

    own = (await bia.post("/api/lists", json={"name": "Da Bia"})).json()
    assert (await bia.post(f"/api/cards/{card['id']}/copy", json={"list_id": own["id"]})).status_code == 404
    assert (await admin.post(f"/api/cards/{card['id']}/copy", json={"list_id": own["id"]})).status_code == 404
    assert [l["name"] for l in (await admin.get("/api/lists")).json()] == ["Do admin"]


async def test_admin_area_and_last_admin(admin, make_client):
    bia = await create_user(admin, make_client, "bia@example.com")
    assert (await bia.get("/api/admin/users")).status_code == 403
    assert (await bia.post("/api/jobs/sync")).status_code == 403

    users = (await admin.get("/api/admin/users")).json()
    me = next(u for u in users if u["email"] == "admin@example.com")
    r = await admin.put(f"/api/admin/users/{me['id']}", json={"name": "Admin", "role": "user", "is_active": True})
    assert r.status_code == 409
    assert (await admin.delete(f"/api/admin/users/{me['id']}")).status_code == 409


async def test_deactivating_and_reset_drop_sessions(admin, make_client):
    bia = await create_user(admin, make_client, "bia@example.com")
    bia_id = next(u["id"] for u in (await admin.get("/api/admin/users")).json() if u["email"] == "bia@example.com")
    assert (await bia.get("/api/lists")).status_code == 200

    await admin.post(f"/api/admin/users/{bia_id}/revoke-sessions")
    assert (await bia.get("/api/lists")).status_code == 401

    r = await admin.post(f"/api/admin/users/{bia_id}/reset-password")
    temp = r.json()["temporary_password"]
    assert (await bia.post("/api/auth/login", json={"email": "bia@example.com", "password": temp})).status_code == 200
    await admin.put(f"/api/admin/users/{bia_id}", json={"name": "Bia", "role": "user", "is_active": False})
    assert (await bia.get("/api/auth/me")).status_code == 401
    assert (await make_client().post("/api/auth/login", json={"email": "bia@example.com", "password": temp})).status_code == 403


def test_production_refuses_unsafe_settings():
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(app_env="production", secret_key="x" * 40, setup_code="12345678", cookie_secure=False)
    with pytest.raises(ValidationError):
        Settings(app_env="production", secret_key="curta", setup_code="12345678", cookie_secure=True)
    with pytest.raises(ValidationError):
        Settings(app_env="production", secret_key="x" * 40, setup_code="", cookie_secure=True)
    assert Settings(app_env="production", secret_key="x" * 40, setup_code="12345678", cookie_secure=True).production
