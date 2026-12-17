import logging
import secrets

from pydantic import model_validator
from pydantic_settings import BaseSettings

log = logging.getLogger(__name__)


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://pokedex:pokedex@localhost:5432/pokedex"
    images_dir: str = "/data/images"
    seed_dir: str = "/seed"
    # Estúdio de fotos: sessões temporárias (apagadas em 24 h), fora do banco e do backup
    photos_dir: str = "/data/photo-sessions"
    tcgdex_base: str = "https://api.tcgdex.net/v2"
    ptcg_raw_base: str = "https://raw.githubusercontent.com/PokemonTCG/pokemon-tcg-data/master"
    http_concurrency: int = 8
    auto_bootstrap: bool = True

    # Usuários e sessão (F7)
    app_env: str = "development"
    secret_key: str = ""
    cookie_secure: bool = False
    # Se definido, o primeiro acesso exige este código (obrigatório em produção).
    setup_code: str = ""
    session_hours: int = 72
    # Atrás do Caddy: o IP de quem acessa vem do X-Forwarded-For (só para o limite de tentativas).
    trust_proxy: bool = False

    # IA (F9): reserva quando o administrador não cadastrou chave no Admin
    gemini_api_key: str = ""
    anthropic_api_key: str = ""

    @property
    def production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @model_validator(mode="after")
    def production_is_safe(self) -> "Settings":
        if self.production:
            if not self.cookie_secure:
                raise ValueError("Em produção, COOKIE_SECURE precisa ser true.")
            if len(self.secret_key) < 32:
                raise ValueError("Em produção, defina SECRET_KEY com ao menos 32 caracteres.")
            if len(self.setup_code) < 8:
                raise ValueError("Em produção, defina SETUP_CODE com ao menos 8 caracteres.")
        elif len(self.secret_key) < 32:
            # develop sem SECRET_KEY: chave aleatória por processo (as sessões caem a cada reinício).
            log.warning("SECRET_KEY ausente ou curta: usando uma chave temporária. Defina SECRET_KEY no .env.")
            self.secret_key = secrets.token_urlsafe(48)
        return self


settings = Settings()
