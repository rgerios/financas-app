"""Leitor do extrato de conta corrente em CSV.

Layout esperado:
    Extrato Conta Corrente
    Conta ;00000000
    Período ;01/09/2026 a 30/11/2026
    Saldo ;1.234,56

    Data Lançamento;Histórico;Descrição;Valor;Saldo
    15/01/2030;Compra no débito;Estabelecimento (22) Cidade (13) Bra;-10,00;90,00

Lançamentos do mais novo para o mais antigo, com saldo após cada um.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from .classify import norm

MAX_ROWS = 20_000
HEADER = ["data lancamento", "historico", "descricao", "valor", "saldo"]
_MONEY = re.compile(r"^-?(\d{1,3}(\.\d{3})*|\d+),\d{2}$")


class StatementError(ValueError):
    pass


def money(text: str) -> int:
    s = text.strip()
    if not _MONEY.match(s):
        raise StatementError(f"valor inválido: '{text}'")
    return int(s.replace(".", "").replace(",", ""))


def day(text: str) -> str:
    try:
        return datetime.strptime(text.strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        raise StatementError(f"data inválida: '{text}'") from None


def split_debit(description: str) -> tuple[str, str | None]:
    """Separa a descrição de largura fixa do cartão de débito: nome(22) cidade(13) país(3)."""
    if len(description) == 38 and description[-3:].isalpha():
        name, city = description[:22].strip(), description[22:35].strip()
        if name:
            return name, city.upper() or None
    return " ".join(description.split()), None


def parse(text: str) -> dict:
    lines = text.lstrip("﻿").splitlines()
    meta: dict[str, str] = {}
    start = None
    for i, line in enumerate(lines[:20]):
        cells = [c.strip() for c in line.split(";")]
        if [norm(c) for c in cells] == HEADER:
            start = i
            break
        if len(cells) >= 2:
            meta[norm(cells[0])] = cells[1]
    if start is None:
        raise StatementError("Não encontrei o cabeçalho 'Data Lançamento;Histórico;Descrição;Valor;Saldo'")
    number = meta.get("conta", "")
    if not re.match(r"^[0-9-]{4,20}$", number):
        raise StatementError("Número da conta ausente ou inválido no início do arquivo")
    period = re.match(r"^(\S+) a (\S+)$", meta.get("periodo", ""))
    if not period:
        raise StatementError("Período ausente no início do arquivo")
    period_start, period_end = day(period[1]), day(period[2])

    rows = []
    reader = csv.reader(io.StringIO("\n".join(lines[start + 1:])), delimiter=";", quoting=csv.QUOTE_NONE)
    for line, cells in enumerate(reader, start=start + 2):
        if not any(c.strip() for c in cells):
            continue
        try:
            if len(cells) != 5:
                raise StatementError(f"esperadas 5 colunas, vieram {len(cells)}")
            posted_on, kind = day(cells[0]), " ".join(cells[1].split())
            raw = cells[2].strip()
            if not kind or not raw or len(raw) > 200:
                raise StatementError("histórico ou descrição vazios ou longos demais")
            if not period_start <= posted_on <= period_end:
                raise StatementError("data fora do período do arquivo")
            name, city = split_debit(raw) if norm(kind) == "compra no debito" else (" ".join(raw.split()), None)
            rows.append({"line": line, "posted_on": posted_on, "type": kind, "raw_description": raw,
                         "counterparty": name, "city": city,
                         "amount_cents": money(cells[3]), "balance_cents": money(cells[4])})
        except StatementError as e:
            raise StatementError(f"Linha {line}: {e}") from None
        if len(rows) > MAX_ROWS:
            raise StatementError(f"Arquivo com mais de {MAX_ROWS} lançamentos")
    if not rows:
        raise StatementError("O extrato não tem lançamentos")

    rows.reverse()  # do mais antigo ao mais novo
    if any(a["posted_on"] > b["posted_on"] for a, b in zip(rows, rows[1:])):
        raise StatementError("As datas não estão do lançamento mais novo para o mais antigo")
    for prev, cur in zip(rows, rows[1:]):
        if prev["balance_cents"] + cur["amount_cents"] != cur["balance_cents"]:
            raise StatementError(f"Linha {cur['line']}: o saldo não fecha. O arquivo pode estar cortado ou editado.")
    seq: dict[str, int] = {}
    for r in rows:
        seq[r["posted_on"]] = r["day_seq"] = seq.get(r["posted_on"], 0) + 1
    return {
        "account": number, "period_start": period_start, "period_end": period_end,
        "header_balance": money(meta["saldo"]) if meta.get("saldo") else None,
        "opening": rows[0]["balance_cents"] - rows[0]["amount_cents"],
        "closing": rows[-1]["balance_cents"], "rows": rows,
    }
