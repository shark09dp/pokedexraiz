"""Testes de API num banco próprio (`<banco>_test`, recriado a cada execução): nunca tocam os dados reais.

Sem PostgreSQL acessível, os testes que usam o banco são pulados; os do parser rodam sempre.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

BACKEND = Path(__file__).resolve().parents[1]
_base = os.environ.get("DATABASE_URL", "postgresql+asyncpg://pokedex:pokedex@localhost:5432/pokedex")
_parts = urlsplit(_base)
TEST_DB = _parts.path.lstrip("/") + "_test"
TEST_URL = urlunsplit(_parts._replace(path=f"/{TEST_DB}"))

# Antes de importar o app: o engine e as configurações leem o ambiente na importação.
os.environ["DATABASE_URL"] = TEST_URL
os.environ["AUTO_BOOTSTRAP"] = "false"
os.environ.setdefault("SECRET_KEY", "teste-" + "x" * 40)
os.environ["APP_ENV"] = "development"
os.environ["PHOTOS_DIR"] = tempfile.mkdtemp(prefix="photo-sessions-")


def _prepare_database() -> str | None:
    """Recria o banco de teste e aplica as migrações. Devolve o motivo se não der."""
    import asyncio

    import asyncpg

    admin_url = urlunsplit(_parts._replace(scheme="postgresql", path="/postgres"))

    async def recreate() -> None:
        conn = await asyncpg.connect(admin_url, timeout=5)
        try:
            await conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')
            await conn.execute(f'CREATE DATABASE "{TEST_DB}"')
        finally:
            await conn.close()

    try:
        asyncio.run(recreate())
    except Exception as e:  # noqa: BLE001
        return f"PostgreSQL indisponível para testes ({type(e).__name__})"
    done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, capture_output=True, text=True)
    if done.returncode != 0:
        pytest.fail(f"migrações falharam no banco de teste:\n{done.stderr[-3000:]}")
    return None


@pytest.fixture(scope="session")
def database() -> str:
    reason = _prepare_database()
    if reason:
        pytest.skip(reason)
    return TEST_URL


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def app(database):
    from sqlalchemy import text

    from app import auth
    from app.db import engine
    from app.main import app as fastapi_app

    async with engine.begin() as conn:
        tables = ("users, card_lists, cards, import_runs, print_presets, card_cache, sets, images, set_aliases, "
                  "app_settings, ai_credentials, ai_usage, species")
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    auth.reset_attempts()
    yield fastapi_app
    await engine.dispose()  # cada teste tem o próprio laço de eventos: as conexões não podem ser reaproveitadas


@pytest.fixture
def make_client(app):
    import httpx

    clients: list[httpx.AsyncClient] = []

    def make() -> httpx.AsyncClient:
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        clients.append(client)
        return client

    yield make


@pytest.fixture
async def admin(make_client):
    """Cliente já logado como o administrador do primeiro acesso."""
    client = make_client()
    r = await client.post("/api/auth/setup", json={"name": "Admin", "email": "admin@example.com", "password": "senha-forte-1"})
    assert r.status_code == 201, r.text
    return client


async def create_user(admin_client, make_client, email: str, role: str = "user"):
    """Cria um usuário e devolve um cliente logado com a senha provisória já trocada."""
    r = await admin_client.post("/api/admin/users", json={"name": "Pessoa", "email": email, "role": role})
    assert r.status_code == 201, r.text
    temp = r.json()["temporary_password"]
    client = make_client()
    assert (await client.post("/api/auth/login", json={"email": email, "password": temp})).status_code == 200
    r = await client.post("/api/auth/password", json={"current_password": temp, "new_password": "outra-senha-1"})
    assert r.status_code == 200, r.text
    return client
