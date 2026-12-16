"""Configuração da IA (do administrador) e o ponto único que resolve provedor, modelo e chave por recurso.

A chave vem da credencial escolhida para o recurso (criptografada no banco); sem ela, da primeira credencial do
provedor; sem nenhuma, da reserva no `.env` (GEMINI_API_KEY / ANTHROPIC_API_KEY). A troca é sempre manual:
não há rodízio automático para contornar cota.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from typing import Any, Literal

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import AiCredential, AppSetting
from .errors import PROVIDER_NAME, AiUnavailable

Provider = Literal["google", "anthropic"]

FEATURES: dict[str, str] = {
    "import": "Importação inteligente (texto, planilha, print, foto, PDF)",
    "build_list": "Montar lista por pedido e completar coleção",
    "pending": "Pendências por IA",
    "assistant": "Assistente",
}
DEFAULT_MODELS: dict[str, str] = {"google": "gemini-3.5-flash", "anthropic": "claude-opus-5-5"}
MODEL_SUGGESTIONS: dict[str, list[str]] = {
    "google": ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.5-pro"],
    "anthropic": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
}
SETTINGS_KEY = "ai"


class FeatureConfig(BaseModel):
    provider: Provider = "google"
    model: str = Field(default="", max_length=80)  # vazio = o padrão do provedor
    credential_id: int | None = None  # vazio = a primeira credencial do provedor (ou o .env)


class AiConfig(BaseModel):
    paused: bool = False
    daily_limit: int = Field(default=50, ge=0, le=10000)  # chamadas por usuário em 24 horas
    features: dict[str, FeatureConfig] = Field(default_factory=dict)

    def feature(self, name: str) -> FeatureConfig:
        return self.features.get(name) or FeatureConfig()


async def load_config(session: AsyncSession) -> AiConfig:
    row = await session.get(AppSetting, SETTINGS_KEY)
    return AiConfig.model_validate(row.value) if row and row.value else AiConfig()


async def save_config(session: AsyncSession, config: AiConfig) -> None:
    value = config.model_dump()
    row = await session.get(AppSetting, SETTINGS_KEY)
    if row is None:
        session.add(AppSetting(key=SETTINGS_KEY, value=value))
    else:
        row.value = value


# ---------- chaves em repouso ----------


def _fernet() -> Fernet:
    # Derivada do SECRET_KEY: trocar o SECRET_KEY torna as chaves guardadas ilegíveis (é preciso cadastrá-las de novo).
    digest = hashlib.sha256(f"pokedex-ai-keys:{settings.secret_key}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_key(key: str) -> str:
    return _fernet().encrypt(key.encode()).decode()


def read_key(credential: AiCredential) -> str:
    try:
        return _fernet().decrypt(credential.encrypted_key.encode()).decode()
    except InvalidToken:
        raise AiUnavailable(
            "key_unreadable", "Não foi possível ler a chave guardada (o SECRET_KEY mudou). Cadastre a chave de novo no Admin."
        ) from None


# ---------- resolução ----------


@dataclass(frozen=True)
class Resolved:
    provider: str
    model: str
    key: str
    label: str

    def __repr__(self) -> str:  # a chave nunca aparece em log ou traceback
        return f"Resolved(provider={self.provider!r}, model={self.model!r}, label={self.label!r})"


def env_key(provider: str) -> str:
    return (settings.gemini_api_key if provider == "google" else settings.anthropic_api_key).strip()


async def resolve(session: AsyncSession, feature: str, config: AiConfig | None = None) -> Resolved:
    config = config or await load_config(session)
    fc = config.feature(feature)
    model = fc.model.strip() or DEFAULT_MODELS[fc.provider]
    credential = None
    if fc.credential_id is not None:
        credential = await session.get(AiCredential, fc.credential_id)
        if credential is None or credential.provider != fc.provider:
            credential = None
    if credential is None:
        credential = await session.scalar(
            select(AiCredential).where(AiCredential.provider == fc.provider).order_by(AiCredential.id).limit(1)
        )
    if credential is not None:
        return Resolved(fc.provider, model, read_key(credential), credential.label)
    if env_key(fc.provider):
        return Resolved(fc.provider, model, env_key(fc.provider), "Arquivo .env")
    raise AiUnavailable("no_key", f"Nenhuma chave do {PROVIDER_NAME[fc.provider]} configurada. O administrador cadastra em Admin → IA.")


def public_feature_info(config: AiConfig, feature: str) -> dict[str, Any]:
    fc = config.feature(feature)
    return {"provider": fc.provider, "provider_name": PROVIDER_NAME[fc.provider],
            # No plano gratuito do Gemini, o Google pode usar o conteúdo enviado para melhorar os produtos.
            "data_notice": fc.provider == "google"}
