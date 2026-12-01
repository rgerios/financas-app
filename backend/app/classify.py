from __future__ import annotations

import re
import sqlite3
import unicodedata

_INSTALLMENT_SUFFIX = re.compile(r"\s+\d{1,2}\s+DE\s+\d{1,2}\s*$", re.IGNORECASE)


def norm(text: str) -> str:
    """minúsculas, sem acento, espaços colapsados — base para casar regras."""
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def strip_installment(desc: str) -> str:
    return _INSTALLMENT_SUFFIX.sub("", desc).strip()


def pretty(desc: str) -> str:
    """Fallback de nome amigável quando nenhuma regra casa."""
    return re.sub(r"\s+", " ", strip_installment(desc)).title()


def classify(con: sqlite3.Connection, description: str) -> tuple[str, int, str]:
    """Retorna (merchant, category_id, source).

    source: 'rule' (regra confiável) | 'rule_low' (palpite p/ revisar) | 'default'.
    """
    needle = norm(strip_installment(description))
    rule = con.execute(
        "SELECT pattern, merchant, category_id, confident FROM rules "
        "WHERE instr(?, pattern) > 0 ORDER BY length(pattern) DESC, id LIMIT 1",
        (needle,),
    ).fetchone()
    if rule:
        return rule["merchant"], rule["category_id"], "rule" if rule["confident"] else "rule_low"

    other = con.execute("SELECT id FROM categories WHERE name = 'Outros'").fetchone()
    return pretty(description), other["id"], "default"
