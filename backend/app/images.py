"""Cache local de imagens (sha256) e versões prontas para impressão."""

from __future__ import annotations

import hashlib
import io
import logging
from pathlib import Path

from PIL import Image as PILImage
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .models import Image

log = logging.getLogger(__name__)

EXT = {"image/png": "png", "image/webp": "webp", "image/jpeg": "jpg", "image/jpg": "jpg", "image/gif": "gif"}
PRINT_W, PRINT_H = 744, 1039  # 63 x 88 mm a 300 dpi


def images_dir() -> Path:
    p = Path(settings.images_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


def media_url(image: Image | None) -> str | None:
    return f"/media/{image.path}" if image else None


def image_path(image: Image) -> Path:
    return images_dir() / image.path


async def store_image(
    session: AsyncSession, data: bytes, mime: str | None, source_url: str | None, source: str
) -> Image:
    sha = hashlib.sha256(data).hexdigest()
    width = height = None
    try:
        with PILImage.open(io.BytesIO(data)) as im:
            width, height = im.size
            fmt = (im.format or "").lower()
            if not mime or mime not in EXT:
                mime = {"png": "image/png", "webp": "image/webp", "jpeg": "image/jpeg", "gif": "image/gif"}.get(fmt)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"arquivo não é uma imagem válida: {e}") from e
    ext = EXT.get(mime or "", "png")
    name = f"{sha}.{ext}"
    target = images_dir() / name
    if not target.exists():
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)
    await session.execute(
        insert(Image)
        .values(id=sha, path=name, mime=mime, width=width, height=height, source_url=source_url, source=source)
        .on_conflict_do_nothing(index_elements=[Image.id])
    )
    img = await session.get(Image, sha)
    assert img is not None
    return img


def print_ready_path(image: Image) -> Path | None:
    """JPEG 744x1039 (63x88mm @300dpi), recortado na proporção da carta. Gerado uma vez e reaproveitado."""
    src = image_path(image)
    if not src.exists():
        return None
    out_dir = images_dir() / "print"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{image.id}.jpg"
    if out.exists():
        return out
    try:
        with PILImage.open(src) as im:
            im.load()
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = PILImage.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[-1])
                im = bg
            else:
                im = im.convert("RGB")
            w, h = im.size
            target_ratio = PRINT_W / PRINT_H
            if w / h > target_ratio:  # largo demais: corta laterais
                nw = round(h * target_ratio)
                im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
            else:  # alto demais: corta topo/base
                nh = round(w / target_ratio)
                im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
            if im.size[0] > PRINT_W:
                im = im.resize((PRINT_W, PRINT_H), PILImage.LANCZOS)
            tmp = out.with_suffix(".tmp")
            im.save(tmp, "JPEG", quality=92, optimize=True, dpi=(300, 300))
            tmp.replace(out)
        return out
    except Exception as e:  # noqa: BLE001
        log.warning("falha ao preparar imagem de impressão %s: %s", image.id, e)
        return None
