import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


PASSWORD = "senha-de-teste-123"


@pytest.fixture()
def client(monkeypatch):
    tmp = tempfile.mkdtemp()
    monkeypatch.setenv("FINANCAS_DB", os.path.join(tmp, "t.db"))
    monkeypatch.setenv("FINANCAS_SEED", str(Path(__file__).resolve().parents[1] / "backend/app/seed.example.json"))
    from fastapi.testclient import TestClient
    from app import auth
    from app.main import app

    monkeypatch.setattr(auth, "ITERATIONS", 1000)  # só para os testes ficarem rápidos
    auth.reset_attempts()
    with TestClient(app, base_url="http://localhost") as c:
        assert c.post("/api/auth/setup", json={"password": PASSWORD}).status_code == 204
        yield c


def test_totais_batem_com_a_fatura(client):
    k = client.get("/api/xray").json()["kpis"]
    assert k["avista"] == 76195
    assert k["parcelado"] == 48000
    assert k["total"] == 124195
    assert k["avista_count"] == 8 and k["parcela_count"] == 4


def test_categorias_somam_o_total(client):
    x = client.get("/api/xray").json()
    assert sum(c["total"] for c in x["by_category"]) == x["kpis"]["total"]
    assert sum(d["total"] for d in x["by_day"]) == x["kpis"]["avista"]
    assert sum(m["total"] for m in x["by_city"]) == x["kpis"]["total"]


def test_projecao_de_parcelas(client):
    inst = client.get("/api/xray").json()["installments"]
    assert inst["ending_now"] == {"count": 1, "total": 6000}
    assert inst["committed_next"] == 42000
    assert [p["label"] for p in inst["projection"]][:2] == ["dez/26", "jan/27"]


def test_crud_e_aprendizado_de_categoria(client):
    cats = {c["name"]: c["id"] for c in client.get("/api/categories").json()}
    txs = client.get("/api/transactions", params={"q": "salao demo"}).json()
    assert len(txs) == 4 and all(t["needs_review"] for t in txs)

    r = client.patch(f"/api/transactions/{txs[0]['id']}",
                     json={"category_id": cats["Beleza & Bem-estar"], "apply_to_merchant": True})
    assert r.status_code == 200 and r.json()["category_source"] == "manual"
    assert not any(t["needs_review"] for t in client.get("/api/transactions", params={"q": "salao demo"}).json())

    new = client.post("/api/transactions", json={
        "posted_on": "2026-11-25", "description": "SALAO DEMO", "amount": "88.50", "city": "cidade a"})
    assert new.status_code == 201
    body = new.json()
    assert body["amount_cents"] == 8850 and body["category"] == "Beleza & Bem-estar"
    assert client.get("/api/xray").json()["kpis"]["avista"] == 76195 + 8850

    assert client.delete(f"/api/transactions/{body['id']}").status_code == 204
    assert client.get("/api/xray").json()["kpis"]["total"] == 124195


def test_validacoes(client):
    bad = client.post("/api/transactions", json={
        "posted_on": "2026-11-25", "description": "X", "amount": "10", "kind": "parcela"})
    assert bad.status_code == 422
    assert client.post("/api/transactions", json={
        "posted_on": "2026-11-25", "description": "X", "amount": "-1"}).status_code == 422


@pytest.mark.parametrize("extra", [
    {"amount": "0.001"}, {"amount": "10.005"}, {"amount": "1000000.01"},
    {"posted_on": "2020-01-01"}, {"posted_on": "2027-06-01"},
    {"kind": "parcela", "inst_number": 1, "inst_total": 100},
])
def test_rejeita_valor_e_data_invalidos(client, extra):
    body = {"posted_on": "2026-11-20", "description": "X", "amount": "10", **extra}
    assert client.post("/api/transactions", json=body).status_code == 422


def test_aceita_limites_e_parcela_antiga(client):
    base = {"posted_on": "2026-11-20", "description": "X"}
    for amount in ("0.01", "1000000"):
        assert client.post("/api/transactions", json={**base, "amount": amount}).status_code == 201
    old = {**base, "posted_on": "2026-02-11", "amount": "10", "kind": "parcela",
           "inst_number": 10, "inst_total": 12}
    assert client.post("/api/transactions", json=old).status_code == 201


def test_texto_separa_parcelas_novas(client):
    first = client.get("/api/xray").json()["insights"][0]["text"]
    assert "R$ 160,00 vêm de parcelamentos que já estavam em andamento (2)" in first
    assert "R$ 320,00 são primeiras parcelas (2)" in first


CSV = """data;descricao;valor;cidade;parcela
05/12;PADARIA EXEMPLO;25,50;CIDADE A;
10/11;LOJA AMOSTRA;1.234,56;CIDADE B;2/10
"""
NOVA = {"card_last4": "0000", "ref_month": "2026-12", "period_start": "2026-11-21", "period_end": "2026-12-20"}


def test_previa_nao_grava_e_importacao_grava(client):
    previa = client.post("/api/statements", json={**NOVA, "csv": CSV, "dry_run": True})
    assert previa.status_code == 200 and previa.json()["total"] == 126006
    assert len(client.get("/api/statements").json()) == 1

    r = client.post("/api/statements", json={**NOVA, "csv": CSV})
    assert r.status_code == 201 and r.json()["count"] == 2
    k = client.get("/api/xray").json()["kpis"]  # a mais recente vira o padrão
    assert (k["avista"], k["parcelado"]) == (2550, 123456)
    assert client.post("/api/statements", json={**NOVA, "csv": CSV}).status_code == 409

    assert client.delete(f"/api/statements/{r.json()['id']}").status_code == 204
    assert client.get("/api/xray").json()["kpis"]["total"] == 124195
    only = client.get("/api/statements").json()[0]["id"]
    assert client.delete(f"/api/statements/{only}").status_code == 409


@pytest.mark.parametrize("linha", [
    "05/12;X;1.234;;", "05/12;X;-10,00;;", "31/02;X;10,00;;", "01/01/2020;X;10,00;;",
    "05/12;X;10,00;;3/2", "05/12;X;10,00;;abc", "05/12;;10,00;;", "05/12;X;10,00",
    "05/12;X;0,00;;", '05/12;"X;10,00;;',
])
def test_linha_ruim_cancela_tudo(client, linha):
    csv = f"data;descricao;valor;cidade;parcela\n06/12;OK;1,00;;\n{linha}\n"
    r = client.post("/api/statements", json={**NOVA, "csv": csv})
    assert r.status_code == 422 and "linha" in r.json()["detail"].lower()
    assert len(client.get("/api/statements").json()) == 1


def test_formatos_alternativos_e_virada_de_ano(client):
    csv = '\ufeffData,Descrição,Valor\n28/12,A,"10,50"\n2027-01-05,B,20.25\n'
    r = client.post("/api/statements", json={
        "card_last4": "1111", "ref_month": "2027-01", "period_start": "2026-12-21",
        "period_end": "2027-01-20", "csv": csv, "dry_run": True})
    assert r.status_code == 200, r.text
    assert [t["posted_on"] for t in r.json()["rows"]] == ["2026-12-28", "2027-01-05"]
    assert r.json()["total"] == 3075


def test_fatura_vazia_cabecalho_e_periodo(client):
    assert client.post("/api/statements", json={**NOVA, "csv": "a;b\n1;2"}).status_code == 422
    assert client.post("/api/statements", json={**NOVA, "period_end": "2026-11-01"}).status_code == 422
    r = client.post("/api/statements", json=NOVA)
    assert r.status_code == 201 and r.json()["count"] == 0
    assert client.get("/api/xray").json()["kpis"]["total"] == 0


def test_ia_ainda_nao_configurada(client):
    provs = {p["name"]: p for p in client.get("/api/analysis/providers").json()}
    assert provs["regras"]["ready"] and not provs["llm"]["ready"]
    assert client.post("/api/analysis/llm").status_code == 501
    assert client.post("/api/analysis/regras").json()["insights"]
