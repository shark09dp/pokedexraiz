import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import pipelines
from .config import settings
from .images import images_dir
from .routers import cards, catalog, imports, lists, printing, system
from .sources import close_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    images_dir()
    if settings.auto_bootstrap:
        pipelines.start("bootstrap")
    yield
    await close_client()


app = FastAPI(title="Pokédex TCG", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3010", "http://127.0.0.1:3010", "http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)
for r in (system.router, lists.router, cards.router, catalog.router, imports.router, printing.router):
    app.include_router(r)

app.mount("/media", StaticFiles(directory=images_dir(), check_dir=False), name="media")
