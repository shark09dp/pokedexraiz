"""Importação inteligente (F10): texto, planilha, print, foto ou PDF → itens no formato do JSON de lista.

A IA só extrai; o resultado passa pelo mesmo preview e pela mesma gravação da importação de JSON,
depois que o usuário confirma.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import Any
from xml.etree import ElementTree

from pydantic import BaseModel, Field

from .errors import AiUnavailable
from .prompts import Prompt
from .providers import Attachment, Part

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_TEXT_CHARS = 150_000
MAX_ROWS = 3000
MAX_COPIES = 20
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
TEXT_TYPES = {".txt", ".csv", ".tsv", ".md", ".json"}

IMPORT_PROMPT = Prompt("import", """\
Você extrai cartas de Pokémon TCG de listas enviadas por colecionadores brasileiros: texto colado, planilhas,
prints de lojas ou de outros apps, fotos de cartas ou de fichários e PDFs.

Para cada carta encontrada, preencha:
- name: o nome da carta como impresso (ex.: "Charizard ex", "Pikachu", "Professor's Research"). Sem número e sem raridade.
- pokedex_number: o número da Pokédex nacional do Pokémon (Charizard = 6). null para treinador ou energia, ou se não souber.
- card_number: o número impresso na carta, com o total se aparecer (ex.: "094/202", "TG04/TG30", "SVP 051"). null se não houver.
- set_code: o código oficial da coleção, se aparecer ou se o número e o contexto deixarem claro (ex.: "SVI", "PAL", "OBF", "MEW", "PAR"). null na dúvida.
- set_name: o nome da coleção como aparece (ex.: "151", "Escarlate e Violeta", "Evoluções em Paldea"). null se não aparecer.
- variant: raridade ou variante citada (ex.: "IR", "SIR", "full art", "reverse holo", "promo"). null se não houver.
- japanese: true só se o conteúdo indicar que a carta é japonesa.
- quantity: quantas cópias a lista cita (padrão 1).
- price_brl: preço em reais citado para a carta, como número (12,50 → 12.5). null se não houver ou se for outra moeda.
- note: qualquer detalhe útil que não coube nos campos (estado, idioma, observação). null se não houver.

Regras:
- Não invente cartas, números ou coleções. Se algo estiver ilegível, deixe o campo null e explique em warnings.
- Ignore cabeçalhos, totais, frete e itens que não são cartas (sleeves, caixas, boosters fechados).
- Em fotos de cartas, leia o número no canto inferior da carta.
- list_name: um nome curto para a lista, se o conteúdo sugerir um (ex.: título da planilha). null caso contrário.
""")


class ExtractedCard(BaseModel):
    name: str = Field(description="Nome da carta, sem número nem raridade")
    pokedex_number: int | None = None
    card_number: str | None = None
    set_code: str | None = None
    set_name: str | None = None
    variant: str | None = None
    japanese: bool = False
    quantity: int = 1
    price_brl: float | None = None
    note: str | None = None


class Extraction(BaseModel):
    cards: list[ExtractedCard]
    list_name: str | None = None
    warnings: list[str] = Field(default_factory=list)


# ---------- arquivo → partes ----------


def _xlsx_rows(data: bytes) -> list[list[str]]:
    """Lê todas as abas de um .xlsx só com a biblioteca padrão (valores, sem fórmulas)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    try:
        book = zipfile.ZipFile(io.BytesIO(data))
        shared: list[str] = []
        if "xl/sharedStrings.xml" in book.namelist():
            root = ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in si.iter(f"{{{ns['m']}}}t")) for si in root.findall("m:si", ns)]
        sheets = sorted(n for n in book.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        rows: list[list[str]] = []
        for name in sheets:
            root = ElementTree.fromstring(book.read(name))
            for row in root.iter(f"{{{ns['m']}}}row"):
                values = []
                for c in row.findall("m:c", ns):
                    kind, v = c.get("t"), c.find("m:v", ns)
                    if kind == "s" and v is not None and v.text and v.text.isdigit() and int(v.text) < len(shared):
                        values.append(shared[int(v.text)])
                    elif kind == "inlineStr":
                        values.append("".join(t.text or "" for t in c.iter(f"{{{ns['m']}}}t")))
                    else:
                        values.append(v.text if v is not None and v.text else "")
                if any(x.strip() for x in values):
                    rows.append(values)
                if len(rows) >= MAX_ROWS:
                    return rows
        return rows
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError):
        raise AiUnavailable("bad_file", "Não consegui ler esta planilha. Salve como .xlsx ou .csv e envie de novo.") from None


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def file_parts(file_name: str, content_type: str | None, data: bytes) -> list[Part]:
    if len(data) > MAX_FILE_BYTES:
        raise AiUnavailable("too_large", "O arquivo passa de 15 MB. Envie um arquivo menor ou divida em partes.")
    ext = ("." + file_name.rsplit(".", 1)[-1].lower()) if "." in file_name else ""
    if ext in IMAGE_TYPES:
        return [Attachment(IMAGE_TYPES[ext], data)]
    if ext == ".pdf" or content_type == "application/pdf":
        return [Attachment("application/pdf", data)]
    if ext == ".xlsx":
        rows = _xlsx_rows(data)
        return [f"Planilha {file_name}:\n" + "\n".join("\t".join(r) for r in rows)]
    if ext in TEXT_TYPES:
        text = _decode(data)
        if ext in (".csv", ".tsv"):  # normaliza para tabulação: separador ; ou , conforme o arquivo
            dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t") if text.strip() else csv.excel
            rows = list(csv.reader(io.StringIO(text), dialect))[:MAX_ROWS]
            text = "\n".join("\t".join(r) for r in rows)
        return [f"Arquivo {file_name}:\n{text[:MAX_TEXT_CHARS]}"]
    if ext in (".heic", ".heif"):
        raise AiUnavailable("bad_file", "Fotos HEIC do iPhone não são aceitas: exporte como JPG e envie de novo.")
    if ext == ".xls":
        raise AiUnavailable("bad_file", "Planilhas .xls antigas não são aceitas: salve como .xlsx ou .csv.")
    raise AiUnavailable("bad_file", "Formato não aceito. Envie texto, CSV, XLSX, PNG, JPG, WEBP ou PDF.")


# ---------- extração → formato do JSON de lista ----------


def _price(value: float) -> str:
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def to_raw_items(extraction: Extraction) -> list[dict[str, Any]]:
    """Cada cópia vira um item no formato dos JSONs do usuário, para o parser e o identificador de sempre."""
    items: list[dict[str, Any]] = []
    for card in extraction.cards:
        name = card.name.strip()
        if not name:
            continue
        label = f"#{card.pokedex_number:03d} {name}" if card.pokedex_number and 0 < card.pokedex_number < 2000 else name
        if card.variant:
            label += f" ({card.variant.strip()})"
        if card.card_number:
            label += f" – {card.card_number.strip()}"
        notes = []
        if card.price_brl is not None and card.price_brl > 0:
            notes.append(f"preço ref. R$ {_price(card.price_brl)}")
        if card.note:
            notes.append(card.note.strip().replace("[", "(").replace("]", ")"))
        label += "".join(f" [{n}]" for n in notes)
        set_name = (card.set_name or "").strip()
        if card.japanese:
            set_name = f"{set_name} (japonesa)".strip()
        item: dict[str, Any] = {"name": label, "source": "ai"}
        code = (card.set_code or "").strip()
        if code or set_name:
            item["set"] = {"id": code or None, "name": set_name or None}
        if code:
            item["setId"] = code
        items.extend(dict(item) for _ in range(max(1, min(card.quantity, MAX_COPIES))))
    return items
