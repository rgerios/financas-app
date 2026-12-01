from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import analytics, auth, bank, db, security
from .analyzers import REGISTRY, NotConfigured
from .classify import classify, norm, strip_installment
from .importer import parse_csv
from .migrate import migrate
from .seed import seed_if_empty

# folga em torno do ciclo da fatura para a data de um lançamento
DATE_TOLERANCE = timedelta(days=45)

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI):
    with db.session() as con:
        migrate(con)
        seed_if_empty(con)
    yield


app = FastAPI(title="Finanças · Raio-X", version="0.3.0", lifespan=lifespan)
security.install(app)
app.include_router(auth.router)
app.include_router(bank.router)

# scope="function": o commit acontece antes de a resposta ser enviada
DB = Depends(db.get_db, scope="function")


# ---------- modelos ----------
class TxIn(BaseModel):
    posted_on: date
    description: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(
        ge=Decimal("0.01"), le=Decimal("1000000"), decimal_places=2, description="Valor em reais, ex.: 129.90"
    )
    city: Optional[str] = None
    kind: Literal["avista", "parcela"] = "avista"
    inst_number: Optional[int] = Field(default=None, ge=1, le=99)
    inst_total: Optional[int] = Field(default=None, ge=1, le=99)
    category_id: Optional[int] = None
    statement_id: Optional[int] = None


class TxPatch(BaseModel):
    category_id: Optional[int] = None
    notes: Optional[str] = None
    apply_to_merchant: bool = False


class StatementIn(BaseModel):
    card_last4: str = Field(pattern=r"^[0-9]{4}$")
    card_name: Optional[str] = Field(default=None, max_length=60)
    label: Optional[str] = Field(default=None, max_length=80)
    ref_month: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    period_start: date
    period_end: date
    csv: Optional[str] = Field(default=None, max_length=1_000_000)
    dry_run: bool = False


# ---------- regras de lançamento (cadastro manual e importação) ----------
def _check_tx(body: TxIn, period_start: date, period_end: date) -> Optional[str]:
    if not body.description.strip() or not strip_installment(body.description):
        return "Descrição vazia"
    if body.kind == "parcela" and not (body.inst_number and body.inst_total):
        return "Parcela exige inst_number e inst_total"
    if body.kind == "parcela" and body.inst_number > body.inst_total:
        return "inst_number não pode exceder inst_total"
    start, end = period_start - DATE_TOLERANCE, period_end + DATE_TOLERANCE
    if body.kind == "parcela":
        # a data é a da compra original: pode ser anterior em um mês por parcela já cobrada
        start -= timedelta(days=31 * (body.inst_number - 1))
    if not start <= body.posted_on <= end:
        return f"Data fora da fatura: use entre {start:%d/%m/%Y} e {end:%d/%m/%Y}"
    return None


def _cents(amount: Decimal) -> int:
    return int((amount * 100).quantize(Decimal("1")))


def _insert_tx(con: sqlite3.Connection, statement_id: int, body: TxIn, merchant: str,
               category_id: int, source: str) -> int:
    return con.execute(
        "INSERT INTO transactions (statement_id, posted_on, raw_description, merchant, city, amount_cents, "
        "kind, inst_number, inst_total, category_id, category_source) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (statement_id, body.posted_on.isoformat(), strip_installment(body.description), merchant,
         (body.city or "").upper() or None, _cents(body.amount),
         body.kind, body.inst_number, body.inst_total, category_id, source),
    ).lastrowid


# ---------- infra ----------
@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/statements")
def statements(con: sqlite3.Connection = DB):
    rows = con.execute(
        "SELECT s.id, s.label, s.ref_month, s.period_start, s.period_end, c.last4 "
        "FROM statements s JOIN cards c ON c.id = s.card_id ORDER BY s.ref_month DESC"
    ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/statements")
def create_statement(body: StatementIn, con: sqlite3.Connection = DB):
    """Cria uma fatura, opcionalmente com os lançamentos de um CSV. Tudo ou nada."""
    if body.period_end < body.period_start:
        raise HTTPException(422, "O fim do ciclo é anterior ao início")
    if (body.period_end - body.period_start).days > 62:
        raise HTTPException(422, "O ciclo não pode passar de 62 dias")
    card = con.execute("SELECT id FROM cards WHERE last4 = ?", (body.card_last4,)).fetchone()
    if card and con.execute(
        "SELECT 1 FROM statements WHERE card_id = ? AND ref_month = ?", (card["id"], body.ref_month)
    ).fetchone():
        raise HTTPException(409, "Já existe uma fatura desse cartão para esse mês de referência")

    entries, errors = [], []
    if body.csv is not None:
        rows, errors = parse_csv(body.csv, body.period_end)
        for line, item in rows:
            try:
                tx = TxIn(**item)
            except ValidationError as e:
                fields = ", ".join(sorted({str(x["loc"][0]) for x in e.errors()}))
                errors.append(f"Linha {line}: valor fora do permitido em: {fields}")
                continue
            problem = _check_tx(tx, body.period_start, body.period_end)
            if problem:
                errors.append(f"Linha {line}: {problem}")
            else:
                entries.append((tx, *classify(con, tx.description)))
    if errors:
        more = f" (e mais {len(errors) - 10})" if len(errors) > 10 else ""
        raise HTTPException(422, "; ".join(errors[:10]) + more)

    names = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM categories")}
    summary = {
        "count": len(entries),
        "total": sum(_cents(t.amount) for t, *_ in entries),
        "installments": sum(t.kind == "parcela" for t, *_ in entries),
        "needs_review": sum(source != "rule" for *_, source in entries),
    }
    if body.dry_run:
        preview = [
            {"posted_on": t.posted_on.isoformat(), "merchant": merchant, "category": names[category_id],
             "amount_cents": _cents(t.amount), "inst_number": t.inst_number, "inst_total": t.inst_total}
            for t, merchant, category_id, _ in entries
        ]
        return {**summary, "rows": preview}

    card_id = card["id"] if card else con.execute(
        "INSERT INTO cards (name, last4) VALUES (?, ?)",
        ((body.card_name or "").strip() or f"Cartão {body.card_last4}", body.card_last4),
    ).lastrowid
    label = (body.label or "").strip() or f"Fatura {analytics.month_label(body.ref_month)} · Cartão {body.card_last4}"
    statement_id = con.execute(
        "INSERT INTO statements (card_id, label, ref_month, period_start, period_end) VALUES (?,?,?,?,?)",
        (card_id, label, body.ref_month, body.period_start.isoformat(), body.period_end.isoformat()),
    ).lastrowid
    for tx, merchant, category_id, source in entries:
        _insert_tx(con, statement_id, tx, merchant, category_id, source)
    con.commit()  # grava antes de responder: a tela recarrega em seguida
    return JSONResponse(status_code=201, content={**summary, "id": statement_id})


@app.delete("/api/statements/{statement_id}", status_code=204)
def delete_statement(statement_id: int, con: sqlite3.Connection = DB):
    if not con.execute("SELECT 1 FROM statements WHERE id = ?", (statement_id,)).fetchone():
        raise HTTPException(404, "Fatura não encontrada")
    if con.execute("SELECT COUNT(*) FROM statements").fetchone()[0] == 1:
        raise HTTPException(409, "Não é possível excluir a única fatura")
    con.execute("DELETE FROM statements WHERE id = ?", (statement_id,))  # lançamentos saem em cascata
    con.commit()


@app.get("/api/categories")
def categories(con: sqlite3.Connection = DB):
    return [dict(r) for r in con.execute("SELECT id, name, color FROM categories ORDER BY name")]


# ---------- raio-x ----------
@app.get("/api/xray")
def xray(statement_id: Optional[int] = None, con: sqlite3.Connection = DB):
    data = analytics.xray(con, statement_id)
    if data is None:
        raise HTTPException(404, "Nenhuma fatura cadastrada")
    return data


# ---------- transações ----------
@app.get("/api/transactions")
def list_transactions(
    statement_id: Optional[int] = None,
    q: Optional[str] = None,
    kind: Optional[Literal["avista", "parcela"]] = None,
    category_id: Optional[int] = None,
    needs_review: bool = False,
    limit: int = Query(500, le=2000),
    con: sqlite3.Connection = DB,
):
    st = analytics.get_statement(con, statement_id)
    if not st:
        return []
    rows = [t for t in analytics.load_transactions(con, st["id"])]
    if q:
        needle = norm(q)
        rows = [t for t in rows if needle in norm(t["merchant"]) or needle in norm(t["raw_description"])]
    if kind:
        rows = [t for t in rows if t["kind"] == kind]
    if category_id:
        rows = [t for t in rows if t["category_id"] == category_id]
    if needs_review:
        rows = [t for t in rows if t["needs_review"]]
    rows.sort(key=lambda t: (t["posted_on"], t["id"]), reverse=True)
    return rows[:limit]


def _get_tx(con: sqlite3.Connection, tx_id: int) -> dict:
    row = con.execute(analytics.TX_SQL + "WHERE t.id = ?", (tx_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Lançamento não encontrado")
    return analytics.serialize_tx(row)


@app.post("/api/transactions", status_code=201)
def create_transaction(body: TxIn, con: sqlite3.Connection = DB):
    st = analytics.get_statement(con, body.statement_id)
    if not st:
        raise HTTPException(404, "Fatura não encontrada")
    problem = _check_tx(body, date.fromisoformat(st["period_start"]), date.fromisoformat(st["period_end"]))
    if problem:
        raise HTTPException(422, problem)

    merchant, category_id, source = classify(con, body.description)
    if body.category_id:
        if not con.execute("SELECT 1 FROM categories WHERE id = ?", (body.category_id,)).fetchone():
            raise HTTPException(422, "Categoria inválida")
        category_id, source = body.category_id, "manual"
    return _get_tx(con, _insert_tx(con, st["id"], body, merchant, category_id, source))


@app.patch("/api/transactions/{tx_id}")
def patch_transaction(tx_id: int, body: TxPatch, con: sqlite3.Connection = DB):
    tx = _get_tx(con, tx_id)
    if body.notes is not None:
        con.execute("UPDATE transactions SET notes = ? WHERE id = ?", (body.notes, tx_id))
    if body.category_id is not None:
        if not con.execute("SELECT 1 FROM categories WHERE id = ?", (body.category_id,)).fetchone():
            raise HTTPException(422, "Categoria inválida")
        if body.apply_to_merchant:
            con.execute(
                "UPDATE transactions SET category_id = ?, category_source = 'manual' WHERE merchant = ?",
                (body.category_id, tx["merchant"]),
            )
            # aprende: próximas faturas com essa descrição já entram na categoria certa
            pattern = norm(strip_installment(tx["raw_description"]))
            con.execute(
                "INSERT INTO rules (pattern, merchant, category_id, confident) VALUES (?,?,?,1) "
                "ON CONFLICT(pattern) DO UPDATE SET category_id = excluded.category_id, confident = 1",
                (pattern, tx["merchant"], body.category_id),
            )
        else:
            con.execute(
                "UPDATE transactions SET category_id = ?, category_source = 'manual' WHERE id = ?",
                (body.category_id, tx_id),
            )
    return _get_tx(con, tx_id)


@app.delete("/api/transactions/{tx_id}", status_code=204)
def delete_transaction(tx_id: int, con: sqlite3.Connection = DB):
    _get_tx(con, tx_id)
    con.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))


# ---------- camada de análise (IA plugável) ----------
@app.get("/api/analysis/providers")
def providers():
    out = []
    for a in REGISTRY.values():
        ok, msg = a.available()
        out.append({"name": a.name, "label": a.label, "ready": ok, "message": msg})
    return out


@app.post("/api/analysis/{name}")
def run_analysis(name: str, statement_id: Optional[int] = None, con: sqlite3.Connection = DB):
    analyzer = REGISTRY.get(name)
    if not analyzer:
        raise HTTPException(404, f"Analisador '{name}' não existe")
    data = analytics.xray(con, statement_id)
    if data is None:
        raise HTTPException(404, "Nenhuma fatura cadastrada")
    rows = analytics.load_transactions(con, data["statement"]["id"])
    try:
        return {"provider": name, "insights": analyzer.analyze(data, rows)}
    except NotConfigured as e:
        return JSONResponse(status_code=501, content={"detail": str(e)})


# ---------- front-end estático (deve ser o último mount) ----------
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
