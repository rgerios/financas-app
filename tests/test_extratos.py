import pytest

from test_api import client  # noqa: F401  (client é uma fixture)

DEBITO = "Padaria Exemplo".ljust(22) + "Cidade A".ljust(13) + "Bra"
# (data, histórico, descrição, centavos), do mais antigo ao mais novo; tudo fictício
MOVS = [
    ("01/09/2026", "Pix recebido", "Empresa Ficticia", 500000),
    ("02/09/2026", "Compra no débito", DEBITO, -2550),
    ("05/09/2026", "Pix enviado ", "Internet Exemplo", -10000),
    ("05/09/2026", "Pix enviado ", "Internet Exemplo", -10000),  # idêntico e legítimo
    ("10/09/2026", "Pix recebido", "Pessoa Teste", 30000),
    ("11/09/2026", "Pix recebido devolvido", "Pessoa Teste", -30000),
    ("05/10/2026", "Pix enviado ", "Internet Exemplo", -10000),
    ("06/10/2026", "Pix enviado ", "Minha Outra Conta", -100000),
    ("05/11/2026", "Pix enviado ", "Internet Exemplo", -10000),
]


def br(cents):
    return f"{cents / 100:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")


def extrato(movs, opening=1000, start="01/09/2026", end="30/11/2026"):
    lines, balance = [], opening
    for day, kind, desc, value in movs:
        balance += value
        lines.append(f"{day};{kind};{desc};{br(value)};{br(balance)}")
    head = [" Extrato Conta Corrente ", "Conta ;00001234", f"Período ;{start} a {end}",
            f"Saldo ;{br(balance)}", "", "Data Lançamento;Histórico;Descrição;Valor;Saldo"]
    return "\n".join(head + lines[::-1]) + "\n"


def importar(client, text, **kw):
    return client.post("/api/bank/import", json={"csv": text, **kw})


def test_previa_nao_grava_e_extrai_debito(client):
    r = importar(client, extrato(MOVS), dry_run=True).json()
    assert (r["new_rows"], r["duplicates"], r["account"]) == (9, 0, "••••1234")
    padaria = next(t for t in r["rows"] if t["type"] == "Compra no débito")
    assert (padaria["counterparty"], padaria["city"]) == ("Padaria Exemplo", "CIDADE A")
    assert client.get("/api/bank/accounts").json() == []


def test_importa_mantem_identicos_e_nao_duplica(client):
    assert importar(client, extrato(MOVS)).status_code == 201
    assert importar(client, extrato(MOVS)).status_code == 409
    assert len(client.get("/api/bank/transactions?account_id=1").json()) == 9


@pytest.mark.parametrize("first,second", [((0, 4), (0, 9)), ((3, 9), (0, 9))])
def test_extratos_sobrepostos_em_qualquer_ordem(client, first, second):
    def pedaco(a, b):  # inclui cortes no meio de um dia
        return extrato(MOVS[a:b], opening=1000 + sum(m[3] for m in MOVS[:a]))

    assert importar(client, pedaco(*first)).status_code == 201
    assert importar(client, pedaco(*second)).status_code == 201
    x = client.get("/api/bank/xray?account_id=1").json()
    total = sum(m[3] for m in MOVS)
    assert x["period"]["count"] == 9
    assert (x["kpis"]["opening"], x["kpis"]["closing"]) == (1000, 1000 + total)


def test_totais_devolucao_neutras_e_aprendizado(client):
    importar(client, extrato(MOVS))
    k = client.get("/api/bank/xray?account_id=1").json()["kpis"]
    assert (k["inflow"], k["outflow"]) == (500000, 142550)  # devolução abate a entrada

    cats = {c["name"]: c["id"] for c in client.get("/api/categories").json()}
    own = next(p for p in client.get("/api/bank/pending?account_id=1").json() if p["name"] == "Minha Outra Conta")
    r = client.patch(f"/api/bank/transactions/{own['tx_id']}",
                     json={"category_id": cats["Transferência própria"], "apply_to_counterparty": True})
    assert r.status_code == 204
    x = client.get("/api/bank/xray?account_id=1").json()
    assert x["kpis"]["outflow"] == 42550 and x["neutral"][0]["outflow"] == 100000
    assert x["kpis"]["closing"] == 1000 + sum(m[3] for m in MOVS)  # o saldo não muda
    assert [(g["name"], g["months"]) for g in x["recurring"]] == [("Internet Exemplo", 3)]
    assert client.get("/api/bank/xray?account_id=1&month=2026-10").json()["kpis"]["outflow"] == 10000

    dez = extrato([("01/12/2026", "Pix enviado ", "Minha Outra Conta", -500)],
                  opening=k["closing"], start="01/12/2026", end="31/12/2026")
    previa = importar(client, dez, dry_run=True).json()
    assert previa["rows"][0]["category"] == "Transferência própria" and previa["needs_review"] == 0


def test_desfazer_importacao(client):
    r = importar(client, extrato(MOVS)).json()
    assert client.delete(f"/api/bank/imports/{r['id']}").status_code == 204
    assert client.get("/api/bank/accounts").json() == []


def _linhas(text):
    return text.rstrip("\n").split("\n")


@pytest.mark.parametrize("estrago", [
    lambda t: "\n".join(_linhas(t)[:8] + _linhas(t)[9:]),       # linha removida
    lambda t: t.replace("-25,50;", "-25,51;"),                  # valor editado
    lambda t: t.replace("-25,50;", "-25.50;"),
    lambda t: t.replace("02/09/2026;", "31/09/2026;"),
    lambda t: t.replace("Conta ;00001234", "Conta ;"),
    lambda t: t.replace("Data Lançamento;Histórico", "x;y"),
    lambda t: "qualquer coisa",
])
def test_arquivo_estragado_e_recusado(client, estrago):
    assert importar(client, estrago(extrato(MOVS))).status_code == 422
    assert client.get("/api/bank/accounts").json() == []
