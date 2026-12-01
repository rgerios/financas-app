import sqlite3
import stat

import pytest

from test_api import PASSWORD, client  # noqa: F401  (client é uma fixture)


def test_toda_rota_da_api_exige_login(client):
    from app.main import app

    client.cookies.clear()
    public = {"/api/health", "/api/auth/status", "/api/auth/setup", "/api/auth/login", "/api/auth/logout"}
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        if path in public:
            continue
        url = path.replace("{tx_id}", "1").replace("{statement_id}", "1").replace("{name}", "regras").replace("{import_id}", "1")
        for method in operations:
            assert client.request(method.upper(), url).status_code == 401, (method, url)
            checked += 1
    assert checked >= 10
    for url in ("/docs", "/openapi.json"):
        assert client.get(url).status_code == 401
    assert client.get("/").status_code == 200


def test_login_logout_e_cookie(client):
    token = client.cookies.get("financas_session")
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("financas_session", token)  # token antigo não volta a valer
    assert client.get("/api/xray").status_code == 401
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"password": "errada"}).status_code == 401
    ok = client.post("/api/auth/login", json={"password": PASSWORD})
    cookie = ok.headers["set-cookie"].lower()
    assert ok.status_code == 204 and "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/api/xray").status_code == 200


def test_senha_so_e_criada_uma_vez_e_nao_fica_em_texto(client):
    assert client.post("/api/auth/setup", json={"password": "outra-senha-longa"}).status_code == 409
    from app import db

    with db.session() as con:
        assert PASSWORD not in con.execute("SELECT password_hash FROM auth").fetchone()[0]
        token = client.cookies.get("financas_session")
        assert con.execute("SELECT 1 FROM sessions WHERE token_hash = ?", (token,)).fetchone() is None


def test_sessao_expirada(client):
    from app import db

    with db.session() as con:
        con.execute("UPDATE sessions SET expires_at = 0")
    assert client.get("/api/xray").status_code == 401


def test_limite_de_tentativas(client):
    codes = [client.post("/api/auth/login", json={"password": "x"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 429


def test_origem_e_host(client):
    for origin in ("http://evil.example", "http://localhost:3000", "null"):
        r = client.post("/api/analysis/regras", headers={"Origin": origin})
        assert r.status_code == 403, origin
    assert client.post("/api/analysis/regras", headers={"Origin": "http://localhost"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
    assert "script-src 'self'" in client.get("/").headers["content-security-policy"]


def test_backup_e_restauracao(client, tmp_path):
    from app import backup, db, manage

    with db.session() as con:
        copy = backup.create(con)
    assert stat.S_IMODE(copy.stat().st_mode) == 0o600
    assert list(copy.parent.glob(copy.name + "*")) == [copy]
    tx = client.get("/api/transactions").json()[0]
    assert client.delete(f"/api/transactions/{tx['id']}").status_code == 204

    safety = backup.restore(copy)
    assert safety.exists()
    assert client.get("/api/xray").status_code == 401  # sessões são encerradas
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 204
    assert client.get("/api/xray").json()["kpis"]["total"] == 124195

    bad = tmp_path / "ruim.db"
    bad.write_text("isto não é um banco")
    assert manage.main(["restore", str(bad)]) == 1
    assert manage.main(["restore", str(tmp_path / "nao-existe.db")]) == 1
    assert client.get("/api/xray").json()["kpis"]["total"] == 124195


def test_redefinir_senha(client):
    from app import manage

    assert manage.main(["reset-password"]) == 0
    assert client.get("/api/auth/status").json() == {"configured": False, "authenticated": False}


def test_migra_banco_antigo_sem_perder_dados(tmp_path, monkeypatch):
    monkeypatch.setenv("FINANCAS_DB", str(tmp_path / "antigo.db"))
    from app import backup, db, migrate

    old = sqlite3.connect(tmp_path / "antigo.db")  # como a versão 0.1: tabelas sem user_version
    old.executescript(migrate.available()[0][1].read_text(encoding="utf-8"))
    old.execute("INSERT INTO cards (name, last4) VALUES ('Meu', '1234')")
    old.commit()
    old.close()

    with db.session() as con:
        migrate.migrate(con)
        migrate.migrate(con)  # repetir não faz nada
        assert con.execute("SELECT last4 FROM cards").fetchone()[0] == "1234"
        assert con.execute("PRAGMA user_version").fetchone()[0] == migrate.latest()
    assert len(list(backup.backup_dir().glob("*antes-v*.db"))) == 1


def test_migracao_com_erro_nao_deixa_banco_pela_metade(tmp_path, monkeypatch):
    monkeypatch.setenv("FINANCAS_DB", str(tmp_path / "m.db"))
    from app import db, migrate

    folder = tmp_path / "migrations"
    folder.mkdir()
    (folder / "001_a.sql").write_text("CREATE TABLE a (x);")
    (folder / "002_b.sql").write_text("CREATE TABLE b (x); ISTO QUEBRA;")
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", folder)
    with pytest.raises(sqlite3.Error):
        with db.session() as con:
            migrate.migrate(con)
    with db.session() as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 1
        assert con.execute("SELECT 1 FROM sqlite_master WHERE name = 'b'").fetchone() is None


def test_banco_de_versao_futura_e_recusado(tmp_path, monkeypatch):
    monkeypatch.setenv("FINANCAS_DB", str(tmp_path / "f.db"))
    from app import db, migrate

    with pytest.raises(RuntimeError):
        with db.session() as con:
            con.execute("PRAGMA user_version = 999")
            migrate.migrate(con)
