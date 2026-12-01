-- Extratos de conta corrente. Valores em centavos; saída é negativa.
-- neutral = 1: movimentação que não é receita nem despesa.
ALTER TABLE categories ADD COLUMN neutral INTEGER NOT NULL DEFAULT 0;

INSERT OR IGNORE INTO categories (name, color, neutral) VALUES
    ('Receitas', '#34d399', 0),
    ('Pix a classificar', '#9ca3af', 0),
    ('Contas da casa', '#fbbf24', 0),
    ('Moradia', '#fb923c', 0),
    ('Assinaturas', '#e879f9', 0),
    ('Impostos e taxas', '#f87171', 0),
    ('Consórcio', '#60a5fa', 0),
    ('Seguros', '#2dd4bf', 0),
    ('Transferência própria', '#64748b', 1),
    ('Pagamento de fatura', '#475569', 1),
    ('Investimentos', '#818cf8', 1);

CREATE TABLE bank_accounts (
    id     INTEGER PRIMARY KEY,
    number TEXT NOT NULL UNIQUE
);

CREATE TABLE bank_imports (
    id           INTEGER PRIMARY KEY,
    account_id   INTEGER NOT NULL REFERENCES bank_accounts(id) ON DELETE CASCADE,
    period_start DATE NOT NULL,
    period_end   DATE NOT NULL,
    tx_count     INTEGER NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE bank_transactions (
    id              INTEGER PRIMARY KEY,
    account_id      INTEGER NOT NULL REFERENCES bank_accounts(id) ON DELETE CASCADE,
    import_id       INTEGER NOT NULL REFERENCES bank_imports(id) ON DELETE CASCADE,
    posted_on       DATE NOT NULL,
    day_seq         INTEGER NOT NULL,      -- ordem dentro do dia, do mais antigo ao mais novo
    type            TEXT NOT NULL,         -- coluna "Histórico"
    raw_description TEXT NOT NULL,
    counterparty    TEXT NOT NULL,
    city            TEXT,
    amount_cents    INTEGER NOT NULL,
    balance_cents   INTEGER NOT NULL,
    category_id     INTEGER NOT NULL REFERENCES categories(id),
    needs_review    INTEGER NOT NULL DEFAULT 1,
    -- o saldo distingue lançamentos idênticos e reconhece reimportações
    UNIQUE (account_id, posted_on, type, raw_description, amount_cents, balance_cents)
);

CREATE INDEX idx_bank_tx ON bank_transactions(account_id, posted_on);

-- categoria aprendida por favorecido/estabelecimento (nome normalizado, exato)
CREATE TABLE bank_rules (
    counterparty TEXT PRIMARY KEY,
    category_id  INTEGER NOT NULL REFERENCES categories(id)
);
