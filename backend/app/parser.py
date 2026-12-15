"""Parser do formato de lista do usuário.

Exemplo de `name`:
    "#106 Hitmonlee – 094/202 [preço ref. R$ 0,20 / 1,01 / 2,00]"
    "#124 Jynx (TG) – TG04/TG30 [preço ref. R$ ~14 (est.: US$ 2,50 no exterior)]"
    "#001 Bulbasaur IR – 166/165 [tenho hoje: Bulbasaur IR 133/132]"
    "#143 Snorlax (full art promo) – SVP 051"
    "#089 Muk & Muk de Alola-GX – 196/214 ou 197/214"

Funções puras, sem dependências: usadas no import, no preview e nos testes.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any

NOTE_AT_END = re.compile(r"\s*\[([^\[\]]*)\]\s*$")
DEX_PREFIX = re.compile(r"^#\s*(\d{1,4})\s+")
# separador entre nome e número: travessão/hífen com espaços dos dois lados
NAME_NUMBER_SEP = re.compile(r"\s+[–—-]\s+")
ALTERNATIVE_SEP = re.compile(r"\s+(?:ou|or)\s+", re.IGNORECASE)
NUMBER_TOKEN = re.compile(
    r"^(?:(?P<prefix>[A-Za-z][A-Za-z0-9-]*)\s+)?"
    r"(?P<num>[A-Za-z]*\d+[A-Za-z]*|\?)"
    r"(?:\s*/\s*(?P<total>[A-Za-z]*\d+|\?))?$"
)
BR_NUMBER = re.compile(r"\d+(?:\.\d{3})*(?:,\d+)?")

# sufixos de raridade que não fazem parte do nome impresso da carta
RARITY_TOKENS = {"IR", "SIR", "AR", "SAR", "FA", "UR", "HR", "TG", "GG", "CHR", "CSR", "RR", "SR", "ACE"}
# mecânicas que fazem parte do nome impresso, mas viram tag também
MECHANIC_TOKENS = {"ex", "EX", "V", "VMAX", "VSTAR", "V-UNION", "GX", "BREAK", "LV.X", "Prime", "LEGEND", "δ", "Star"}


@dataclass
class ParsedName:
    raw: str
    pokedex_number: int | None = None
    display_name: str = ""
    pokemon_name: str = ""
    variant_tags: list[str] = field(default_factory=list)
    card_number: str | None = None
    number_prefix: str | None = None
    number_lookup: str | None = None
    printed_total: str | None = None
    number_alternatives: list[str] = field(default_factory=list)
    price_min: float | None = None
    price_avg: float | None = None
    price_max: float | None = None
    price_currency: str | None = None
    price_raw_note: str | None = None
    owned_hint: str | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_number(value: str | None) -> str | None:
    """'094' -> '94', 'TG04' -> 'TG4', 'SWSH181' -> 'SWSH181', 'GG01' -> 'GG1'."""
    if not value:
        return None
    v = value.upper().replace(" ", "")
    if v == "?":
        return None
    m = re.match(r"^([A-Z]*)(\d+)([A-Z]*)$", v)
    if m:
        return f"{m.group(1)}{int(m.group(2))}{m.group(3)}"
    return v


def normalize_text(value: str | None) -> str:
    """minúsculas, sem acentos, sem pontuação — para comparação de nomes."""
    if not value:
        return ""
    v = unicodedata.normalize("NFKD", value)
    v = "".join(ch for ch in v if not unicodedata.combining(ch))
    v = v.replace("♀", " f ").replace("♂", " m ")
    v = v.lower().replace("'s ", " ").replace("’s ", " ")
    v = re.sub(r"[^a-z0-9]+", " ", v)
    return " ".join(v.split())


def parse_br_number(text: str) -> float | None:
    try:
        return float(text.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def parse_price_note(note: str) -> tuple[float | None, float | None, float | None, str | None]:
    """Extrai (min, avg, max, moeda) da nota de preço. Só considera o trecho em R$ fora de parênteses."""
    idx = note.find("R$")
    if idx < 0:
        return None, None, None, None
    main = note[idx + 2 :].split("(")[0]
    values = [v for v in (parse_br_number(x) for x in BR_NUMBER.findall(main)) if v is not None]
    if not values:
        return None, None, None, "BRL"
    if "médio" in main.lower() or "medio" in main.lower():
        return None, values[0], None, "BRL"
    if len(values) >= 3:
        return values[0], values[1], values[2], "BRL"
    if len(values) == 2:
        lo, hi = sorted(values)
        return lo, None, hi, "BRL"
    return None, values[0], None, "BRL"


def _split_name_tags(name_part: str) -> tuple[str, list[str]]:
    tags: list[str] = []
    for group in re.findall(r"\(([^()]*)\)", name_part):
        for piece in group.split(","):
            piece = piece.strip()
            if piece:
                tags.append(piece)
    base = re.sub(r"\s*\([^()]*\)", "", name_part).strip()
    lv = re.search(r"\s+(LV\.?\s*(?:\d+|X))\b", base, re.IGNORECASE)
    if lv:  # "Graveler LV.34": o nível vira tag, o nome fica "Graveler"
        tags.append(lv.group(1).upper().replace(" ", ""))
        base = (base[: lv.start()] + base[lv.end() :]).strip()
    tokens = base.split()
    kept: list[str] = []
    for tok in tokens:
        if tok in RARITY_TOKENS:
            tags.append(tok)
            continue
        kept.append(tok)
        clean = tok.split("-")[-1] if "-" in tok else tok
        if clean in MECHANIC_TOKENS:
            tags.append(clean)
    # normaliza tags comuns
    norm: list[str] = []
    for t in tags:
        tl = t.lower()
        if tl in ("chinês simplificado", "chines simplificado", "chinês", "chines"):
            t = "chinesa"
        if t not in norm:
            norm.append(t)
    return " ".join(kept), norm


def parse_number(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "card_number": None,
        "number_prefix": None,
        "number_lookup": None,
        "printed_total": None,
        "number_alternatives": [],
        "warnings": [],
    }
    text = text.strip()
    if not text:
        return out
    alternatives = [a.strip() for a in ALTERNATIVE_SEP.split(text) if a.strip()]
    parsed_alts = []
    for alt in alternatives:
        m = NUMBER_TOKEN.match(alt)
        parsed_alts.append(m)
    first = parsed_alts[0]
    if first is None:
        out["warnings"].append(f"número não reconhecido: {text!r}")
        out["card_number"] = text
        return out
    prefix, num, total = first.group("prefix"), first.group("num"), first.group("total")
    if num != "?":
        out["card_number"] = f"{prefix} {num}" if prefix else num
        out["number_lookup"] = normalize_number(num)
    else:
        out["warnings"].append("número da carta desconhecido (?)")
    out["number_prefix"] = prefix
    if total and total != "?":
        out["printed_total"] = total
    for m in parsed_alts[1:]:
        if m and m.group("num") != "?":
            n = normalize_number(m.group("num"))
            if n:
                out["number_alternatives"].append(n)
    if len(alternatives) > 1:
        out["warnings"].append(f"mais de um número possível: {text}")
    return out


def parse_name(raw: str) -> ParsedName:
    p = ParsedName(raw=raw)
    s = (raw or "").strip()

    notes: list[str] = []
    while True:
        m = NOTE_AT_END.search(s)
        if not m:
            break
        notes.insert(0, m.group(1).strip())
        s = s[: m.start()].rstrip()

    m = DEX_PREFIX.match(s)
    if m:
        p.pokedex_number = int(m.group(1))
        s = s[m.end() :]
    else:
        p.warnings.append("sem número da Pokédex (#NNN)")

    seps = list(NAME_NUMBER_SEP.finditer(s))
    name_part, number_part = s, ""
    if seps:
        last = seps[-1]
        candidate = s[last.end() :]
        if re.search(r"[\d?]", candidate):
            name_part, number_part = s[: last.start()], candidate
    if not number_part:
        p.warnings.append("sem número da carta")

    p.display_name = " ".join(name_part.split())
    p.pokemon_name, p.variant_tags = _split_name_tags(p.display_name)

    if number_part:
        num = parse_number(number_part)
        p.card_number = num["card_number"]
        p.number_prefix = num["number_prefix"]
        p.number_lookup = num["number_lookup"]
        p.printed_total = num["printed_total"]
        p.number_alternatives = num["number_alternatives"]
        p.warnings.extend(num["warnings"])

    raw_notes: list[str] = []
    for note in notes:
        low = note.lower()
        if low.startswith("tenho hoje"):
            p.owned_hint = note.split(":", 1)[1].strip() if ":" in note else note
            raw_notes.append(note)
            continue
        if "r$" in low or "preço" in low or "preco" in low:
            lo, avg, hi, cur = parse_price_note(note)
            if p.price_min is None and p.price_avg is None and p.price_max is None:
                p.price_min, p.price_avg, p.price_max, p.price_currency = lo, avg, hi, cur
        raw_notes.append(note)
    if raw_notes:
        p.price_raw_note = " | ".join(raw_notes)
    return p


def parse_owned_hint(hint: str) -> tuple[str, str | None]:
    """'Bulbasaur IR 133/132' -> ('Bulbasaur IR', '133')."""
    m = re.search(r"\s(\S+)\s*/\s*\S+\s*$", hint)
    if m:
        name = hint[: m.start()].strip()
        return name, normalize_number(m.group(1))
    return hint.strip(), None


def extract_items(data: Any) -> list[dict[str, Any]]:
    """Aceita lista pura ou objetos {cards|data|items: [...]}."""
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("cards", "data", "items"):
            if isinstance(data.get(key), list):
                return [x for x in data[key] if isinstance(x, dict)]
    raise ValueError("JSON não reconhecido: esperado uma lista de cartas")


def item_fields(item: dict[str, Any]) -> dict[str, Any]:
    """Campos estruturais de um item do JSON (além do name)."""
    set_obj = item.get("set") if isinstance(item.get("set"), dict) else {}
    images = item.get("images") if isinstance(item.get("images"), dict) else {}
    set_alias = item.get("setId") or set_obj.get("id")
    printed_total = set_obj.get("printedTotal")
    return {
        "name": str(item.get("name") or "").strip(),
        "position": item.get("number") if isinstance(item.get("number"), int) else None,
        "set_alias": str(set_alias).strip().lower() if set_alias else None,
        "set_name_raw": set_obj.get("name"),
        "set_printed_total": printed_total if isinstance(printed_total, int) and printed_total > 0 else None,
        "default_image": (images.get("defaultImage") or images.get("large") or "").strip() or None,
    }
