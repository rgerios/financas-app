<div align="center">

# 📊 Finanças · Raio-X

**Um raio-x da sua fatura de cartão: para onde o dinheiro foi e quanto dos próximos meses já está comprometido.**

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-sem%20framework-F7DF1E?logo=javascript&logoColor=black)

</div>

---

## ✨ Funcionalidades

- **Visão geral da fatura:** total, compras à vista x parcelas, ticket médio, média diária e maior compra.
- **Gráficos:** gastos por categoria, dia, dia da semana, estabelecimento e cidade, em SVG/HTML puro.
- **Várias faturas:** cadastro, importação por CSV com prévia e seletor na tela.
- **Parcelas:** o que termina agora, o que continua e a projeção dos próximos meses.
- **Categorização por regras:** palpites marcados para revisão; você pode corrigir e salvar uma regra.
- **Diagnóstico automático:** observações determinísticas, sem enviar suas transações a serviços de análise.
- **Pronto para expandir:** camada plugável para analisadores. A análise por IA **ainda não está implementada**.

## 🚀 Começando

Requer Python 3.9 ou mais recente.

```bash
git clone git@github.com:rgerios/financas-app.git
cd financas-app
./run.sh
```

| Endereço | O que é |
|---|---|
| http://localhost:8000 | Aplicação |
| http://localhost:8000/docs | Documentação interativa da API |

Na primeira execução, o app cria o ambiente virtual, instala as dependências e carrega **dados fictícios**.
Para usar outra porta: `PORT=8080 ./run.sh`.

### Com Docker

```bash
docker compose up --build
```

## 🔐 Usando seus próprios dados

1. Copie o modelo:
   ```bash
   mkdir -p backend/data
   cp -n backend/app/seed.example.json backend/data/seed.local.json
   ```
2. Edite `backend/data/seed.local.json` com cartão, fatura, regras, compras e parcelas.
3. Inicie o app com o banco vazio.

| Chave | Formato de cada item |
|---|---|
| `rules` | `[trecho da descrição, estabelecimento, categoria, regra confiável?]` |
| `purchases` | `["dd/mm", descrição, cidade, "valor"]` |
| `installments` | `["dd/mm", descrição, cidade, "valor da parcela", parcela atual, total]` |

- Escreva os valores com duas casas decimais, como `"1.234,56"`.
- A categoria de cada regra precisa ser uma das definidas em [`seed.py`](backend/app/seed.py).
- Todas as datas usam o ano informado em `statement.year`.
- A carga acontece **só com o banco vazio**. Se o app já rodou com os dados de exemplo, pare o app e remova o banco (`backend/data/financas.db` e os arquivos `-wal` e `-shm`, se existirem). Isso apaga o que foi cadastrado nele.
- A variável `FINANCAS_SEED` permite apontar para outro arquivo de carga, e `FINANCAS_DB`, para outro banco.

No Docker, copie o arquivo para o volume antes da primeira subida:

```bash
docker compose run --rm --build -v "$PWD/backend/data/seed.local.json:/tmp/seed.json:ro" app cp /tmp/seed.json /data/seed.local.json
```

> [!IMPORTANT]
> `backend/data/` fica fora do Git e da imagem Docker. **Faça backup do arquivo de carga e do banco.**

> [!WARNING]
> O app **não tem autenticação**. O `docker-compose.yml` atual publica a porta 8000 em todas as interfaces. Para uso apenas local, altere o mapeamento para `127.0.0.1:8000:8000`. Não exponha o app à internet.

## 📥 Importando uma nova fatura

Na tela, clique em **+ Nova fatura**, informe o final do cartão, o mês de referência e o ciclo, escolha o CSV e clique em **Conferir**. Nada é gravado até você confirmar.

```csv
data;descricao;valor;cidade;parcela
05/12;PADARIA EXEMPLO;25,50;CIDADE A;
10/11;LOJA AMOSTRA;1.234,56;CIDADE B;2/10
```

| Coluna | Obrigatória | Formato |
|---|---|---|
| `data` | sim | `dd/mm`, `dd/mm/aaaa` ou `aaaa-mm-dd` |
| `descricao` | sim | texto como aparece na fatura |
| `valor` | sim | valor positivo: `1.234,56`, `1234,56` ou `1234.56` |
| `cidade` | não | texto |
| `parcela` | não | `2/10` ou `2 de 10`; vazio significa à vista |

- Separador `;` ou `,` (com `,`, coloque valores decimais com vírgula entre aspas).
- Em `dd/mm`, o app usa o ano mais recente que não passe do fim do ciclo. Para compras com mais de um ano, informe o ano.
- **Tudo ou nada:** se uma linha tiver erro, nenhum lançamento é gravado.
- Pagamentos e estornos (valores negativos) não são aceitos: remova essas linhas. O total importado não os desconta.
- Linhas repetidas são mantidas, porque podem ser compras reais.
- É um formato próprio: o CSV do seu banco pode precisar de ajuste.
- Para refazer uma importação, exclua a fatura (🗑) e importe de novo. A exclusão apaga os lançamentos dela.

## 🧱 Arquitetura

```mermaid
flowchart LR
    UI["Front estático<br/>HTML · CSS · JS"] <-->|REST| API["FastAPI"]
    API <--> DB[("SQLite")]
    API --> RX["Raio-X<br/>agregações"]
    RX --> AN["Analisadores<br/>plugáveis"]
```

```text
backend/app/
├── main.py            # rotas REST, validações e entrega do front
├── analytics.py       # agregações do Raio-X
├── analyzers.py       # camada de análise
├── importer.py        # leitura de CSV
├── classify.py        # regras: descrição -> estabelecimento + categoria
├── db.py              # conexão SQLite
├── schema.sql         # tabelas (valores em centavos)
├── seed.py            # categorias e carga inicial
└── seed.example.json  # dados fictícios
frontend/              # index.html, css/ e js/
tests/                 # testes da API
```

## 🔌 API

| Método | Rota | Uso |
|---|---|---|
| `GET` | `/api/health` | Verificação de saúde |
| `GET` | `/api/xray` | Indicadores, séries, parcelas e observações |
| `GET` | `/api/transactions` | Lista com filtros `q`, `kind`, `category_id` e `needs_review` |
| `POST` | `/api/transactions` | Cria um lançamento |
| `PATCH` | `/api/transactions/{id}` | Altera categoria ou notas; `apply_to_merchant` salva a regra |
| `DELETE` | `/api/transactions/{id}` | Exclui um lançamento |
| `GET` | `/api/categories` | Lista categorias |
| `GET` | `/api/statements` | Lista faturas |
| `POST` | `/api/statements` | Cria fatura, com CSV opcional; `dry_run` só mostra a prévia |
| `DELETE` | `/api/statements/{id}` | Exclui a fatura e seus lançamentos (nunca a única) |
| `GET` | `/api/analysis/providers` | Analisadores e status |
| `POST` | `/api/analysis/{nome}` | Executa um analisador (`regras` ou `llm`) |

**Validações de um novo lançamento**

- Valor de R$ 0,01 a R$ 1.000.000,00, com no máximo duas casas decimais.
- Data com até 45 dias de folga antes ou depois do ciclo da fatura. Em parcelas, o limite inicial recua conforme o número da parcela.
- Parcelas exigem número atual e total (máximo de 99), e o atual não pode passar do total.

## 🧪 Testes

Com o ambiente criado pelo `./run.sh`:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Os testes usam um banco temporário e os dados fictícios.

## 🗺️ Roadmap

- [x] Importação de faturas por CSV e seleção de fatura na tela
- [ ] Importação de OFX e do formato de CSV de cada banco
- [ ] Aprendizado de categoria que cubra variações da descrição
- [ ] Regras que não casem com pedaços de palavras
- [ ] Autenticação, versões fixas de dependências e migrações do banco
- [ ] Análise por IA, com filtragem de dados pessoais antes do envio

## 🧩 Criando um analisador

Implemente o protocolo `Analyzer` em [`analyzers.py`](backend/app/analyzers.py) (`name`, `label`, `available()` e `analyze()`) e registre a instância em `REGISTRY`. Ele aparece automaticamente na aba **Análise IA**.
