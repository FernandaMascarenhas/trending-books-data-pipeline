# 📚 Trending Books Data Pipeline

[![CI](https://github.com/FernandaMascarenhas/trending-books-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/FernandaMascarenhas/trending-books-data-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Airflow](https://img.shields.io/badge/Apache%20Airflow-2.10-017CEE?logo=apacheairflow&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-1.12-FF694B?logo=dbt&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-2.x-FFF000?logo=duckdb&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?logo=streamlit&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

Pipeline de Engenharia de Dados *end-to-end*, 100% dockerizado e executável localmente, que monitora os livros em alta na **Open Library** (`daily`, `weekly` e `monthly`), enriquece os metadados editoriais e preços no Brasil via **Google Books API**, estrutura um Lakehouse em arquitetura Medallion (**Bronze → Silver → Gold**) e entrega indicadores em um dashboard interativo com **Streamlit**.

---

## 🎯 Perguntas de Negócio Respondidas

1. **Gêneros predominantes:** quais gêneros literários dominam os rankings em alta e qual a posição média de cada um?
2. **Década de publicação × Tendência:** clássicos antigos ou lançamentos recentes dominam o ranking? Como isso varia por gênero?
3. **Avaliações × Posição:** livros mais bem avaliados na Open Library ocupam consistentemente o topo do ranking?
4. **Extensão das obras:** qual a distribuição de tamanho (`Curto`, `Médio`, `Longo`) entre os livros em alta?
5. **Preços de e-books no Brasil:** em quais faixas de preço (BRL) se concentram os livros em alta disponíveis na Google Play Livros, e qual a cobertura de obras com preço informado?
6. **Hype vs. Consistência:** quais títulos aparecem de forma sustentada nas três janelas (`Consistente`) versus picos pontuais apenas no diário (`Hype Emergente`)?

---

## 🏗️ Arquitetura

```mermaid
flowchart LR
    subgraph APIs["🌐 Fontes Externas"]
        OL["Open Library API<br/>(Trending, Works, Ratings)"]
        GB["Google Books API<br/>(Volumes & Preços BR)"]
    end

    subgraph Lakehouse["🪣 Object Storage S3-compatível (Silo)"]
        BR["Bronze<br/>JSON bruto particionado<br/>extraction_date=YYYY-MM-DD"]
        SV["Silver<br/>Parquet (Snappy)<br/>limpo e padronizado"]
    end

    subgraph DW["🐘 PostgreSQL 16 (Data Warehouse)"]
        PG_S["Schema silver<br/>Carga atômica idempotente"]
        PG_STG["Schema staging / intermediate<br/>Views dbt"]
        PG_G["Schema gold<br/>Star Schema + Bridge Tables"]
    end

    AF["⚙️ Apache Airflow 2.10<br/>(Orquestração diária — 8 tasks)"]
    DUCK["🦆 DuckDB<br/>(Transformação S3 → Parquet → Postgres)"]
    DBT["🧱 dbt Core<br/>(14 modelos + 44 testes)"]
    ST["📊 Streamlit + Plotly<br/>(Inteligência Editorial)"]

    OL -->|httpx + stamina| BR
    GB -->|Match em cascata| BR
    BR --> DUCK --> SV
    SV --> DUCK --> PG_S
    PG_S --> DBT --> PG_STG --> PG_G
    PG_G --> ST
    AF -.->|Orquestra| OL
    AF -.->|Orquestra| GB
    AF -.->|Orquestra| DUCK
    AF -.->|Orquestra| DBT
```

---

## 🛠️ Destaques de Engenharia & Decisões Técnicas

- **Enriquecimento em cascata com controle anti-ruído (`98,5%` de taxa de match):** como ISBNs da Open Library frequentemente apontam para edições físicas sem e-book ou ausentes no Google Books, o matcher combina busca exata por `ISBN` com fallback por `intitle + inauthor`, filtrando automaticamente volumes de ruído (*summary*, *study guide*, *workbook*, *resumo*) e auditando cada livro com `match_strategy` e `match_confidence`.
- **Idempotência ponta a ponta:** todas as camadas são particionadas por `extraction_date`. Reprocessar qualquer data sobrescreve apenas a partição correspondente no S3 e executa `DELETE + INSERT` dentro de uma única transação atômica no PostgreSQL — zero duplicação de dados.
- **Resiliência em 2 camadas:** retries exponenciais com jitter via `stamina` para falhas HTTP transitórias (`429`, `5xx`, timeouts) + retries configurados por tarefa no Airflow, além de *rate limiting* explícito e tratamento de redirecionamentos (`301/302`) e `404` por obra.
- **Object Storage S3-compatível (`pgsty/silo`):** frente à restrição de imagens públicas oficiais do MinIO no Docker Hub/Quay, o projeto utiliza o `pgsty/silo` (fork drop-in compatível com S3 API e Console Web), preservando integração transparente com `boto3` e `DuckDB httpfs`.
- **Qualidade de código e dados automatizada (CI):**
  - **57 testes unitários** com `pytest`, mock de S3 com `moto` e mock HTTP com `httpx.MockTransport`.
  - **44 testes de dados no dbt** (38 testes genéricos de unicidade, nulidade, domínios aceitos e integridade referencial + 6 testes singulares de regras de negócio, incluindo alerta `severity='warn'` para taxa de `unmatched`).
  - Tipagem estática validada com `mypy` (`pydantic.mypy`), formatação/lint com `ruff` e pipeline de CI executando a cada push/PR no **GitHub Actions**.

---

## ⭐ Modelagem Dimensional (Camada Gold — dbt)

A camada Gold foi modelada em **Star Schema** com **Bridge Tables** para resolver relacionamentos N:N (um livro pode ter múltiplos autores e múltiplos gêneros) sem inflar métricas da tabela fato:

- **Fato:** `gold.fct_trending_snapshots` — grão `(extraction_date, period, work_id)` com `rank_position`, avaliações Open Library e Google Books, preços BRL, `price_tier` e `trend_profile`.
- **Dimensões:** `gold.dim_books`, `gold.dim_authors`, `gold.dim_genres`, `gold.dim_date`.
- **Pontes (N:N):** `gold.bridge_book_authors`, `gold.bridge_book_genres`.

![dbt Lineage Graph](docs/images/dbt-lineage.png)

---

## ⚙️ Orquestração (Apache Airflow)

A DAG `books_trending_daily` (agendada diariamente às 10:00 UTC, com `catchup=False` e parâmetro `limit` configurável no trigger manual) executa as 8 etapas com paralelismo nos braços de extração:

1. `extract_open_library_trending`
2. Em paralelo:
   - `extract_open_library_works` → `extract_open_library_ratings`
   - `extract_google_books`
3. `transform_bronze_to_silver` (DuckDB → Parquet Snappy no Silo)
4. `load_silver_to_postgres` (Carga atômica no schema `silver`)
5. `dbt_run` (14 modelos: staging, intermediate e gold)
6. `dbt_test` (44 testes de qualidade de dados)

![Airflow DAG Graph](docs/images/airflow-dag-graph.png)

---

## 📊 Dashboard Analítico (Streamlit)

O dashboard em `dashboard/app.py` consulta exclusivamente a camada `gold` do PostgreSQL e organiza a análise em 4 abas: **Ranking & Tendências**, **Gêneros & Décadas**, **Avaliações, Páginas & Preços** e **Saúde do Pipeline**.

### Saúde do Pipeline e Auditoria de Enriquecimento
![Saúde do Pipeline](docs/images/streamlit-pipeline-health.png)

### Gêneros em Alta, Décadas de Publicação e Mapa de Calor
![Gêneros e Décadas](docs/images/streamlit-genres-decades.png)

<details>
<summary>📸 Ver mais telas do dashboard (Ranking com capas, Avaliações, Páginas e Preços BR)</summary>

#### Ranking com Capas e Perfil de Tendência
![Ranking Overview](docs/images/streamlit-ranking-overview.png)

#### Avaliação (Open Library) × Posição no Ranking
![Avaliação vs Posição](docs/images/streamlit-ratings-scatter.png)

#### Extensão das Obras e Faixas de Preço no Brasil
![Páginas e Preços](docs/images/streamlit-pages-prices.png)

</details>

---

## 🧰 Stack Tecnológica

| Camada | Tecnologias |
|---|---|
| **Linguagem & Pacotes** | Python 3.12, `uv`, `pydantic-settings` |
| **Extração (Bronze)** | `httpx`, `stamina`, `boto3` |
| **Armazenamento (Lakehouse)** | `pgsty/silo` (S3-compatível), JSON (Bronze) & Parquet Snappy (Silver) |
| **Processamento & Carga** | `DuckDB` (`httpfs`), `psycopg` 3 |
| **Data Warehouse & Modelagem** | PostgreSQL 16, `dbt-core` / `dbt-postgres` |
| **Orquestração** | Apache Airflow 2.10 (TaskFlow API + BashOperator) |
| **Visualização** | Streamlit, Plotly, Pandas |
| **Qualidade & CI/CD** | `pytest`, `moto`, `ruff`, `mypy`, GitHub Actions, Docker Compose |

---

## 📁 Estrutura do Repositório

```text
trending-books-data-pipeline/
├── .github/workflows/ci.yml       # Pipeline de CI (Ruff, Mypy, Pytest, dbt parse)
├── dags/
│   └── books_trending_daily.py    # DAG do Airflow (8 tasks end-to-end)
├── dashboard/
│   └── app.py                     # Dashboard Streamlit consumindo a camada Gold
├── dbt/
│   ├── dbt_project.yml
│   ├── profiles.yml               # 100% via variáveis de ambiente
│   ├── macros/                    # generate_schema_name.sql
│   ├── models/
│   │   ├── staging/               # Views sobre silver.* + _sources.yml
│   │   ├── intermediate/          # int_books_latest, int_book_genres, int_trending_window_flags
│   │   └── marts/                 # Star Schema + Bridge Tables + _schema.yml
│   └── tests/                     # 6 testes singulares de regras de negócio
├── docker/
│   └── airflow.Dockerfile         # Imagem customizada Airflow + projeto + dbt
├── docs/images/                   # Evidências visuais (Airflow, dbt, Streamlit)
├── src/trending_books_data_pipeline/
│   ├── common/                    # config.py, storage.py, http.py, duckdb.py
│   ├── extract/                   # open_library.py, google_books.py
│   ├── transform/                 # google_books_matcher.py, silver.py
│   └── load/                      # postgres.py
├── tests/                         # 57 testes unitários (common, extract, transform, load)
├── docker-compose.yml             # PostgreSQL 16 + Silo (S3) + Airflow
├── Makefile                       # Atalhos de infra, QA, dbt e dashboard
└── pyproject.toml
```

---

## 🚀 Como Executar Localmente

### Pré-requisitos
- [Docker](https://docs.docker.com/get-docker/) e Docker Compose
- [uv](https://docs.astral.sh/uv/) (gerenciador de pacotes Python)
- Chave gratuita da [Google Books API](https://developers.google.com/books/docs/v1/using) *(opcional, mas recomendada para evitar limites de cota anônima)*

### 1. Clone o repositório e configure o ambiente

```bash
git clone https://github.com/FernandaMascarenhas/trending-books-data-pipeline.git
cd trending-books-data-pipeline

cp .env.example .env
# Edite o arquivo .env informando sua GOOGLE_BOOKS_API_KEY e credenciais locais

uv sync --dev
```

### 2. Suba a infraestrutura (PostgreSQL, Silo e Airflow)

```bash
make up
make ps
```

| Serviço | URL Local |
|---|---|
| **Airflow UI** | `http://localhost:8080` |
| **Silo Console (S3)** | `http://localhost:9101` |
| **PostgreSQL** | `localhost:5433` |
| **Streamlit Dashboard** | `http://localhost:8501` |

> **Dica:** para ver a senha gerada do usuário `admin` do Airflow na primeira inicialização:
> ```bash
> docker compose logs airflow | grep "Password for the user"
> ```

### 3. Execute o pipeline pelo Airflow

1. Acesse `http://localhost:8080` e ative a DAG **`books_trending_daily`**.
2. Clique em **Trigger DAG w/ config** e escolha o `limit` desejado (ex.: `{"limit": 10}` para teste rápido em ~1 min, ou `{"limit": 100}` para o ranking completo).

### 4. Abra o Dashboard Streamlit

```bash
make dashboard
```

### 5. Comandos úteis de QA e dbt

```bash
make qa        # Formatação (Ruff), Lint (Ruff), Tipagem (Mypy) e Testes (Pytest)
make dbt-run   # Executa os 14 modelos do dbt localmente
make dbt-test  # Executa os 44 testes de qualidade de dados no PostgreSQL
make down      # Para os contêineres mantendo os dados
```

---

## 👩‍💻 Autora

**Fernanda Mascarenhas**  
[GitHub](https://github.com/FernandaMascarenhas) · [LinkedIn](https://www.linkedin.com/in/fernanda--mascarenhas)
