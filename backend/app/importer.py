"""Leitura de faturas em CSV. Só interpreta o texto; validação de negócio e gravação ficam nas rotas.

Cabeçalho: data;descricao;valor;cidade;parcela  (cidade e parcela são opcionais; aceita ';' ou ',').
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal

from .classify import norm

REQUIRED = ("data", "descricao", "valor")
MAX_ROWS = 2000

_BR = re.compile(r"^(\d{1,3}(\.\d{3})+|\d+),\d{1,2}$")  # 1.234,56
_PLAIN = re.compile(r"^\d+(\.\d{1,2})?$")               # 1234.56
_INSTALLMENT = re.compile(r"^(\d{1,2})\s*(?:/|de)\s*(\d{1,2})$", re.IGNORECASE)


def parse_amount(text: str) -> Decimal:
    s = text.replace("R$", "").strip()
    if s.startswith("-"):
        raise ValueError("valor negativo (pagamentos e estornos não são importados; remova a linha)")
    if _BR.match(s):
        return Decimal(s.replace(".", "").replace(",", "."))
    if _PLAIN.match(s):
        return Decimal(s)
    raise ValueError(f"valor inválido ou ambíguo: '{text}' (use 1234,56)")


def parse_date(text: str, period_end: date) -> date:
    """Aceita AAAA-MM-DD, dd/mm/aaaa ou dd/mm (ano mais recente que não passa do fim do ciclo)."""
    try:
        if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
            return date.fromisoformat(text)
        m = re.match(r"^(\d{1,2})/(\d{1,2})(?:/(\d{4}))?$", text)
        if m:
            day, month = int(m[1]), int(m[2])
            if m[3]:
                return date(int(m[3]), month, day)
            year = period_end.year
            if (month, day) > (period_end.month, period_end.day):
                year -= 1
            return date(year, month, day)
    except ValueError:
        pass
    raise ValueError(f"data inválida: '{text}'")


def parse_csv(text: str, period_end: date) -> tuple[list[tuple[int, dict]], list[str]]:
    """Retorna ([(linha, campos)], erros)."""
    text = text.lstrip("﻿")
    first = text.split("\n", 1)[0]
    delimiter = ";" if ";" in first else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    rows: list[tuple[int, dict]] = []
    errors: list[str] = []
    try:
        header = [norm(h) for h in next(reader, [])]
        missing = [c for c in REQUIRED if c not in header]
        if missing:
            return [], [f"Cabeçalho sem a(s) coluna(s): {', '.join(missing)}"]
        if len(set(header)) != len(header):
            return [], ["Cabeçalho com colunas repetidas"]
        for values in reader:
            line = reader.line_num
            if not any(v.strip() for v in values):
                continue
            if len(values) != len(header):
                errors.append(f"Linha {line}: {len(values)} colunas, o cabeçalho tem {len(header)}")
                continue
            if len(rows) >= MAX_ROWS:
                return [], [f"Arquivo com mais de {MAX_ROWS} lançamentos"]
            raw = {k: v.strip() for k, v in zip(header, values)}
            try:
                item = {
                    "posted_on": parse_date(raw["data"], period_end),
                    "description": raw["descricao"],
                    "amount": parse_amount(raw["valor"]),
                    "city": raw.get("cidade") or None,
                    "kind": "avista",
                }
                if raw.get("parcela"):
                    m = _INSTALLMENT.match(raw["parcela"])
                    if not m:
                        raise ValueError(f"parcela inválida: '{raw['parcela']}' (use 2/10)")
                    item.update(kind="parcela", inst_number=int(m[1]), inst_total=int(m[2]))
                rows.append((line, item))
            except ValueError as e:
                errors.append(f"Linha {line}: {e}")
    except csv.Error as e:
        errors.append(f"CSV malformado na linha {reader.line_num}: {e}")
    if not rows and not errors:
        errors.append("O arquivo não tem lançamentos")
    return rows, errors
