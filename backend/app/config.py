from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://pokedex:pokedex@localhost:5432/pokedex"
    images_dir: str = "/data/images"
    seed_dir: str = "/seed"
    tcgdex_base: str = "https://api.tcgdex.net/v2"
    ptcg_raw_base: str = "https://raw.githubusercontent.com/PokemonTCG/pokemon-tcg-data/master"
    http_concurrency: int = 8
    auto_bootstrap: bool = True


settings = Settings()
