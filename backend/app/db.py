from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def db_path() -> Path:
    # Lido a cada chamada para permitir trocar o banco via env (testes, docker).
    return Path(os.getenv("FINANCAS_DB", BASE_DIR.parent / "data" / "financas.db"))


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = not path.exists()
    con = sqlite3.connect(path, check_same_thread=False)
    if new:
        path.chmod(0o600)  # só o dono lê
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


@contextmanager
def session():
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def get_db():
    """Dependência do FastAPI: uma conexão por requisição."""
    with session() as con:
        yield con
