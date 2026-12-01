"""Backup e restauração do SQLite usando a API de backup (segura com WAL)."""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import db


def backup_dir() -> Path:
    return db.db_path().parent / "backups"


def create(con: sqlite3.Connection, tag: str = "manual") -> Path:
    folder = backup_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder / f"financas-{datetime.now():%Y%m%d-%H%M%S-%f}-{tag}.db"
    os.close(os.open(target, os.O_CREAT | os.O_EXCL, 0o600))
    with closing(sqlite3.connect(target)) as dest:
        con.backup(dest)
        dest.execute("PRAGMA journal_mode = DELETE")  # a cópia é um arquivo único
        # sessões abertas não vão para o backup
        if dest.execute("SELECT 1 FROM sqlite_master WHERE name = 'sessions'").fetchone():
            dest.execute("DELETE FROM sessions")
            dest.commit()
        mode = dest.execute("PRAGMA journal_mode").fetchone()[0]
    if mode == "delete":  # fora do modo WAL, o -shm que sobra no macOS não é usado
        Path(f"{target}-shm").unlink(missing_ok=True)
    return target


def validate(path: Path, max_version: int) -> None:
    if not path.is_file():
        raise ValueError(f"Arquivo não encontrado: {path}")
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as con:
            if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("O backup está corrompido")
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'transactions'").fetchone():
                raise ValueError("O arquivo não é um backup deste app")
            if con.execute("PRAGMA user_version").fetchone()[0] > max_version:
                raise ValueError("O backup é de uma versão mais nova do app")
    except sqlite3.DatabaseError as e:
        raise ValueError(f"Não é um banco SQLite válido: {e}") from e


def restore(path: Path) -> Path | None:
    """Substitui o banco atual. Retorna a cópia de segurança do estado anterior."""
    from .migrate import latest, migrate  # evita import circular

    validate(path, latest())
    existed = db.db_path().exists()
    with closing(db.connect()) as dest:
        safety = create(dest, tag="antes-de-restaurar") if existed else None
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as source:
            source.backup(dest)
        migrate(dest)
        dest.execute("DELETE FROM sessions")
        dest.commit()
    return safety
