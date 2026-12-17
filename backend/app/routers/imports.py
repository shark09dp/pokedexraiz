from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import pipelines
from ..auth import current_user, get_my_list, my_list_ids, require_admin
from ..db import get_session
from ..importer import create_list, file_hash, guess_list_meta, import_items, link_owned_refs, preview_items, slugify
from ..models import CardList, CatalogCard, Image, ImportRun, ListCard, SetAlias, User
from ..parser import extract_items
from ..resolver import ResolveContext

router = APIRouter(prefix="/api", tags=["import"], dependencies=[Depends(current_user)])

EXPORT_FIELDS = [
    "position", "card_cache_id", "raw_name", "pokedex_number", "display_name", "pokemon_name", "variant_tags",
    "card_number", "number_lookup", "number_alternatives", "printed_total", "set_alias", "set_name_raw", "set_id",
    "status", "to_print", "price_min", "price_avg", "price_max", "price_currency", "price_raw_note", "paid_price",
    "notes", "owned_hint", "custom_image_id", "resolution_status", "confidence", "candidates", "parse_warnings",
    "original_json", "condition", "language", "finish", "grade_company", "grade", "acquired_at", "acquired_from",
]
DECIMALS = {"price_min", "price_avg", "price_max", "paid_price"}


class CommitIn(BaseModel):
    file_name: str
    items: list[dict[str, Any]]
    list_name: str | None = None
    kind: Literal["collection", "wishlist", "priority", "substitution", "custom"] | None = None
    target_list_id: int | None = None
    source: Literal["upload", "ai"] = "upload"


async def _read_json(file: UploadFile) -> tuple[bytes, Any]:
    data = await file.read()
    try:
        return data, json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise HTTPException(400, f"JSON inválido: {e}") from e


@router.post("/import/preview")
async def preview(file: UploadFile = File(...), session: AsyncSession = Depends(get_session),
                  user: User = Depends(current_user)) -> dict[str, Any]:
    data, parsed = await _read_json(file)
    try:
        raw_items = extract_items(parsed)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    ctx = await ResolveContext.load(session, with_cards=False)
    h = file_hash(data)
    meta = guess_list_meta(file.filename or "lista.json")
    existing = (await session.execute(
        select(CardList).where(CardList.source_file == file.filename, CardList.owner_id == user.id)
    )).scalars().first()
    already = (await session.execute(select(ImportRun.id).where(ImportRun.file_hash == h, ImportRun.owner_id == user.id))).first() is not None
    return {
        "file_name": file.filename,
        "file_hash": h,
        "suggested": meta,
        "existing_list": {"id": existing.id, "name": existing.name} if existing else None,
        "already_imported": already,
        "raw_items": raw_items,
        **preview_items(raw_items, ctx),
    }


@router.post("/import/commit")
async def commit(body: CommitIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    return await commit_items(session, user, body, body.source)


async def commit_items(session: AsyncSession, user: User, body: CommitIn, source: str = "upload") -> dict[str, Any]:
    """Grava itens no formato do JSON numa lista do usuário (existente ou nova) e dispara a identificação."""
    if body.target_list_id:
        lst = await get_my_list(session, user, body.target_list_id)
        merge = True
    else:
        meta = guess_list_meta(body.file_name)
        lst = await create_list(
            session,
            user.id,
            (body.list_name or meta["name"]).strip(),
            body.kind or meta["kind"],
            meta["icon"] if not body.kind or body.kind == meta["kind"] else None,
            meta["color"] if not body.kind or body.kind == meta["kind"] else None,
            source_file=body.file_name,
        )
        merge = False
    h = file_hash(json.dumps(body.items, sort_keys=True, ensure_ascii=False).encode())
    report = await import_items(session, lst, body.items, merge=merge)
    report.update({"list_id": lst.id, "list": lst.name, "merge": merge, "count": len(body.items)})
    session.add(ImportRun(owner_id=user.id, file_name=body.file_name, file_hash=h, source=source, list_id=lst.id, report=report))
    await session.commit()
    await link_owned_refs(session)
    job = pipelines.start("resolve", {"list_ids": [lst.id], "added": report.get("added", 0)})
    return {"list_id": lst.id, "report": report, "job": job.to_dict()}


@router.post("/import/seed", dependencies=[Depends(require_admin)])
async def reseed() -> dict[str, Any]:
    return pipelines.start("seed").to_dict()


@router.get("/import/runs")
async def runs(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    rows = list((await session.execute(
        select(ImportRun).where(ImportRun.owner_id == user.id).order_by(ImportRun.created_at.desc()).limit(50)
    )).scalars())
    return [
        {"id": r.id, "file_name": r.file_name, "source": r.source, "list_id": r.list_id, "report": r.report,
         "created_at": r.created_at.isoformat()}
        for r in rows
    ]


def _jsonable(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


@router.get("/export")
async def export(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> Response:
    lists = list((await session.execute(select(CardList).where(CardList.owner_id == user.id).order_by(CardList.position, CardList.id))).scalars())
    index = {l.id: i for i, l in enumerate(lists)}
    items = list((await session.execute(
        select(ListCard).where(ListCard.list_id.in_(my_list_ids(user))).order_by(ListCard.list_id, ListCard.position, ListCard.id)
    )).scalars())
    aliases = list((await session.execute(select(SetAlias).where(SetAlias.source == "user"))).scalars())
    payload = {
        "format": "pokedex-tcg-backup",
        "version": 1,
        "exported_at": datetime.now(UTC).isoformat(),
        "aliases": [{"alias": a.alias, "set_id": a.set_id, "note": a.note} for a in aliases],
        "lists": [
            {
                "name": l.name, "kind": l.kind, "icon": l.icon, "color": l.color, "description": l.description,
                "position": l.position, "source_file": l.source_file, "collection_index": index.get(l.collection_id or -1),
                "cards": [
                    {"uid": i.id, "owned_ref_uid": i.owned_ref_id, **{k: _jsonable(getattr(i, k)) for k in EXPORT_FIELDS}}
                    for i in items if i.list_id == l.id
                ],
            }
            for l in lists
        ],
    }
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return Response(
        json.dumps(payload, ensure_ascii=False, indent=1),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="pokedex-backup-{stamp}.json"'},
    )


@router.post("/import/backup")
async def restore(file: UploadFile = File(...), session: AsyncSession = Depends(get_session),
                  user: User = Depends(current_user)) -> dict[str, Any]:
    """Substitui as listas do usuário pelas do backup (as dos outros usuários não mudam)."""
    _, data = await _read_json(file)
    if not isinstance(data, dict) or data.get("format") != "pokedex-tcg-backup":
        raise HTTPException(400, "arquivo não é um backup do Pokédex TCG")
    cat_ids = set((await session.execute(select(CatalogCard.id))).scalars())
    img_ids = set((await session.execute(select(Image.id))).scalars())
    await session.execute(delete(CardList).where(CardList.owner_id == user.id))
    for a in data.get("aliases", []):
        await session.merge(SetAlias(alias=a["alias"], set_id=a["set_id"], source="user", note=a.get("note")))
    uid_map: dict[int, ListCard] = {}
    pending_refs: list[tuple[ListCard, int]] = []
    created: list[CardList] = []
    n_cards = 0
    for l in data.get("lists", []):
        lst = CardList(owner_id=user.id, name=l["name"], slug=f"tmp-{len(uid_map)}-{l['position']}-{l['name'][:20]}", kind=l.get("kind", "custom"),
                       icon=l.get("icon"), color=l.get("color"), description=l.get("description"),
                       position=l.get("position", 0), source_file=l.get("source_file"))
        session.add(lst)
        await session.flush()
        created.append(lst)
        lst.slug = f"{slugify(lst.name)}-{lst.id}"
        for c in l.get("cards", []):
            fields = {k: c.get(k) for k in EXPORT_FIELDS}
            for k in DECIMALS:
                if fields.get(k) is not None:
                    fields[k] = Decimal(str(fields[k]))
            if fields.get("acquired_at"):
                fields["acquired_at"] = date.fromisoformat(fields["acquired_at"])
            if fields.get("card_cache_id") not in cat_ids:
                fields["card_cache_id"] = None
                if fields.get("resolution_status") in ("resolved", "manual"):
                    fields["resolution_status"] = "pending"
            if fields.get("custom_image_id") not in img_ids:
                fields["custom_image_id"] = None
            for k in ("variant_tags", "number_alternatives", "parse_warnings"):
                fields[k] = fields.get(k) or []
            item = ListCard(list_id=lst.id, **fields)
            session.add(item)
            n_cards += 1
            if c.get("uid") is not None:
                uid_map[c["uid"]] = item
            if c.get("owned_ref_uid") is not None:
                pending_refs.append((item, c["owned_ref_uid"]))
    await session.flush()
    for lst, l in zip(created, data.get("lists", [])):
        ci = l.get("collection_index")
        if isinstance(ci, int) and 0 <= ci < len(created) and created[ci].kind == "collection" and lst.kind != "collection":
            lst.collection_id = created[ci].id
    for item, ref_uid in pending_refs:
        ref = uid_map.get(ref_uid)
        if ref is not None:
            item.owned_ref_id = ref.id
    await session.commit()
    job = pipelines.start("resolve")
    return {"lists": len(data.get("lists", [])), "cards": n_cards, "job": job.to_dict()}
