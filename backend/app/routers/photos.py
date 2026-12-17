"""Estúdio de fotos: abrir uma pasta do computador, escolher um estilo e imprimir ou gerar PDF.

Tudo filtrado pelo dono: sessão de outro usuário responde 404.
"""

from __future__ import annotations

import asyncio
import io
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import photo_sessions
from ..auth import current_user
from ..db import get_session
from ..models import PrintPreset, User
from ..photos import FILTER_LABEL, GROUPS, STYLES, PhotoItem, PhotoStyle, compute_photo_layout, pieces_of, render_photo_pdf, render_piece

router = APIRouter(prefix="/api/photos", tags=["photos"], dependencies=[Depends(current_user)])

MAX_PIECES = 1000


@router.get("/styles")
async def styles() -> dict[str, Any]:
    return {
        "styles": [{**s.model_dump(), "per_page": compute_photo_layout(s)["per_page"]} for s in STYLES],
        "groups": GROUPS,
        "filters": FILTER_LABEL,
    }


@router.post("/layout")
async def layout(style: PhotoStyle) -> dict[str, Any]:
    return compute_photo_layout(style)


# ---------- sessão ----------


@router.post("/sessions", status_code=201)
async def new_session(user: User = Depends(current_user)) -> dict[str, Any]:
    sid = await asyncio.to_thread(photo_sessions.create_session, user.id)
    return {"id": sid, "photos": []}


@router.get("/sessions/{sid}")
async def get_session_photos(sid: str, user: User = Depends(current_user)) -> dict[str, Any]:
    folder = photo_sessions.session_dir(user.id, sid)
    return {"id": sid, "photos": await asyncio.to_thread(photo_sessions.list_photos, folder)}


@router.delete("/sessions/{sid}", status_code=204)
async def end_session(sid: str, user: User = Depends(current_user)) -> None:
    photo_sessions.delete_session(user.id, sid)


@router.post("/sessions/{sid}/photos", status_code=201)
async def upload(sid: str, file: UploadFile = File(...), user: User = Depends(current_user)) -> dict[str, Any]:
    folder = photo_sessions.session_dir(user.id, sid)
    data = await file.read(photo_sessions.MAX_BYTES + 1)
    return await asyncio.to_thread(photo_sessions.add_photo, folder, file.filename or "foto.jpg", data)


# ---------- prévia e PDF ----------


class PieceIn(BaseModel):
    session_id: str
    style: PhotoStyle
    items: list[PhotoItem] = Field(min_length=1, max_length=12)
    dpi: int = Field(60, ge=20, le=150)


@router.post("/piece")
async def piece(body: PieceIn, user: User = Depends(current_user)) -> Response:
    """Prévia de uma peça, desenhada pela mesma função do PDF (em resolução baixa)."""
    folder = photo_sessions.session_dir(user.id, body.session_id)

    def build() -> bytes:
        sources = photo_sessions.load_sources(folder, [i.photo_id for i in body.items], preview=True)
        img = render_piece(body.style, [(i, sources[i.photo_id]) for i in body.items], body.dpi)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=85)
        return out.getvalue()

    return Response(await asyncio.to_thread(build), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


class PdfIn(BaseModel):
    session_id: str
    style: PhotoStyle
    items: list[PhotoItem] = Field(min_length=1, max_length=2000)


@router.post("/pdf")
async def pdf(body: PdfIn, user: User = Depends(current_user)) -> Response:
    folder = photo_sessions.session_dir(user.id, body.session_id)
    groups = pieces_of(body.style, body.items)
    if len(groups) > MAX_PIECES:
        raise HTTPException(413, f"São {len(groups)} peças; o máximo por PDF é {MAX_PIECES}. Diminua as cópias.")
    if compute_photo_layout(body.style)["per_page"] == 0:
        raise HTTPException(422, "Esta peça não cabe na folha com essa margem.")

    def build() -> bytes:
        sources = photo_sessions.load_sources(folder, [i.photo_id for i in body.items], preview=False)
        pieces = [[(i, sources[i.photo_id]) for i in g] for g in groups]
        return render_photo_pdf(body.style, pieces, title=body.style.name)

    data = await asyncio.to_thread(build)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="fotos-{body.style.id}-{stamp}.pdf"'})


# ---------- estilos próprios ----------


class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    style: PhotoStyle


@router.get("/presets")
async def presets(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    rows = (await session.scalars(select(PrintPreset).where(PrintPreset.owner_id == user.id, PrintPreset.kind == "photos")
                                  .order_by(PrintPreset.name))).all()
    return [{"id": p.id, "name": p.name, "style": p.config} for p in rows]


@router.post("/presets", status_code=201)
async def save_preset(body: PresetIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    name = body.name.strip()
    style = body.style.model_copy(update={"name": name, "id": "custom"})
    p = PrintPreset(owner_id=user.id, name=name, kind="photos", config=style.model_dump())
    session.add(p)
    await session.commit()
    await session.refresh(p)
    return {"id": p.id, "name": p.name, "style": p.config}


@router.delete("/presets/{preset_id}", status_code=204)
async def delete_preset(preset_id: int, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> None:
    await session.execute(delete(PrintPreset).where(PrintPreset.id == preset_id, PrintPreset.owner_id == user.id, PrintPreset.kind == "photos"))
    await session.commit()
