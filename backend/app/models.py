from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class User(Base):
    """Conta de acesso. Não há cadastro aberto: o primeiro acesso cria o administrador."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(10), default="user", server_default="user")  # admin|user
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Senha provisória: até trocar, a pessoa só consegue trocar a senha.
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Sobe para encerrar todas as sessões abertas.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Chamadas de IA por dia; vazio = o limite geral definido pelo administrador.
    ai_daily_limit: Mapped[int | None] = mapped_column(Integer)
    # "Para você": 1 a 3 Pokémon favoritos (nº da Pokédex), filtros de gosto e a cor do app pelo tipo do 1º favorito
    favorites: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list, server_default="{}")
    taste: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    accent_type: Mapped[str | None] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppSetting(Base):
    """Configurações gerais que o administrador muda pela tela (valor em JSON)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)


class AiCredential(Base):
    """Chave de API de um provedor de IA. A chave só é guardada criptografada e nunca volta pela API."""

    __tablename__ = "ai_credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))  # google|anthropic
    label: Mapped[str] = mapped_column(String(80))
    encrypted_key: Mapped[str] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(String(4))
    status: Mapped[str] = mapped_column(String(20), default="untested", server_default="untested")
    status_message: Mapped[str | None] = mapped_column(String(300))
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AiUsage(Base):
    """Uma linha por chamada à IA, com ou sem sucesso."""

    __tablename__ = "ai_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    feature: Mapped[str] = mapped_column(String(30))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(40))
    success: Mapped[bool] = mapped_column(Boolean)
    error_reason: Mapped[str | None] = mapped_column(String(30))
    error_code: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class Set(Base):
    """Coleção oficial (id canônico = id do TCGdex)."""

    __tablename__ = "sets"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    code: Mapped[str | None] = mapped_column(String(20), index=True)
    ptcg_id: Mapped[str | None] = mapped_column(String(40))
    name_en: Mapped[str] = mapped_column(String(200))
    name_pt: Mapped[str | None] = mapped_column(String(200))
    series_id: Mapped[str | None] = mapped_column(String(40))
    series_name: Mapped[str | None] = mapped_column(String(120))
    release_date: Mapped[str | None] = mapped_column(String(20))
    printed_total: Mapped[int | None] = mapped_column(Integer)
    total: Mapped[int | None] = mapped_column(Integer)
    logo_url: Mapped[str | None] = mapped_column(Text)
    symbol_url: Mapped[str | None] = mapped_column(Text)
    has_pt: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    lang: Mapped[str] = mapped_column(String(5), default="en", server_default="en", index=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SetAlias(Base):
    """setId usado nas listas do usuário -> coleção canônica."""

    __tablename__ = "set_aliases"

    alias: Mapped[str] = mapped_column(String(80), primary_key=True)
    set_id: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(20), default="seed")
    note: Mapped[str | None] = mapped_column(Text)


class Image(Base):
    __tablename__ = "images"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256
    path: Mapped[str] = mapped_column(String(200))  # nome do arquivo dentro de IMAGES_DIR
    mime: Mapped[str | None] = mapped_column(String(40))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    source_url: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CatalogCard(Base):
    """Cache local do catálogo (cartas do TCGdex, com fallback PokemonTCG Data)."""

    __tablename__ = "card_cache"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # id TCGdex, ex.: swsh1-94
    set_id: Mapped[str] = mapped_column(String(40), index=True)
    local_id: Mapped[str] = mapped_column(String(30))
    number_norm: Mapped[str] = mapped_column(String(30))
    name_en: Mapped[str] = mapped_column(String(200))
    name_pt: Mapped[str | None] = mapped_column(String(200))
    name_local: Mapped[str | None] = mapped_column(String(200))  # nome no idioma original (ex.: japonês)
    dex_ids: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    rarity: Mapped[str | None] = mapped_column(String(80))
    image_base_en: Mapped[str | None] = mapped_column(Text)
    image_base_pt: Mapped[str | None] = mapped_column(Text)
    image_id: Mapped[str | None] = mapped_column(ForeignKey("images.id", ondelete="SET NULL"))
    image_source: Mapped[str | None] = mapped_column(String(30))
    pricing: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    detail_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_card_cache_set_num", "set_id", "number_norm"),)


class Species(Base):
    """Nome de cada espécie da Pokédex nacional; o sprite fica em IMAGES_DIR/sprites/<dex>.png (fora do banco)."""

    __tablename__ = "species"

    dex: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(60))
    generation: Mapped[int | None] = mapped_column(Integer)
    types: Mapped[list[str]] = mapped_column(ARRAY(String(12)), default=list, server_default="{}")  # fire, dragon...
    evolution_chain: Mapped[int | None] = mapped_column(Integer, index=True)
    evolves_from: Mapped[int | None] = mapped_column(Integer)
    color: Mapped[str | None] = mapped_column(String(12))
    legendary: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    mythical: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class CardList(Base):
    __tablename__ = "card_lists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Vazio só antes do primeiro acesso (seed); o administrador criado no primeiro acesso assume.
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(140), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="custom")  # collection|wishlist|priority|substitution|custom
    # Listas que não são coleção podem apontar para a coleção que alimentam ("Tenho" e "Comprei" usam esta).
    collection_id: Mapped[int | None] = mapped_column(ForeignKey("card_lists.id", ondelete="SET NULL"))
    # Só em coleções: faixa da Pokédex ("1-151, 25") cujos números sem carta viram espaços vazios no fichário.
    dex_slots: Mapped[str | None] = mapped_column(String(200))
    icon: Mapped[str | None] = mapped_column(String(40))
    color: Mapped[str | None] = mapped_column(String(20))
    position: Mapped[int] = mapped_column(Integer, default=0)
    source_file: Mapped[str | None] = mapped_column(String(200))
    source_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ListCard(Base):
    """Uma carta dentro de uma lista do usuário."""

    __tablename__ = "cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("card_lists.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    card_cache_id: Mapped[str | None] = mapped_column(
        ForeignKey("card_cache.id", ondelete="SET NULL"), index=True
    )

    raw_name: Mapped[str] = mapped_column(Text)
    pokedex_number: Mapped[int | None] = mapped_column(Integer, index=True)
    display_name: Mapped[str] = mapped_column(String(250))
    pokemon_name: Mapped[str | None] = mapped_column(String(200))
    variant_tags: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list, server_default="{}")
    card_number: Mapped[str | None] = mapped_column(String(40))
    number_lookup: Mapped[str | None] = mapped_column(String(40))
    number_alternatives: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), default=list, server_default="{}"
    )
    printed_total: Mapped[str | None] = mapped_column(String(20))
    set_alias: Mapped[str | None] = mapped_column(String(80), index=True)
    set_name_raw: Mapped[str | None] = mapped_column(String(250))
    set_id: Mapped[str | None] = mapped_column(String(40), index=True)  # coleção resolvida

    status: Mapped[str] = mapped_column(String(20), default="wanted")  # owned|wanted
    to_print: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    price_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    price_avg: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    price_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    price_currency: Mapped[str | None] = mapped_column(String(5))
    price_raw_note: Mapped[str | None] = mapped_column(Text)
    paid_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    notes: Mapped[str | None] = mapped_column(Text)
    owned_hint: Mapped[str | None] = mapped_column(Text)
    owned_ref_id: Mapped[int | None] = mapped_column(ForeignKey("cards.id", ondelete="SET NULL"))
    custom_image_id: Mapped[str | None] = mapped_column(ForeignKey("images.id", ondelete="SET NULL"))

    # Detalhes da cópia física (numa coleção, cada linha é uma cópia).
    condition: Mapped[str | None] = mapped_column(String(10))  # NM|LP|MP|HP|DMG
    language: Mapped[str | None] = mapped_column(String(10))  # pt|en|ja|...
    finish: Mapped[str | None] = mapped_column(String(20))  # normal|holo|reverse|...
    grade_company: Mapped[str | None] = mapped_column(String(20))
    grade: Mapped[str | None] = mapped_column(String(10))
    acquired_at: Mapped[date | None] = mapped_column(Date)
    acquired_from: Mapped[str | None] = mapped_column(String(120))

    resolution_status: Mapped[str] = mapped_column(String(20), default="pending")
    # pending|resolved|ambiguous|not_found|manual
    confidence: Mapped[float | None] = mapped_column(Float)
    candidates: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    parse_warnings: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    original_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (Index("ix_cards_list_pos", "list_id", "position"),)


class PrintPreset(Base):
    __tablename__ = "print_presets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20), default="cards", server_default="cards")  # cards|photos
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ImportRun(Base):
    __tablename__ = "import_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(200))
    file_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(20), default="upload")  # seed|upload|backup
    list_id: Mapped[int | None] = mapped_column(ForeignKey("card_lists.id", ondelete="SET NULL"))
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
