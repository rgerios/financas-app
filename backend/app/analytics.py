"""Cálculos do Raio-X. Tudo em centavos; o front formata.

A lista `insights` vem de analisadores plugáveis (ver analyzers.py).
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, timedelta

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
DIAS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
CIDADE_DESCONHECIDA = "Não informada"


def brl(cents: int) -> str:
    s = f"{cents / 100:,.2f}"
    return "R$ " + s.replace(",", "§").replace(".", ",").replace("§", ".")


def pct(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def add_months(ym: str, k: int) -> str:
    y, m = map(int, ym.split("-"))
    idx = y * 12 + (m - 1) + k
    return f"{idx // 12}-{idx % 12 + 1:02d}"


def month_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{MESES[int(m) - 1]}/{y[2:]}"


def get_statement(con: sqlite3.Connection, statement_id: int | None = None) -> dict | None:
    sql = (
        "SELECT s.*, c.last4, c.name AS card_name FROM statements s "
        "JOIN cards c ON c.id = s.card_id "
    )
    if statement_id:
        row = con.execute(sql + "WHERE s.id = ?", (statement_id,)).fetchone()
    else:
        row = con.execute(sql + "ORDER BY s.ref_month DESC, s.id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def serialize_tx(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["needs_review"] = d["category_source"] in ("rule_low", "default")
    return d


TX_SQL = (
    "SELECT t.*, c.name AS category, c.color AS color FROM transactions t "
    "JOIN categories c ON c.id = t.category_id "
)


def load_transactions(con: sqlite3.Connection, statement_id: int) -> list[dict]:
    rows = con.execute(
        TX_SQL + "WHERE t.statement_id = ? ORDER BY t.posted_on, t.id", (statement_id,)
    ).fetchall()
    return [serialize_tx(r) for r in rows]


def _group(rows: list[dict], key: str, extra: tuple[str, ...] = ()) -> list[dict]:
    acc: dict[str, dict] = {}
    for r in rows:
        g = acc.setdefault(r[key], {key: r[key], "total": 0, "count": 0, **{e: r[e] for e in extra}})
        g["total"] += r["amount_cents"]
        g["count"] += 1
    return sorted(acc.values(), key=lambda g: -g["total"])


def build_installments(rows: list[dict], ref_month: str) -> dict:
    parcelas = [r for r in rows if r["kind"] == "parcela"]
    items = []
    for r in parcelas:
        remaining = (r["inst_total"] or 0) - (r["inst_number"] or 0)
        items.append({
            "id": r["id"],
            "merchant": r["merchant"],
            "category": r["category"],
            "color": r["color"],
            "posted_on": r["posted_on"],
            "amount_cents": r["amount_cents"],
            "inst_number": r["inst_number"],
            "inst_total": r["inst_total"],
            "remaining": remaining,
            "remaining_cents": remaining * r["amount_cents"],
            "total_cents": (r["inst_total"] or 0) * r["amount_cents"],
            "ends_on": add_months(ref_month, remaining),
        })
    items.sort(key=lambda i: (i["remaining"], -i["amount_cents"]))

    horizon = max((i["remaining"] for i in items), default=0)
    projection = []
    for k in range(1, horizon + 1):
        active = [i for i in items if i["remaining"] >= k]
        ym = add_months(ref_month, k)
        projection.append({
            "month": ym,
            "label": month_label(ym),
            "total": sum(i["amount_cents"] for i in active),
            "count": len(active),
        })

    ending = [i for i in items if i["remaining"] == 0]
    return {
        "items": items,
        "projection": projection,
        "committed_next": projection[0]["total"] if projection else 0,
        "remaining_total": sum(i["remaining_cents"] for i in items),
        "ending_now": {"count": len(ending), "total": sum(i["amount_cents"] for i in ending)},
    }


def xray(con: sqlite3.Connection, statement_id: int | None = None) -> dict | None:
    st = get_statement(con, statement_id)
    if not st:
        return None
    rows = load_transactions(con, st["id"])
    avista = [r for r in rows if r["kind"] == "avista"]
    parcel = [r for r in rows if r["kind"] == "parcela"]

    total = sum(r["amount_cents"] for r in rows)
    total_av = sum(r["amount_cents"] for r in avista)
    total_pa = sum(r["amount_cents"] for r in parcel)

    # série diária (só à vista), preenchendo dias sem gasto
    dates = [date.fromisoformat(r["posted_on"]) for r in avista]
    start = min([date.fromisoformat(st["period_start"]), *dates])
    end = max([date.fromisoformat(st["period_end"]), *dates])
    days = (end - start).days + 1
    per_day: dict[str, int] = defaultdict(int)
    for r in avista:
        per_day[r["posted_on"]] += r["amount_cents"]
    by_day = [
        {"date": (start + timedelta(days=i)).isoformat(),
         "total": per_day.get((start + timedelta(days=i)).isoformat(), 0)}
        for i in range(days)
    ]

    wd = [{"label": DIAS[i], "total": 0, "count": 0} for i in range(7)]
    for r in avista:
        i = date.fromisoformat(r["posted_on"]).weekday()
        wd[i]["total"] += r["amount_cents"]
        wd[i]["count"] += 1

    cats: dict[int, dict] = {}
    for r in rows:
        c = cats.setdefault(r["category_id"], {
            "id": r["category_id"], "name": r["category"], "color": r["color"],
            "total": 0, "count": 0, "avista": 0, "parcelado": 0,
        })
        c["total"] += r["amount_cents"]
        c["count"] += 1
        c["avista" if r["kind"] == "avista" else "parcelado"] += r["amount_cents"]
    by_category = sorted(cats.values(), key=lambda c: -c["total"])
    for c in by_category:
        c["share"] = pct(c["total"], total)

    merchants = _group(rows, "merchant", extra=("category", "color"))
    for m in merchants:
        m["share"] = pct(m["total"], total)

    cities = _group([{**r, "city": r["city"] if r["city"] not in (None, "", "PE") else CIDADE_DESCONHECIDA}
                     for r in rows], "city")

    biggest = max(avista, key=lambda r: r["amount_cents"]) if avista else None
    review = [r for r in rows if r["needs_review"]]

    installments = build_installments(rows, st["ref_month"])

    data = {
        "statement": {
            "id": st["id"], "label": st["label"], "card": st["card_name"], "last4": st["last4"],
            "ref_month": st["ref_month"], "ref_label": month_label(st["ref_month"]),
            "period_start": start.isoformat(), "period_end": end.isoformat(), "period_days": days,
        },
        "kpis": {
            "total": total,
            "avista": total_av,
            "parcelado": total_pa,
            "parcelado_share": pct(total_pa, total),
            "tx_count": len(rows),
            "avista_count": len(avista),
            "parcela_count": len(parcel),
            "avg_ticket": round(total_av / len(avista)) if avista else 0,
            "daily_avg": round(total_av / days) if days else 0,
            "biggest": ({"merchant": biggest["merchant"], "amount": biggest["amount_cents"],
                         "date": biggest["posted_on"]} if biggest else None),
        },
        "by_category": by_category,
        "by_day": by_day,
        "by_weekday": wd,
        "top_merchants": merchants[:8],
        "by_city": cities,
        "installments": installments,
        "review": {"count": len(review), "total": sum(r["amount_cents"] for r in review)},
    }

    from .analyzers import run_builtin_insights  # evita import circular

    data["insights"] = run_builtin_insights(data, rows)
    return data
