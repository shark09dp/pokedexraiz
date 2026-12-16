"""F12: assistente com ferramentas. Lê as listas do usuário e o catálogo; para mudar algo, só propõe.

As propostas voltam para a tela e o usuário confirma cada uma (a gravação usa as rotas de sempre).
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_my_list
from ..models import CardList, CatalogCard, ListCard, User
from . import providers
from .client import prepare, tool_turn
from .prompts import Prompt

MAX_TURNS = 6
MAX_ROWS = 40

ASSISTANT_PROMPT = Prompt("assistant", """\
Você é o assistente de um app brasileiro para gerenciar coleções e listas de desejos de Pokémon TCG.
Responda sempre em português do Brasil, de forma curta e direta.

Use as ferramentas para consultar as listas do usuário e o catálogo de cartas antes de responder sobre elas;
não invente cartas, números, coleções ou preços. Na lista do usuário, "owned" = tem e "wanted" = quer.
Numa lista do tipo collection, cada linha é uma cópia física.

Você não grava nada. Para adicionar cartas a uma lista ou criar uma lista, use as ferramentas propose_*:
elas só registram uma proposta que o usuário vê e confirma na tela. Depois de propor, diga o que propôs.
Para propor, use ids do catálogo obtidos com search_catalog.
""")

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_my_lists",
        "description": "Lista as listas do usuário: id, nome, tipo (collection, wishlist, priority, substitution, custom), total de cartas e quantas ele tem.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "search_my_cards",
        "description": "Busca cartas nas listas do usuário pelo nome (em português ou inglês) ou número. Até 40 resultados.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Trecho do nome ou número da carta; vazio = todas"},
                "list_id": {"type": "integer", "description": "Restringe a uma lista; 0 = todas"},
                "status": {"type": "string", "enum": ["any", "owned", "wanted"], "description": "Filtra por tenho/quero"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "search_catalog",
        "description": ("Busca no catálogo oficial de cartas por nome em inglês, número da Pokédex, número da carta (ex.: 094/202) "
                        "ou código da coleção. Até 20 resultados."),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Nome e/ou número, ex.: \"Charizard ex 199/165\""},
                "dex": {"type": "integer", "description": "Número da Pokédex nacional; 0 = qualquer"},
                "set": {"type": "string", "description": "Código ou id da coleção, ex.: MEW; vazio = qualquer"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "propose_add_cards",
        "description": "Propõe adicionar cartas do catálogo a uma lista existente do usuário. Não grava: o usuário confirma na tela.",
        "input_schema": {
            "type": "object",
            "properties": {
                "list_id": {"type": "integer"},
                "card_ids": {"type": "array", "items": {"type": "string"}, "description": "Ids do catálogo (de search_catalog)"},
                "reason": {"type": "string", "description": "Uma frase explicando a proposta"},
            },
            "required": ["list_id", "card_ids", "reason"],
        },
    },
    {
        "name": "propose_create_list",
        "description": "Propõe criar uma lista nova com cartas do catálogo. Não grava: o usuário confirma na tela.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "kind": {"type": "string", "enum": ["wishlist", "custom", "priority", "collection"]},
                "card_ids": {"type": "array", "items": {"type": "string"}},
                "reason": {"type": "string"},
            },
            "required": ["name", "kind", "card_ids", "reason"],
        },
    },
]


async def _list_my_lists(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    rows = (await session.execute(
        select(CardList.id, CardList.name, CardList.kind, CardList.collection_id, func.count(ListCard.id),
               func.count(case((ListCard.status == "owned", 1))))
        .outerjoin(ListCard, ListCard.list_id == CardList.id)
        .where(CardList.owner_id == user.id).group_by(CardList.id).order_by(CardList.position)
    )).all()
    return [{"id": r[0], "name": r[1], "kind": r[2], "collection_id": r[3], "cards": r[4], "owned": r[5]} for r in rows]


async def _search_my_cards(session: AsyncSession, user: User, query: str = "", list_id: int = 0, status: str = "any") -> list[dict[str, Any]]:
    stmt = (select(ListCard, CardList.name).join(CardList, CardList.id == ListCard.list_id).where(CardList.owner_id == user.id))
    for word in (query or "").split():
        like = f"%{word}%"
        stmt = stmt.where(or_(ListCard.display_name.ilike(like), ListCard.raw_name.ilike(like), ListCard.card_number.ilike(like)))
    if list_id:
        stmt = stmt.where(ListCard.list_id == list_id)
    if status in ("owned", "wanted"):
        stmt = stmt.where(ListCard.status == status)
    rows = (await session.execute(stmt.order_by(ListCard.list_id, ListCard.position).limit(MAX_ROWS))).all()
    return [{"list": name, "list_id": it.list_id, "name": it.display_name, "number": f"{it.card_number or '?'}/{it.printed_total or '?'}",
             "set": it.set_name_raw or it.set_alias, "status": it.status, "catalog_id": it.card_cache_id,
             "price_avg_brl": float(it.price_avg) if it.price_avg is not None else None,
             "paid_brl": float(it.paid_price) if it.paid_price is not None else None} for it, name in rows]


async def _search_catalog(session: AsyncSession, query: str = "", dex: int = 0, set: str = "") -> list[dict[str, Any]]:
    from ..routers.catalog import search_catalog

    found = await search_catalog(q=query or None, set=set or None, number=None, dex=dex or None, limit=20, session=session)
    return [{"id": r["id"], "name": r["name_en"], "set": f"{r['set_name']} [{r['set_code'] or r['set_id']}]",
             "number": f"{r['local_id']}/{r['printed_total'] or '?'}", "rarity": r["rarity"], "year": (r["release_date"] or "")[:4],
             "japanese": r["lang"] == "ja"} for r in found["results"]]


async def _valid_card_ids(session: AsyncSession, card_ids: list[str]) -> list[str]:
    ids = list(dict.fromkeys(str(c) for c in card_ids))[:200]
    found = set((await session.scalars(select(CatalogCard.id).where(CatalogCard.id.in_(ids)))).all())
    return [c for c in ids if c in found]


async def run_tool(session: AsyncSession, user: User, name: str, args: dict[str, Any], proposals: list[dict[str, Any]]) -> Any:
    """Executa uma ferramenta. Erros voltam para o modelo como texto, sem derrubar a conversa."""
    try:
        if name == "list_my_lists":
            return await _list_my_lists(session, user)
        if name == "search_my_cards":
            return await _search_my_cards(session, user, str(args.get("query") or ""), int(args.get("list_id") or 0), str(args.get("status") or "any"))
        if name == "search_catalog":
            return await _search_catalog(session, str(args.get("query") or ""), int(args.get("dex") or 0), str(args.get("set") or ""))
        if name in ("propose_add_cards", "propose_create_list"):
            card_ids = await _valid_card_ids(session, list(args.get("card_ids") or []))
            if not card_ids:
                return {"error": "Nenhum dos ids está no catálogo. Use ids de search_catalog."}
            proposal: dict[str, Any] = {"type": name.removeprefix("propose_"), "card_ids": card_ids, "reason": str(args.get("reason") or "")}
            if name == "propose_add_cards":
                lst = await get_my_list(session, user, int(args.get("list_id") or 0))
                proposal.update(list_id=lst.id, list_name=lst.name)
            else:
                kind = str(args.get("kind") or "wishlist")
                kind = kind if kind in ("wishlist", "custom", "priority", "collection") else "wishlist"
                proposal.update(name=str(args.get("name") or "Nova lista")[:120], kind=kind)
            proposals.append(proposal)
            return {"ok": True, "message": f"Proposta registrada com {len(card_ids)} cartas; o usuário confirma na tela."}
        return {"error": f"ferramenta desconhecida: {name}"}
    except HTTPException as error:
        return {"error": str(error.detail)}
    except (TypeError, ValueError):
        return {"error": "argumentos inválidos"}


async def ask(session: AsyncSession, user: User, turns: list[tuple[str, str]]) -> dict[str, Any]:
    resolved = await prepare(session, user, "assistant")
    history = providers.start_history(resolved.provider, turns)
    proposals: list[dict[str, Any]] = []
    used: list[str] = []
    for _ in range(MAX_TURNS):
        reply = await tool_turn(session, user, "assistant", ASSISTANT_PROMPT, resolved, history, TOOLS)
        if not reply.tool_calls:
            return {"reply": reply.text.strip() or "Não consegui responder. Tente perguntar de outro jeito.", "proposals": proposals, "tools": used}
        results = []
        for call in reply.tool_calls:
            used.append(call["name"])
            results.append(await run_tool(session, user, call["name"], call["input"], proposals))
        providers.add_tool_results(resolved.provider, history, reply, results)
    return {"reply": "A pergunta precisou de consultas demais. Tente algo mais específico.", "proposals": proposals, "tools": used}
