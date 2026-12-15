.PHONY: help up down reset ps lint format format-check typecheck test qa

# ================== 🚀 AJUDA ==================
help:
	@echo ""
	@echo "Comandos disponíveis:"
	@echo "  make up           → Sobe os contêineres (Postgres e Silo) em segundo plano"
	@echo "  make down         → Para e remove os contêineres (mantém os dados)"
	@echo "  make reset        → Apaga contêineres E volumes (reseta dados do zero)"
	@echo "  make ps           → Mostra o status dos contêineres"
	@echo "  make lint         → Executa Ruff (verifica bugs e estilo)"
	@echo "  make format       → Formata código e ordena imports com Ruff"
	@echo "  make format-check → Verifica formatação sem alterar arquivos (ideal para CI)"
	@echo "  make typecheck    → Checa tipagem estática com Mypy"
	@echo "  make test         → Roda a suíte de testes com Pytest"
	@echo "  make qa           → Roda format + lint + typecheck + test em sequência"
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
