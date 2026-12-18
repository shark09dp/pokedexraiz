"""Clientes HTTP das fontes externas: TCGdex e PokemonTCG Data (GitHub)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from .config import settings

log = logging.getLogger(__name__)


class SourceClient:
    def __init__(self) -> None:
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(45, connect=10),
            follow_redirects=True,
            headers={"User-Agent": "pokedex-local/1.0 (personal card collection manager)"},
        )
        self.sem = asyncio.Semaphore(settings.http_concurrency)
        self._ptcg_sets: list[dict[str, Any]] | None = None
        self._ptcg_cards: dict[str, list[dict[str, Any]]] = {}
        self._ptcg_lock = asyncio.Lock()

    async def close(self) -> None:
        await self.client.aclose()

    async def _get(self, url: str) -> httpx.Response | None:
        last: Exception | None = None
        async with self.sem:
            for attempt in range(3):
                try:
                    r = await self.client.get(url)
                    if r.status_code in (403, 404):  # S3/CDN responde 403 para arquivo inexistente
                        return None
                    if r.status_code == 429 or r.status_code >= 500:
                        raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
                    r.raise_for_status()
                    return r
                except (httpx.TransportError, httpx.HTTPStatusError) as e:
                    last = e
                    await asyncio.sleep(1.5 * (attempt + 1))
        assert last is not None
        raise last

    async def get_json(self, url: str) -> Any:
        r = await self._get(url)
        return r.json() if r is not None else None

    async def text(self, url: str) -> str | None:
        r = await self._get(url)
        return r.text if r is not None else None

    async def tcgdex(self, lang: str, path: str) -> Any:
        return await self.get_json(f"{settings.tcgdex_base}/{lang}/{path}")

    async def download(self, url: str, min_bytes: int = 1000) -> tuple[bytes, str] | None:
        try:
            r = await self._get(url)
        except Exception as e:  # noqa: BLE001
            log.warning("download falhou %s: %s", url, e)
            return None
        if r is None:
            return None
        mime = r.headers.get("content-type", "").split(";")[0].strip()
        if not mime.startswith("image/") or len(r.content) < min_bytes:
            return None
        return r.content, mime

    async def ptcg_sets(self) -> list[dict[str, Any]]:
        if self._ptcg_sets is None:
            data = await self.get_json(f"{settings.ptcg_raw_base}/sets/en.json")
            self._ptcg_sets = data or []
        return self._ptcg_sets

    async def ptcg_cards(self, ptcg_set_id: str) -> list[dict[str, Any]]:
        async with self._ptcg_lock:
            if ptcg_set_id in self._ptcg_cards:
                return self._ptcg_cards[ptcg_set_id]
        try:
            data = await self.get_json(f"{settings.ptcg_raw_base}/cards/en/{ptcg_set_id}.json") or []
        except Exception as e:  # noqa: BLE001
            log.warning("ptcg cards %s: %s", ptcg_set_id, e)
            data = []
        async with self._ptcg_lock:
            self._ptcg_cards[ptcg_set_id] = data
        return data


_client: SourceClient | None = None


def get_client() -> SourceClient:
    global _client
    if _client is None:
        _client = SourceClient()
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None
