-- Valores monetários sempre em centavos (INTEGER) para evitar erro de ponto flutuante.

CREATE TABLE IF NOT EXISTS cards (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,
    last4     TEXT NOT NULL,
    issuer    TEXT,
    UNIQUE (last4)
);

CREATE TABLE IF NOT EXISTS statements (
    id           INTEGER PRIMARY KEY,
    card_id      INTEGER NOT NULL REFERENCES cards(id),
    label        TEXT NOT NULL,
    ref_month    TEXT NOT NULL,          -- 'YYYY-MM' (mês de referência da fatura)
    period_start DATE NOT NULL,
    period_end   DATE NOT NULL,
    UNIQUE (card_id, ref_month)
);

CREATE TABLE IF NOT EXISTS categories (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE,
    color  TEXT NOT NULL
);

-- Regras de classificação: se a descrição normalizada contém `pattern`,
-- aplica merchant + categoria. `confident = 0` marca palpites para revisão.
CREATE TABLE IF NOT EXISTS rules (
    id          INTEGER PRIMARY KEY,
    pattern     TEXT NOT NULL UNIQUE,
    merchant    TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    confident   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS transactions (
    id               INTEGER PRIMARY KEY,
    statement_id     INTEGER NOT NULL REFERENCES statements(id) ON DELETE CASCADE,
    posted_on        DATE NOT NULL,
    raw_description  TEXT NOT NULL,
    merchant         TEXT NOT NULL,
    city             TEXT,
    amount_cents     INTEGER NOT NULL,
    kind             TEXT NOT NULL CHECK (kind IN ('avista', 'parcela')),
    inst_number      INTEGER,
    inst_total       INTEGER,
    category_id      INTEGER NOT NULL REFERENCES categories(id),
    category_source  TEXT NOT NULL DEFAULT 'rule'
                     CHECK (category_source IN ('rule', 'rule_low', 'default', 'manual')),
    notes            TEXT,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_tx_statement ON transactions(statement_id, posted_on);
CREATE INDEX IF NOT EXISTS idx_tx_merchant  ON transactions(merchant);
