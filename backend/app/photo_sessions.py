"""Sessões temporárias do estúdio de fotos: as fotos enviadas ficam numa pasta por usuário e somem em 24 horas.

São fotos pessoais: nunca entram no banco, no backup nem no catálogo. Cada sessão é
`<photos_dir>/<dono>/<sessão>/`, com a foto normalizada (`<id>.jpg`), uma cópia leve para a prévia
(`<id>.prev.jpg`) e os dados dela (`<id>.json`).
"""

from __future__ import annotations

import io
import json
import logging
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import settings
from .photos import Source

log = logging.getLogger(__name__)

try:  # fotos HEIC/HEIF do iPhone
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    log.warning("pillow-heif ausente: fotos HEIC não serão aceitas")

MAX_AGE_S = 24 * 3600
MAX_PHOTOS = 300
MAX_BYTES = 25 * 1024 * 1024
FULL_SIDE = 4000  # suficiente para 300 dpi até 33 cm
PREVIEW_SIDE = 1200
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".gif", ".tif", ".tiff"}
ID = re.compile(r"^[0-9a-f]{32}$")
Image.MAX_IMAGE_PIXELS = 150_000_000


def base_dir() -> Path:
    return Path(settings.photos_dir)


def cleanup(max_age_s: int = MAX_AGE_S) -> int:
    """Apaga sessões com mais de 24 horas. Devolve quantas apagou."""
    removed = 0
    root = base_dir()
    if not root.exists():
        return 0
    limit = time.time() - max_age_s
    for meta in root.glob("*/*/session.json"):
        try:
            created = json.loads(meta.read_text("utf-8"))["created_at"]
        except (OSError, ValueError, KeyError):
            created = meta.stat().st_mtime
        if created < limit:
            shutil.rmtree(meta.parent, ignore_errors=True)
            removed += 1
    return removed


def create_session(owner_id: int) -> str:
    cleanup()
    sid = uuid.uuid4().hex
    folder = base_dir() / str(owner_id) / sid
    folder.mkdir(parents=True)
    (folder / "session.json").write_text(json.dumps({"created_at": time.time()}), "utf-8")
    return sid


def session_dir(owner_id: int, sid: str) -> Path:
    """Pasta da sessão do próprio usuário; de outro usuário ou expirada responde 404."""
    folder = base_dir() / str(owner_id) / sid
    if not ID.match(sid) or not (folder / "session.json").exists():
        raise HTTPException(404, "Sessão de fotos não encontrada ou expirada. Abra a pasta de novo.")
    return folder


def delete_session(owner_id: int, sid: str) -> None:
    shutil.rmtree(session_dir(owner_id, sid), ignore_errors=True)


def list_photos(folder: Path) -> list[dict[str, Any]]:
    photos = []
    for meta in folder.glob("*.json"):
        if meta.name != "session.json":
            try:
                photos.append(json.loads(meta.read_text("utf-8")))
            except (OSError, ValueError):
                continue
    return sorted(photos, key=lambda p: p["added"])


def add_photo(folder: Path, file_name: str, data: bytes) -> dict[str, Any]:
    """Normaliza (giro do celular, RGB, tamanho máximo) e guarda a foto. Roda fora do laço de eventos."""
    ext = ("." + file_name.rsplit(".", 1)[-1].lower()) if "." in file_name else ""
    if ext not in EXTENSIONS:
        raise HTTPException(422, f"{file_name}: formato não aceito. Envie JPG, PNG, WEBP ou HEIC.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"{file_name}: passa de 25 MB.")
    if sum(1 for _ in folder.glob("*.prev.jpg")) >= MAX_PHOTOS:
        raise HTTPException(422, f"Limite de {MAX_PHOTOS} fotos por sessão.")
    try:
        with Image.open(io.BytesIO(data)) as raw:
            img = ImageOps.exif_transpose(raw)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                flat = Image.new("RGB", img.size, "white")
                flat.paste(img, mask=img.getchannel("A"))
                img = flat
            else:
                img = img.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        raise HTTPException(422, f"{file_name}: não consegui abrir esta imagem.") from None
    width, height = img.size
    pid = uuid.uuid4().hex
    full = img.copy()
    full.thumbnail((FULL_SIDE, FULL_SIDE), Image.Resampling.LANCZOS)
    full.save(folder / f"{pid}.jpg", "JPEG", quality=92)
    img.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE), Image.Resampling.LANCZOS)
    img.save(folder / f"{pid}.prev.jpg", "JPEG", quality=85)
    meta = {"id": pid, "name": Path(file_name).name[:200], "width": width, "height": height, "added": time.time_ns()}
    (folder / f"{pid}.json").write_text(json.dumps(meta), "utf-8")
    return meta


def load_sources(folder: Path, photo_ids: list[str], preview: bool) -> dict[str, Source]:
    """Abre as fotos pedidas (cópia leve para a prévia, original normalizada para o PDF)."""
    out: dict[str, Source] = {}
    for pid in dict.fromkeys(photo_ids):
        meta_path = folder / f"{pid}.json"
        if not ID.match(pid) or not meta_path.exists():
            raise HTTPException(404, "Foto não encontrada nesta sessão.")
        name = json.loads(meta_path.read_text("utf-8"))["name"]
        path = folder / (f"{pid}.prev.jpg" if preview else f"{pid}.jpg")
        with Image.open(path) as im:
            out[pid] = Source(im.convert("RGB"), name)
    return out
