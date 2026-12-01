"""Rotas e cálculos dos extratos bancários."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import bank_csv, db
from .analytics import brl, month_label, pct
from .classify import classify, norm

router = APIRouter(prefix="/api/bank", tags=["extratos"])
DB = Depends(db.get_db, scope="function")

# palpites genéricos (trecho do nome -> categoria); sempre marcados para revisão
HINTS = [
    ("netflix", "Assinaturas"), ("disney", "Assinaturas"), ("spotify", "Assinaturas"),
    ("sefaz", "Impostos e taxas"), ("detran", "Impostos e taxas"), ("municipio", "Impostos e taxas"),
    ("condominio", "Moradia"), ("universidade", "Educação"),
    ("farmacia", "Saúde & Fitness"), ("supermer", "Mercado"), ("combusti", "Combustível"),
    ("panificadora", "Padaria & Doces"), ("confeitaria", "Padaria & Doces"),
]
BY_TYPE = {"contratacao consorcio": "Consórcio", "compra seguro premiavel": "Seguros",
           "pagamento de convenio": "Impostos e taxas"}


class ImportIn(BaseModel):
    csv: str = Field(max_length=2_000_000)
    dry_run: bool = False


class BankTxPatch(BaseModel):
    category_id: int
    apply_to_counterparty: bool = False


def _categorize(con: sqlite3.Connection, row: dict, ids: dict[str, int]) -> tuple[int, int]:
    """(category_id, needs_review). Ordem: aprendido, regras do cartão, tipo, palpites, padrão."""
    learned = con.execute(
        "SELECT category_id FROM bank_rules WHERE counterparty = ?", (norm(row["counterparty"]),)
    ).fetchone()
    if learned:
        return learned["category_id"], 0
    kind, name = norm(row["type"]), norm(row["counterparty"])
    if kind == "compra no debito" and "Outros" in ids:
        _, category_id, source = classify(con, row["counterparty"])
        if source != "default":
            return category_id, int(source != "rule")
    if kind in BY_TYPE:
        return ids[BY_TYPE[kind]], 0
    for fragment, category in HINTS:
        if fragment in name and category in ids:
            return ids[category], 1
    if row["amount_cents"] > 0:
        return ids["Receitas"], 1
    return ids.get("Outros" if kind == "compra no debito" else "Pix a classificar", ids["Pix a classificar"]), 1


@router.post("/import")
def import_statement(body: ImportIn, con: sqlite3.Connection = DB):
    try:
        data = bank_csv.parse(body.csv)
    except bank_csv.StatementError as e:
        raise HTTPException(422, str(e)) from None

    ids = {r["name"]: r["id"] for r in con.execute("SELECT id, name FROM categories")}
    names = {v: k for k, v in ids.items()}
    account = con.execute("SELECT id FROM bank_accounts WHERE number = ?", (data["account"],)).fetchone()
    fresh = []
    for row in data["rows"]:
        exists = account and con.execute(
            "SELECT 1 FROM bank_transactions WHERE account_id = ? AND posted_on = ? AND type = ? "
            "AND raw_description = ? AND amount_cents = ? AND balance_cents = ?",
            (account["id"], row["posted_on"], row["type"], row["raw_description"],
             row["amount_cents"], row["balance_cents"]),
        ).fetchone()
        if not exists:
            category_id, review = _categorize(con, row, ids)
            fresh.append({**row, "category_id": category_id, "needs_review": review})

    summary = {
        "account": "••••" + data["account"][-4:],
        "period_start": data["period_start"], "period_end": data["period_end"],
        "total_rows": len(data["rows"]), "new_rows": len(fresh),
        "duplicates": len(data["rows"]) - len(fresh),
        "inflow": sum(r["amount_cents"] for r in fresh if r["amount_cents"] > 0),
        "outflow": -sum(r["amount_cents"] for r in fresh if r["amount_cents"] < 0),
        "needs_review": sum(r["needs_review"] for r in fresh),
        "opening": data["opening"], "closing": data["closing"], "header_balance": data["header_balance"],
    }
    if body.dry_run:
        summary["rows"] = [
            {**{k: r[k] for k in ("posted_on", "type", "counterparty", "city", "amount_cents")},
             "category": names[r["category_id"]]}
            for r in reversed(fresh)
        ]
        return summary
    if not fresh:
        raise HTTPException(409, "Todos os lançamentos desse arquivo já foram importados")

    account_id = account["id"] if account else con.execute(
        "INSERT INTO bank_accounts (number) VALUES (?)", (data["account"],)).lastrowid
    import_id = con.execute(
        "INSERT INTO bank_imports (account_id, period_start, period_end, tx_count) VALUES (?,?,?,?)",
        (account_id, data["period_start"], data["period_end"], len(fresh)),
    ).lastrowid
    # um dia pode chegar em partes (extratos sobrepostos): a ordem continua após o que já existe
    offsets = {r["posted_on"]: r["last"] for r in con.execute(
        "SELECT posted_on, MAX(day_seq) AS last FROM bank_transactions WHERE account_id = ? GROUP BY posted_on",
        (account_id,))}
    for r in fresh:
        offsets[r["posted_on"]] = offsets.get(r["posted_on"], 0) + 1
        con.execute(
            "INSERT INTO bank_transactions (account_id, import_id, posted_on, day_seq, type, raw_description, "
            "counterparty, city, amount_cents, balance_cents, category_id, needs_review) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (account_id, import_id, r["posted_on"], offsets[r["posted_on"]], r["type"], r["raw_description"],
             r["counterparty"], r["city"], r["amount_cents"], r["balance_cents"],
             r["category_id"], r["needs_review"]),
        )
    # se o arquivo traz o dia inteiro, a ordem dele prevalece (ex.: extrato mais antigo importado depois)
    days = {r["posted_on"] for r in fresh}
    con.executemany(
        "UPDATE bank_transactions SET day_seq = ? WHERE account_id = ? AND posted_on = ? AND type = ? "
        "AND raw_description = ? AND amount_cents = ? AND balance_cents = ?",
        [(r["day_seq"], account_id, r["posted_on"], r["type"], r["raw_description"],
          r["amount_cents"], r["balance_cents"]) for r in data["rows"] if r["posted_on"] in days],
    )
    con.commit()
    return JSONResponse(status_code=201, content={**summary, "id": import_id, "account_id": account_id})


@router.get("/accounts")
def accounts(con: sqlite3.Connection = DB):
    return [{"id": r["id"], "label": "Conta ••••" + r["number"][-4:]}
            for r in con.execute("SELECT * FROM bank_accounts ORDER BY id")]


@router.get("/imports")
def imports(account_id: int, con: sqlite3.Connection = DB):
    return [dict(r) for r in con.execute(
        "SELECT id, period_start, period_end, tx_count, created_at FROM bank_imports "
        "WHERE account_id = ? ORDER BY id DESC", (account_id,))]


@router.delete("/imports/{import_id}", status_code=204)
def delete_import(import_id: int, con: sqlite3.Connection = DB):
    row = con.execute("SELECT account_id FROM bank_imports WHERE id = ?", (import_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Importação não encontrada")
    con.execute("DELETE FROM bank_imports WHERE id = ?", (import_id,))
    con.execute("DELETE FROM bank_accounts WHERE id = ? AND NOT EXISTS "
                "(SELECT 1 FROM bank_imports WHERE account_id = ?)", (row["account_id"], row["account_id"]))


_SQL = ("SELECT t.*, c.name AS category, c.color, c.neutral FROM bank_transactions t "
        "JOIN categories c ON c.id = t.category_id WHERE t.account_id = ? ")


def _load(con: sqlite3.Connection, account_id: int) -> list[dict]:
    return [dict(r) for r in con.execute(_SQL + "ORDER BY t.posted_on, t.day_seq, t.id", (account_id,))]


@router.get("/transactions")
def transactions(account_id: int, month: Optional[str] = None, q: Optional[str] = None,
                 category_id: Optional[int] = None, needs_review: bool = False,
                 con: sqlite3.Connection = DB):
    needle = norm(q) if q else None
    return [
        r for r in reversed(_load(con, account_id))
        if (not month or r["posted_on"].startswith(month))
        and (not needle or needle in norm(r["counterparty"]) or needle in norm(r["type"]))
        and (not category_id or r["category_id"] == category_id)
        and (not needs_review or r["needs_review"])
    ]


@router.get("/pending")
def pending(account_id: int, con: sqlite3.Connection = DB):
    """Fila de revisão agrupada por nome: uma escolha resolve todos os lançamentos dele."""
    groups: dict[str, dict] = {}
    for r in _load(con, account_id):
        if not r["needs_review"]:
            continue
        g = groups.setdefault(norm(r["counterparty"]), {
            "tx_id": r["id"], "name": r["counterparty"], "count": 0, "inflow": 0, "outflow": 0,
            "category_id": r["category_id"]})
        g["count"] += 1
        g["inflow" if r["amount_cents"] > 0 else "outflow"] += abs(r["amount_cents"])
    return sorted(groups.values(), key=lambda g: -(g["inflow"] + g["outflow"]))


@router.patch("/transactions/{tx_id}", status_code=204)
def patch(tx_id: int, body: BankTxPatch, con: sqlite3.Connection = DB):
    tx = con.execute("SELECT * FROM bank_transactions WHERE id = ?", (tx_id,)).fetchone()
    if not tx:
        raise HTTPException(404, "Lançamento não encontrado")
    if not con.execute("SELECT 1 FROM categories WHERE id = ?", (body.category_id,)).fetchone():
        raise HTTPException(422, "Categoria inválida")
    targets = [tx_id]
    if body.apply_to_counterparty:
        key = norm(tx["counterparty"])
        targets = [r["id"] for r in con.execute("SELECT id, counterparty FROM bank_transactions")
                   if norm(r["counterparty"]) == key]
        con.execute("INSERT INTO bank_rules VALUES (?, ?) ON CONFLICT(counterparty) "
                    "DO UPDATE SET category_id = excluded.category_id", (key, body.category_id))
    con.executemany("UPDATE bank_transactions SET category_id = ?, needs_review = 0 WHERE id = ?",
                    [(body.category_id, i) for i in targets])


def _sides(r: dict) -> tuple[int, int]:
    """(entrada, saída) de um lançamento. Devolução abate o lado original em vez de inflar o outro."""
    kind, v = norm(r["type"]), r["amount_cents"]
    if kind == "pix recebido devolvido" and v < 0:
        return v, 0
    if kind == "pix enviado devolvido" and v > 0:
        return 0, -v
    return (v, 0) if v > 0 else (0, -v)


def _rank(rows: list[dict], side: int, limit: int = 8) -> list[dict]:
    acc: dict[str, dict] = {}
    for r in rows:
        value = _sides(r)[side]
        if value:
            g = acc.setdefault(norm(r["counterparty"]), {"name": r["counterparty"], "total": 0, "count": 0})
            g["total"] += value
            g["count"] += 1
    return sorted((g for g in acc.values() if g["total"] > 0), key=lambda g: -g["total"])[:limit]


def summarize(everything: list[dict], month: Optional[str]) -> Optional[dict]:
    rows = [r for r in everything if not month or r["posted_on"].startswith(month)]
    if not rows:
        return None
    real = [r for r in rows if not r["neutral"]]
    inflow = sum(_sides(r)[0] for r in real)
    outflow = sum(_sides(r)[1] for r in real)

    monthly: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in everything:
        if not r["neutral"]:
            i, o = _sides(r)
            monthly[r["posted_on"][:7]][0] += i
            monthly[r["posted_on"][:7]][1] += o

    cats: dict[int, dict] = {}
    for r in real:
        out = _sides(r)[1]
        if out:
            c = cats.setdefault(r["category_id"], {"name": r["category"], "color": r["color"], "total": 0, "count": 0})
            c["total"] += out
            c["count"] += 1
    by_category = sorted((c for c in cats.values() if c["total"] > 0), key=lambda c: -c["total"])
    for c in by_category:
        c["share"] = pct(c["total"], outflow)

    closing_by_day = {r["posted_on"]: r["balance_cents"] for r in rows}  # a última linha do dia vence

    neutral: dict[str, dict] = {}
    for r in rows:
        if r["neutral"]:
            n = neutral.setdefault(r["category"], {"name": r["category"], "inflow": 0, "outflow": 0})
            n["inflow" if r["amount_cents"] > 0 else "outflow"] += abs(r["amount_cents"])

    types: dict[str, dict] = {}
    for r in rows:
        t = types.setdefault(r["type"], {"name": r["type"], "count": 0, "net": 0})
        t["count"] += 1
        t["net"] += r["amount_cents"]

    debit = [r for r in real if norm(r["type"]) == "compra no debito"]
    cities: dict[str, int] = defaultdict(int)
    for r in debit:
        cities[r["city"] or "Não informada"] -= r["amount_cents"]

    # recorrente: saída para o mesmo nome em pelo menos 3 meses (usa todo o histórico)
    seen: dict[str, dict] = {}
    for r in everything:
        if not r["neutral"] and _sides(r)[1] > 0:
            g = seen.setdefault(norm(r["counterparty"]), {"name": r["counterparty"], "months": set(), "total": 0, "count": 0})
            g["months"].add(r["posted_on"][:7])
            g["total"] += _sides(r)[1]
            g["count"] += 1
    recurring = sorted(
        ({"name": g["name"], "months": len(g["months"]), "count": g["count"],
          "monthly_avg": round(g["total"] / len(g["months"]))} for g in seen.values() if len(g["months"]) >= 3),
        key=lambda g: -g["monthly_avg"])

    sources = _rank(real, 0)
    review = [r for r in rows if r["needs_review"]]
    insights = []
    if inflow > 0:
        result = inflow - outflow
        insights.append({"tone": "good" if result >= 0 else "warn",
                         "title": f"{'Sobraram' if result >= 0 else 'Faltaram'} {brl(abs(result))} no período",
                         "text": f"Entradas de {brl(inflow)} contra saídas de {brl(outflow)}, sem contar movimentações neutras."})
        if sources:
            insights.append({"tone": "info", "title": f"{pct(sources[0]['total'], inflow):.0f}% das entradas vêm de uma origem",
                             "text": f"{sources[0]['name']}: {brl(sources[0]['total'])}."})
    if recurring:
        insights.append({"tone": "info", "title": f"{len(recurring)} {'destino recorrente' if len(recurring) == 1 else 'destinos recorrentes'}",
                         "text": "Há saídas para os mesmos nomes em 3 meses ou mais. Veja a lista de recorrentes."})
    negative = sum(v < 0 for v in closing_by_day.values())
    if negative:
        insights.append({"tone": "warn", "title": f"{negative} dia(s) terminaram com saldo negativo",
                         "text": "Confira se houve uso de limite ou cobrança de juros."})
    if review:
        insights.append({"tone": "warn", "title": f"{len(review)} lançamentos a confirmar",
                         "text": "Os totais só ficam confiáveis depois de revisar. Marque como 'Transferência própria' o que for "
                                 "entre contas suas, para não contar como receita ou despesa."})

    return {
        "period": {"start": rows[0]["posted_on"], "end": rows[-1]["posted_on"], "count": len(rows)},
        "kpis": {"inflow": inflow, "outflow": outflow, "result": inflow - outflow,
                 "opening": rows[0]["balance_cents"] - rows[0]["amount_cents"],
                 "closing": rows[-1]["balance_cents"], "lowest_close": min(closing_by_day.values())},
        "months": sorted({r["posted_on"][:7] for r in everything}, reverse=True),
        "monthly": [{"month": m, "label": month_label(m), "inflow": v[0], "outflow": v[1]}
                    for m, v in sorted(monthly.items())],
        "balance": [{"date": d, "total": v} for d, v in closing_by_day.items()],
        "by_category": by_category,
        "top_destinations": _rank(real, 1),
        "top_sources": sources,
        "recurring": recurring[:12],
        "neutral": list(neutral.values()),
        "by_type": sorted(types.values(), key=lambda t: -t["count"]),
        "debit_cities": sorted(({"name": k, "total": v} for k, v in cities.items()), key=lambda c: -c["total"])[:8],
        "review": {"count": len(review)},
        "insights": insights,
    }


@router.get("/xray")
def bank_xray(account_id: int, month: Optional[str] = None, con: sqlite3.Connection = DB):
    data = summarize(_load(con, account_id), month)
    if data is None:
        raise HTTPException(404, "Nenhum lançamento nesse período")
    return data
