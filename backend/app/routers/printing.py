from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import species
from ..auth import current_user, get_my_list, my_list_ids
from ..db import get_session
from ..images import print_ready_path
from ..labels import Label, render_labels
from ..models import ListCard, PrintPreset, Species, User
from ..printing import PrintCard, PrintConfig, compute_layout, render_pdf
from ..serialize import Lookup, format_brl, ref_price

router = APIRouter(prefix="/api/print", tags=["print"], dependencies=[Depends(current_user)])


class PrintItem(BaseModel):
    """Uma posição da folha: uma carta da lista ou o espaço vazio de um número da Pokédex."""

    card_id: int | None = None
    dex: int | None = Field(None, ge=1, le=species.MAX_DEX)

    @model_validator(mode="after")
    def one_of(self) -> PrintItem:
        if (self.card_id is None) == (self.dex is None):
            raise ValueError("informe card_id ou dex")
        return self


class PdfIn(BaseModel):
    config: PrintConfig = Field(default_factory=PrintConfig)
    card_ids: list[int] = []
    items: list[PrintItem] = []  # na ordem da folha; tem prioridade sobre card_ids


class LabelsIn(BaseModel):
    generations: list[int] = Field(min_length=1)
    missing_in: int | None = None  # só os números sem carta nesta lista
    crop_marks: bool = True
    cut_lines: bool = False


class PresetIn(BaseModel):
    name: str
    config: PrintConfig


@router.post("/layout")
async def layout(cfg: PrintConfig) -> dict[str, Any]:
    return compute_layout(cfg)


@router.post("/pdf")
async def pdf(body: PdfIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> Response:
    entries = body.items or [PrintItem(card_id=i) for i in body.card_ids]
    if not entries:
        raise HTTPException(422, "nenhuma carta selecionada")
    if len(entries) > 2000:
        raise HTTPException(413, "seleção grande demais (máx. 2000 cartas)")
    card_ids = [e.card_id for e in entries if e.card_id is not None]
    stmt = select(ListCard).where(ListCard.id.in_(card_ids), ListCard.list_id.in_(my_list_ids(user)))
    items_by_id = {i.id: i for i in (await session.execute(stmt)).scalars()}
    entries = [e for e in entries if e.dex is not None or e.card_id in items_by_id]
    lk = await Lookup.build(session, list(items_by_id.values()), user.id)
    dexes = sorted({e.dex for e in entries if e.dex is not None})
    names: dict[int, str] = {}
    if dexes:
        await species.ensure(dexes)  # baixa só nomes e sprites que ainda faltam
        names = dict((await session.execute(select(Species.dex, Species.name).where(Species.dex.in_(dexes)))).all())

    def slot_card(d: int) -> PrintCard:
        gen, region = species.generation_of(d)
        path = species.sprite_path(d)
        label = Label(dex=d, name=names.get(d), generation=gen, region=region, sprite=path if path.exists() else None)
        return PrintCard(image=None, title=f"#{d:03d} {names.get(d) or ''}".strip(), subtitle="", price=None, label=label)

    def build() -> bytes:
        cards: list[PrintCard] = []
        for e in entries:
            if e.dex is not None:
                cards.append(slot_card(e.dex))
                continue
            it = items_by_id[e.card_id]
            img, _ = lk.image_of(it)
            title = (f"#{it.pokedex_number:03d} " if it.pokedex_number else "") + it.display_name
            number = it.card_number or "?"
            if it.printed_total:
                number += f"/{it.printed_total}"
            code = lk.set_code(it) or ""
            cards.append(
                PrintCard(
                    image=print_ready_path(img) if img else None,
                    title=title,
                    subtitle=f"{code} {number}".strip(),
                    price=format_brl(ref_price(it)),
                )
            )
        return render_pdf(body.config, cards)

    data = await asyncio.to_thread(build)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="pokedex-impressao-{stamp}.pdf"'},
    )


@router.post("/labels")
async def labels_pdf(body: LabelsIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> Response:
    """Etiquetas 63x88 mm (sprite, número e nome) das gerações escolhidas."""
    dexes = species.generation_dexes(body.generations)
    if body.missing_in is not None:
        await get_my_list(session, user, body.missing_in)
        have = set((await session.execute(
            select(ListCard.pokedex_number).where(ListCard.list_id == body.missing_in, ListCard.pokedex_number.is_not(None))
        )).scalars())
        dexes = [d for d in dexes if d not in have]
    if not dexes:
        raise HTTPException(422, "Nenhum número da Pokédex para imprimir com essa seleção.")
    await species.ensure(dexes)  # baixa só nomes e sprites que ainda faltam
    names = dict((await session.execute(select(Species.dex, Species.name).where(Species.dex.in_(dexes)))).all())

    def build() -> bytes:
        labels = []
        for d in dexes:
            gen, region = species.generation_of(d)
            path = species.sprite_path(d)
            labels.append(Label(dex=d, name=names.get(d), generation=gen, region=region, sprite=path if path.exists() else None))
        return render_labels(labels, body.crop_marks, body.cut_lines)

    data = await asyncio.to_thread(build)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="pokedex-etiquetas-{stamp}.pdf"'},
    )


@router.get("/presets")
async def presets(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    stmt = select(PrintPreset).where(PrintPreset.owner_id == user.id, PrintPreset.kind == "cards").order_by(PrintPreset.name)
    rows = list((await session.execute(stmt)).scalars())
    return [{"id": p.id, "name": p.name, "config": p.config} for p in rows]


@router.post("/presets")
async def save_preset(body: PresetIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    p = PrintPreset(owner_id=user.id, name=body.name.strip() or "Preset", kind="cards", config=body.config.model_dump())
    session.add(p)
    await session.commit()
    return {"id": p.id, "name": p.name, "config": p.config}


@router.delete("/presets/{preset_id}")
async def delete_preset(preset_id: int, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, bool]:
    await session.execute(delete(PrintPreset).where(PrintPreset.id == preset_id, PrintPreset.owner_id == user.id, PrintPreset.kind == "cards"))
    await session.commit()
    return {"ok": True}
