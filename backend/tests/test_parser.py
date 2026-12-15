import json
import os
from pathlib import Path

import pytest

from app.parser import extract_items, item_fields, normalize_number, parse_name, parse_owned_hint

SEED_DIR = Path(os.environ.get("SEED_DIR", Path(__file__).resolve().parents[2] / "data" / "seed"))


def test_basic_with_price():
    p = parse_name("#106 Hitmonlee – 094/202 [preço ref. R$ 0,20 / 1,01 / 2,00]")
    assert p.pokedex_number == 106
    assert p.pokemon_name == "Hitmonlee"
    assert p.card_number == "094" and p.printed_total == "202" and p.number_lookup == "94"
    assert (p.price_min, p.price_avg, p.price_max) == (0.20, 1.01, 2.00)
    assert p.price_raw_note == "preço ref. R$ 0,20 / 1,01 / 2,00"


def test_note_with_inner_parentheses():
    p = parse_name("#111 Team Magma's Rhyhorn – 38/95 [preço ref. R$ ~2,39 (Liga lista como 38/97)]")
    assert p.pokemon_name == "Team Magma's Rhyhorn"
    assert p.card_number == "38" and p.printed_total == "95"
    assert p.price_avg == 2.39 and p.price_min is None
    assert "Liga lista como 38/97" in p.price_raw_note


def test_trainer_gallery():
    p = parse_name("#124 Jynx (TG) – TG04/TG30 [preço ref. R$ ~14 (est.: US$ 2,50 no exterior)]")
    assert p.pokemon_name == "Jynx" and "TG" in p.variant_tags
    assert p.card_number == "TG04" and p.number_lookup == "TG4" and p.printed_total == "TG30"
    assert p.price_avg == 14


def test_galarian_gallery_and_promos():
    assert parse_name("#046 Paras – GG32/GG70").number_lookup == "GG32"
    p = parse_name("#143 Snorlax (full art promo) – SVP 051")
    assert p.card_number == "SVP 051" and p.number_prefix == "SVP" and p.number_lookup == "51"
    assert parse_name("#134 Vaporeon V (promo) – SWSH181").number_lookup == "SWSH181"
    assert parse_name("#022 Fearow (promo) – XY57").number_lookup == "XY57"


def test_rarity_and_tags():
    p = parse_name("#003 Venusaur ex SIR – 198/165")
    assert p.pokemon_name == "Venusaur ex"
    assert "SIR" in p.variant_tags and "ex" in p.variant_tags
    p = parse_name("#052 Meowth (full art, selo 30 anos) – 144/128")
    assert p.variant_tags[:2] == ["full art", "selo 30 anos"]


def test_alternatives_and_unknown():
    p = parse_name("#089 Muk & Muk de Alola-GX – 196/214 ou 197/214")
    assert p.pokemon_name == "Muk & Muk de Alola-GX" and "GX" in p.variant_tags
    assert p.number_lookup == "196" and p.number_alternatives == ["197"]
    p = parse_name("#072 Tentacool – ?")
    assert p.card_number is None and p.warnings
    p = parse_name("#087 Dewgong – ?/094")
    assert p.card_number is None and p.printed_total == "094"


def test_chinese_code():
    p = parse_name("#077 Ponyta AR (chinês simplificado) – CBB4C 0107/07")
    assert p.number_prefix == "CBB4C" and p.card_number == "CBB4C 0107" and p.printed_total == "07"
    assert "chinesa" in p.variant_tags


def test_owned_hint():
    p = parse_name("#001 Bulbasaur IR – 166/165 [tenho hoje: Bulbasaur IR 133/132]")
    assert p.owned_hint == "Bulbasaur IR 133/132"
    assert parse_owned_hint(p.owned_hint) == ("Bulbasaur IR", "133")


def test_price_variants():
    assert parse_name("#1 X – 1/2 [preço ref. R$ 1,99 – 5,44]").price_min == 1.99
    p = parse_name("#1 X – 1/2 [preço ref. R$ médio 12,50 (foil 20 – 30)]")
    assert p.price_avg == 12.5 and p.price_max is None
    p = parse_name("#1 X – 1/2 [preço ref. …]")
    assert p.price_avg is None and p.price_raw_note == "preço ref. …"
    assert parse_name("#1 X – 1/2 [preço ref. R$ 1.299,90]").price_avg == 1299.90


def test_normalize_number():
    assert normalize_number("090") == "90"
    assert normalize_number("TG04") == "TG4"
    assert normalize_number("?") is None


def test_name_without_format():
    p = parse_name("Pikachu")
    assert p.display_name == "Pikachu" and p.pokedex_number is None and p.card_number is None


SEED_FILES = sorted(SEED_DIR.glob("*.json"))


@pytest.mark.skipif(not SEED_FILES, reason="sem arquivos de seed")
def test_all_seed_names():
    total = 0
    for f in SEED_FILES:
        items = extract_items(json.loads(f.read_text(encoding="utf-8")))
        for item in items:
            total += 1
            fields = item_fields(item)
            p = parse_name(fields["name"])
            assert p.pokedex_number is not None, fields["name"]
            assert p.pokemon_name, fields["name"]
            raw_number = fields["name"].split(" [")[0].rsplit(" – ", 1)[-1]
            if "?" not in raw_number.split("/")[0]:
                assert p.card_number, fields["name"]
                assert p.number_lookup, fields["name"]
            assert fields["set_alias"]
    assert total > 0


def test_level_tag():
    p = parse_name("#075 Graveler LV.34 – 57/123")
    assert p.pokemon_name == "Graveler" and "LV.34" in p.variant_tags
