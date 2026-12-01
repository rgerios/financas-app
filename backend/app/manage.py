"""Manutenção pela linha de comando: ./manage.sh <comando>"""
from __future__ import annotations

import argparse
import sys
from contextlib import closing
from pathlib import Path

from . import backup, db


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="./manage.sh")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup", help="cria uma cópia do banco")
    sub.add_parser("backups", help="lista as cópias")
    sub.add_parser("restore", help="restaura uma cópia (pare o app antes)").add_argument("file", type=Path)
    sub.add_parser("reset-password", help="apaga a senha; a próxima visita cria outra")
    args = parser.parse_args(argv)

    if args.command == "backups":
        for p in sorted(backup.backup_dir().glob("*.db")):
            print(p)
        return 0
    if args.command == "restore":
        try:
            safety = backup.restore(args.file)
        except ValueError as e:
            print(f"Erro: {e}", file=sys.stderr)
            return 1
        print("Banco restaurado. A senha passa a ser a que valia na data do backup.")
        if safety:
            print(f"Estado anterior salvo em: {safety}")
        return 0
    if not db.db_path().exists():
        print(f"Erro: banco não encontrado em {db.db_path()}", file=sys.stderr)
        return 1
    with closing(db.connect()) as con:
        if args.command == "backup":
            print(f"Backup criado: {backup.create(con)}")
        else:
            con.execute("DELETE FROM auth")
            con.execute("DELETE FROM sessions")
            con.commit()
            print("Senha apagada. Abra o app agora e crie uma nova.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
