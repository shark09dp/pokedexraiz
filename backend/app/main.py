import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import photo_sessions, pipelines
from .ai.errors import AiUnavailable
from .config import settings
from .images import images_dir
from .routers import ai, auth, cards, catalog, imports, lists, photos, printing, species, suggestions, system, users
from .sources import close_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    images_dir()
    photo_sessions.cleanup()  # fotos de sessões com mais de 24 horas
    if settings.auto_bootstrap:
        pipelines.start("bootstrap")
    yield
    await close_client()


app = FastAPI(title="Pokédex TCG", version="1.0.0", lifespan=lifespan)
for r in (system.router, auth.router, users.router, lists.router, cards.router, catalog.router, imports.router, printing.router, ai.router,
          photos.router, species.router, suggestions.router):
    app.include_router(r)



@app.exception_handler(AiUnavailable)
async def ai_unavailable(_: Request, error: AiUnavailable) -> JSONResponse:
    """Falha da IA chega à tela com a mensagem pronta e o motivo (cota, chave, limite...)."""
    status = 429 if error.reason in ("daily_limit", "quota") else 422 if error.reason in ("bad_file", "too_large") else 503
    return JSONResponse({"detail": error.message, "reason": error.reason}, status_code=status)


app.mount("/media", StaticFiles(directory=images_dir(), check_dir=False), name="media")
