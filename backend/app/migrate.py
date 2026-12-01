"""Migrações numeradas (migrations/NNN_nome.sql), controladas por PRAGMA user_version.

Nunca edite uma migração já publicada: crie a próxima. Os arquivos não devem conter BEGIN/COMMIT.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from . import backup

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def available() -> list[tuple[int, Path]]:
    return sorted((int(p.name.split("_")[0]), p) for p in MIGRATIONS_DIR.glob("[0-9]*_*.sql"))


def latest() -> int:
    return available()[-1][0]


def migrate(con: sqlite3.Connection) -> None:
    current = con.execute("PRAGMA user_version").fetchone()[0]
    if current > latest():
        raise RuntimeError(f"O banco é de uma versão mais nova do app (v{current}). Atualize o código.")
    pending = [(v, p) for v, p in available() if v > current]
    if not pending:
        return
    # banco que já tem dados ganha uma cópia antes de qualquer mudança
    if con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone():
        backup.create(con, tag=f"antes-v{pending[-1][0]}")
    for version, path in pending:
        script = path.read_text(encoding="utf-8")
        try:
            con.executescript(f"BEGIN IMMEDIATE;\n{script}\n;PRAGMA user_version = {version};\nCOMMIT;")
        except sqlite3.Error:
            con.rollback()
            raise
