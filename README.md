# Finanças · Raio-X

App financeiro pessoal: **FastAPI** (back) + **SQLite** (banco) + **front estático** (HTML/CSS/JS, gráficos SVG sem dependências).
Na primeira execução, carrega dados fictícios.

## Seus dados
Para carregar dados reais, crie `backend/data/seed.local.json` no formato de `backend/app/seed.example.json`.
A pasta fica fora do Git e da imagem Docker: **guarde um backup desse arquivo e do banco**.
A carga só acontece com o banco vazio. No Docker, o arquivo precisa estar no volume, em `/data/seed.local.json`, antes da primeira subida.

## Rodar
```bash
./run.sh              # http://localhost:8000   (docs da API: /docs)
# ou
docker compose up --build
```
Testes: `pip install -r requirements-dev.txt && pytest`

## Estrutura
```
backend/app/
  schema.sql     tabelas (valores em centavos)
  seed.py        dados iniciais, categorias e regras
  classify.py    motor de regras: descrição crua -> estabelecimento + categoria
  analytics.py   agregações do Raio-X (/api/xray)
  analyzers.py   camada plugável de análise (regras hoje; LLM/APIs depois)
  main.py        rotas REST + serve o front
frontend/        index.html, css/app.css, js/app.js, js/charts.js
```

## API
| Método | Rota | Uso |
|---|---|---|
| GET | /api/xray | KPIs, categorias, série diária, parcelas, insights |
| GET/POST | /api/transactions | listar (q, kind, category_id, needs_review) / criar |
| PATCH/DELETE | /api/transactions/{id} | trocar categoria (`apply_to_merchant` aprende a regra) / excluir |
| GET | /api/categories, /api/statements | apoio |
| GET | /api/analysis/providers | analisadores e status |
| POST | /api/analysis/{nome} | roda um analisador (`regras`, `llm`) |

## Pontos de expansão
- **IA**: implemente `Analyzer` em `analyzers.py` e registre em `REGISTRY` — aparece na aba "Análise IA".
- **Novas faturas**: tabela `statements` já é multi-fatura/multi-cartão; falta só importador (CSV/OFX/PDF).
- **Postgres**: troque `db.py` (SQL é padrão, exceto `instr()` em classify.py → `position()`).

## Observações de dados
- `ref_month` da fatura é informado no arquivo de carga.
- Categorias marcadas "revisar" são palpites (nomes ambíguos); corrigir na aba Transações ensina o app.
