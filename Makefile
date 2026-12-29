.PHONY: help up down reset ps lint format format-check typecheck test qa dbt-debug dbt-parse dbt-run dbt-test dashboard

DBT_CMD := set -a && . ./.env && set +a && uv run dbt
DBT_FLAGS := --project-dir dbt --profiles-dir dbt

# ================== 🚀 AJUDA ==================
help:
	@echo ""
	@echo "Comandos disponíveis:"
	@echo "  make up           → Sobe os contêineres (Postgres, Silo e Airflow) em segundo plano"
	@echo "  make down         → Para e remove os contêineres (mantém os dados)"
	@echo "  make reset        → Apaga contêineres E volumes (reseta dados do zero)"
	@echo "  make ps           → Mostra o status dos contêineres"
	@echo "  make lint         → Executa Ruff (verifica bugs e estilo)"
	@echo "  make format       → Formata código e ordena imports com Ruff"
	@echo "  make format-check → Verifica formatação sem alterar arquivos (ideal para CI)"
	@echo "  make typecheck    → Checa tipagem estática com Mypy"
	@echo "  make test         → Roda a suíte de testes com Pytest"
	@echo "  make qa           → Roda format + lint + typecheck + test em sequência"
	@echo "  make dbt-debug    → Testa a conexão e configuração do dbt"
	@echo "  make dbt-parse    → Valida a sintaxe dos modelos e YAMLs do dbt"
	@echo "  make dbt-run      → Executa os modelos SQL do dbt no Postgres"
	@echo "  make dbt-test     → Roda os testes de qualidade de dados do dbt"
	@echo "  make dashboard    → Sobe o dashboard Streamlit"
	@echo ""

# ================== 🐳 INFRAESTRUTURA ==================
up:
	@echo ">>> 🐳 Subindo contêineres..."
	@docker compose up -d

down:
	@echo ">>> 🛑 Parando contêineres..."
	@docker compose down

reset:
	@echo ">>> ⚠️ Apagando contêineres e volumes..."
	@docker compose down -v

ps:
	@docker compose ps

# ================== 🧹 QUALIDADE DE CÓDIGO ==================
lint:
	@echo ">>> 🔎 Rodando Ruff (lint)..."
	@uv run ruff check

format:
	@echo ">>> 🎨 Formatando código e imports com Ruff..."
	@uv run ruff check --fix
	@uv run ruff format

format-check:
	@echo ">>> 🎨 Verificando formatação sem modificar arquivos..."
	@uv run ruff format --check

typecheck:
	@echo ">>> 🧠 Verificando tipagem com Mypy..."
	@uv run mypy src

# ================== 🧪 TESTES & QA COMPLETO ==================
test:
	@echo ">>> 🧪 Rodando testes com Pytest..."
	@uv run pytest

qa: format lint typecheck test
	@echo ">>> ✅ QA finalizado sem erros."

# ================== 📊 DBT ==================
dbt-debug:
	@echo ">>> 🔍 Verificando conexão do dbt..."
	@$(DBT_CMD) debug $(DBT_FLAGS)

dbt-parse:
	@echo ">>> 🧩 Validando projeto dbt (parse)..."
	@$(DBT_CMD) parse $(DBT_FLAGS)

dbt-run:
	@echo ">>> 🚀 Executando modelos do dbt..."
	@$(DBT_CMD) run $(DBT_FLAGS)

dbt-test:
	@echo ">>> ✅ Rodando testes do dbt..."
	@$(DBT_CMD) test $(DBT_FLAGS)

# ================== 📊 DASHBOARD ==================
dashboard:
	@echo ">>> 📊 Subindo dashboard Streamlit..."
	@uv run streamlit run dashboard/app.py
