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
- **Acesso protegido:** senha, sessão com validade e, por padrão, acesso só pelo próprio computador.
- **Backup e migrações:** o banco é atualizado sem recriar, com cópia automática antes.
- **Extratos bancários:** importação de CSV de conta corrente e raio-x de entradas, saídas, saldo e recorrências.
- **Várias faturas:** cadastro, importação por CSV com prévia e seletor na tela.
- **Parcelas:** o que termina agora, o que continua e a projeção dos próximos meses.
- **Categorização por regras:** palpites marcados para revisão; você pode corrigir e salvar uma regra.
- **Diagnóstico automático:** observações determinísticas, sem enviar suas transações a serviços de análise.
- **Pronto para expandir:** camada plugável para analisadores. A análise por IA **ainda não está implementada**.

## 🚀 Começando (Docker)

Você só precisa do [Docker Desktop](https://www.docker.com/products/docker-desktop/) aberto.

```bash
git clone git@github.com:rgerios/financas-app.git
cd financas-app
docker compose up -d --build
```

Abra **http://localhost:8000** e crie sua senha. Pronto.

| Quero | Comando |
|---|---|
| Subir ou atualizar | `docker compose up -d --build` |
| Parar | `docker compose down` |
| Ver os logs | `docker compose logs -f` |
| Fazer backup | `docker compose exec app python -m app.manage backup` |
| Usar outra porta | `PORT=8080 docker compose up -d` |

Seus dados ficam na pasta `backend/data/` do computador e continuam lá após `docker compose down`. O app volta sozinho quando o Docker reinicia, a menos que você o tenha parado.

Sem dados próprios, ele começa com **dados fictícios**. No Linux, informe seu usuário: `FINANCAS_UID=$(id -u) FINANCAS_GID=$(id -g) docker compose up -d --build`.

<details>
<summary><b>Rodar sem Docker (Python 3.9+)</b></summary>

```bash
./run.sh
```

Use **uma forma de cada vez**: não rode `./run.sh` e o Docker juntos, pois usam o mesmo banco.

</details>

A documentação interativa da API fica em http://localhost:8000/docs (após o login).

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

> [!IMPORTANT]
> `backend/data/` fica fora do Git e da imagem Docker. **Faça backup do arquivo de carga e do banco.**

## 🛡️ Segurança

- Na **primeira visita**, o app pede para criar a senha (mínimo de 10 caracteres). Faça isso logo após a primeira execução: quem acessar antes pode criá-la.
- A senha é guardada como hash PBKDF2-SHA256. A sessão dura 12 horas.
- Após 5 tentativas de login sem sucesso, novas tentativas ficam bloqueadas por 1 minuto.
- `./run.sh` e o Docker Compose publicam o app **só em `localhost`**. Há também validação de `Host` e de origem. Para outros nomes, use `FINANCAS_HOSTS`.
- O app **não está preparado para a internet**: não há HTTPS nem usuários múltiplos.
- O banco e os backups **não são criptografados**. A senha protege o acesso pela tela e pela API, não os arquivos. Ative o FileVault no Mac.

Esqueceu a senha? Rode `docker compose exec app python -m app.manage reset-password` (sem Docker: `./manage.sh reset-password`) e abra o app em seguida para criar outra.

## 💾 Backup e restauração

Com Docker:

```bash
docker compose exec app python -m app.manage backup     # com o app no ar
docker compose exec app python -m app.manage backups    # lista as cópias
```

Para restaurar, pare o app, restaure e suba de novo (troque `NOME.db`):

```bash
docker compose down
docker compose run --rm app python -m app.manage restore /data/backups/NOME.db
docker compose up -d
```

Sem Docker, use `./manage.sh backup`, `backups` e `restore CAMINHO.db`.

- As cópias ficam em `backend/data/backups/`. **No mesmo disco, elas não protegem contra perda ou formatação do Mac:** copie para outro lugar seguro.
- Não há backup agendado nem limpeza de cópias antigas. Uma cópia automática é feita antes de migrar o banco e antes de restaurar.
- A restauração também traz de volta a senha da época do backup e encerra as sessões.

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

## 🏦 Importando um extrato bancário

Abra a aba **Extratos**, escolha o CSV, confira a prévia e clique em **Importar**.

Layout aceito (valores fictícios; UTF-8 ou Windows-1252):

```text
 Extrato Conta Corrente 
Conta ;00001234
Período ;01/09/2026 a 30/09/2026
Saldo ;85,00

Data Lançamento;Histórico;Descrição;Valor;Saldo
02/09/2026;Pix enviado ;Internet Exemplo;-15,00;85,00
01/09/2026;Pix recebido;Empresa Ficticia;100,00;100,00
```

**O que é extraído:** conta, data, tipo, nome, valor e saldo. Nas compras no débito com descrição de largura fixa, também a cidade.

**Conferências**
- O saldo precisa fechar linha a linha. Um arquivo com linha faltando no meio ou valor alterado é recusado. Um corte no início ou no fim pode não ser detectado.
- O saldo do topo do arquivo é só informativo e pode diferir do último lançamento.
- Reimportações e períodos sobrepostos não duplicam: a comparação inclui o saldo, então compras idênticas no mesmo dia são mantidas. Se o banco inserir um lançamento retroativo e os saldos mudarem, revise e desfaça a importação se houver duplicatas.

**Como o raio-x calcula**
- **Confirmar categorias:** a fila agrupa por nome; uma escolha vale para todos e é lembrada nas próximas importações.
- Marque como **Transferência própria**, **Pagamento de fatura** ou **Investimentos** o que não for receita nem despesa. Essas categorias saem das entradas e saídas (o saldo não muda). **Até revisar, os totais podem estar inflados.**
- Devoluções de Pix identificadas pelo tipo e pelo sinal abatem o lado original. Nos demais casos, vale o sinal.
- O extrato e as faturas de cartão são visões separadas; os valores não são somados.

O arquivo é lido pelo navegador e enviado só ao app local. Guarde extratos **fora da pasta do projeto**.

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
├── importer.py        # leitura de CSV de fatura
├── bank_csv.py        # leitura do extrato bancário
├── bank.py            # rotas e raio-x dos extratos
├── classify.py        # regras: descrição -> estabelecimento + categoria
├── db.py              # conexão SQLite
├── migrations/        # esquema do banco, em versões (valores em centavos)
├── migrate.py         # aplica as migrações
├── auth.py            # senha e sessões
├── security.py        # exigência de login e proteções HTTP
├── backup.py          # backup e restauração
├── manage.py          # comandos de manutenção
├── seed.py            # categorias e carga inicial
└── seed.example.json  # dados fictícios
frontend/              # index.html, css/ e js/
tests/                 # testes da API
```

## 🔌 API

Fora a verificação de saúde e a autenticação, as rotas exigem login. A documentação em `/docs` também: entre no app antes. Chamadas de escrita feitas pelo `/docs` usam o mesmo cookie.

| Método | Rota | Uso |
|---|---|---|
| `GET` | `/api/health` | Verificação de saúde (pública) |
| `GET` / `POST` | `/api/auth/status`, `setup`, `login`, `logout` | Autenticação |
| `GET` | `/api/xray` | Indicadores, séries, parcelas e observações |
| `GET` | `/api/transactions` | Lista com filtros `q`, `kind`, `category_id` e `needs_review` |
| `POST` | `/api/transactions` | Cria um lançamento |
| `PATCH` | `/api/transactions/{id}` | Altera categoria ou notas; `apply_to_merchant` salva a regra |
| `DELETE` | `/api/transactions/{id}` | Exclui um lançamento |
| `GET` | `/api/categories` | Lista categorias |
| `GET` | `/api/statements` | Lista faturas |
| `POST` | `/api/statements` | Cria fatura, com CSV opcional; `dry_run` só mostra a prévia |
| `DELETE` | `/api/statements/{id}` | Exclui a fatura e seus lançamentos (nunca a única) |
| `*` | `/api/bank/...` | Extratos: `import`, `accounts`, `imports`, `xray`, `transactions`, `pending` |
| `GET` | `/api/analysis/providers` | Analisadores e status |
| `POST` | `/api/analysis/{nome}` | Executa um analisador (`regras` ou `llm`) |

**Validações de um novo lançamento**

- Valor de R$ 0,01 a R$ 1.000.000,00, com no máximo duas casas decimais.
- Data com até 45 dias de folga antes ou depois do ciclo da fatura. Em parcelas, o limite inicial recua conforme o número da parcela.
- Parcelas exigem número atual e total (máximo de 99), e o atual não pode passar do total.

## 🧪 Testes

Com o ambiente criado pelo `./run.sh`:

```bash
.venv/bin/pip install -r requirements-dev.txt -c constraints.txt
.venv/bin/python -m pytest
```

Os testes usam um banco temporário e os dados fictícios. O GitHub Actions os executa em Python 3.9 e 3.12.

Para mudar o banco, crie `migrations/NNN_nome.sql` com o próximo número. Não edite migrações já publicadas.

## 🗺️ Roadmap

- [x] Importação de faturas por CSV e seleção de fatura na tela
- [ ] Importação de OFX e do formato de CSV de cada banco
- [ ] Aprendizado de categoria que cubra variações da descrição
- [ ] Regras que não casem com pedaços de palavras
- [x] Autenticação, versões fixas de dependências, migrações e backup
- [x] Extrato bancário em CSV e raio-x de entradas e saídas
- [ ] Extratos em OFX e layouts de outros bancos
- [ ] Simulador de investimentos
- [ ] Acompanhamento da bolsa
- [ ] Análise por IA, com filtragem de dados pessoais antes do envio

## 🧩 Criando um analisador

Implemente o protocolo `Analyzer` em [`analyzers.py`](backend/app/analyzers.py) (`name`, `label`, `available()` e `analyze()`) e registre a instância em `REGISTRY`. Ele aparece automaticamente na aba **Análise IA**.
