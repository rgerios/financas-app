"""Carga inicial: categorias fixas + cartão, fatura, regras e lançamentos lidos de um JSON.

Dados reais ficam em `seed.local.json`, na mesma pasta do banco (fora do Git).
Sem esse arquivo, carrega os dados fictícios de `seed.example.json`.
A variável FINANCAS_SEED aponta para outro arquivo.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from . import db
from .classify import classify, norm, strip_installment

EXAMPLE_SEED = Path(__file__).resolve().parent / "seed.example.json"

CATEGORIES = [
    ("Alimentação", "#ff8a65"),
    ("Padaria & Doces", "#ffd166"),
    ("Mercado", "#7cf0c9"),
    ("Combustível", "#5ab0ff"),
    ("Saúde & Fitness", "#4ade80"),
    ("Beleza & Bem-estar", "#f472b6"),
    ("Compras & Vestuário", "#a78bfa"),
    ("Educação", "#38bdf8"),
    ("Doações & Igreja", "#c4b5fd"),
    ("Automotivo", "#94a3b8"),
    ("Outros", "#6b7280"),
]

def cents(value: str) -> int:
    return int(value.replace(".", "").replace(",", ""))


def iso(ddmm: str, year: int) -> str:
    d, m = ddmm.split("/")
    return f"{year}-{m}-{d}"


def seed_path() -> Path:
    explicit = os.getenv("FINANCAS_SEED")
    if explicit:
        return Path(explicit)  # caminho errado deve falhar, não cair no exemplo
    local = db.db_path().parent / "seed.local.json"
    return local if local.exists() else EXAMPLE_SEED


def seed_if_empty(con: sqlite3.Connection) -> bool:
    if con.execute("SELECT 1 FROM cards LIMIT 1").fetchone():
        return False

    data = json.loads(seed_path().read_text(encoding="utf-8"))
    card, st = data["card"], data["statement"]

    con.executemany("INSERT INTO categories (name, color) VALUES (?, ?)", CATEGORIES)
    cat = {r["name"]: r["id"] for r in con.execute("SELECT id, name FROM categories")}

    con.executemany(
        "INSERT INTO rules (pattern, merchant, category_id, confident) VALUES (?, ?, ?, ?)",
        [(norm(p), m, cat[c], int(ok)) for p, m, c, ok in data["rules"]],
    )

    card_id = con.execute(
        "INSERT INTO cards (name, last4, issuer) VALUES (?, ?, NULL)", (card["name"], card["last4"])
    ).lastrowid
    stmt_id = con.execute(
        "INSERT INTO statements (card_id, label, ref_month, period_start, period_end) "
        "VALUES (?, ?, ?, ?, ?)",
        (card_id, st["label"], st["ref_month"], st["period_start"], st["period_end"]),
    ).lastrowid

    def insert(date, desc, city, amount, kind, n=None, total=None):
        merchant, category_id, source = classify(con, desc)
        con.execute(
            "INSERT INTO transactions (statement_id, posted_on, raw_description, merchant, city, "
            "amount_cents, kind, inst_number, inst_total, category_id, category_source) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (stmt_id, iso(date, st["year"]), strip_installment(desc), merchant, city.upper(),
             cents(amount), kind, n, total, category_id, source),
        )

    for date, desc, city, amount in data["purchases"]:
        insert(date, desc, city, amount, "avista")
    for date, desc, city, amount, n, total in data["installments"]:
        insert(date, desc, city, amount, "parcela", n, total)
    return True
