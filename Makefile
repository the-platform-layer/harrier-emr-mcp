PYTHON ?= python3
PIP ?= pip
PORT ?= 8000
LOCAL_SAMPLE ?= examples/local/running-resource-delay.json

.PHONY: help setup test lint hygiene docs-build docs-serve website-build website-dev domain-plan domain-verify run smoke docker compose-up compose-down local-sample clean

help:
	@printf "Harrier EMR MCP developer commands\n\n"
	@printf "  make setup         Install local development dependencies\n"
	@printf "  make test          Run the MCP test suite\n"
	@printf "  make lint          Run ruff\n"
	@printf "  make hygiene       Check for tracked local/generated files\n"
	@printf "  make docs-build    Build the MkDocs documentation site\n"
	@printf "  make docs-serve    Serve the docs site locally\n"
	@printf "  make website-build Build the Harrier product website\n"
	@printf "  make website-dev   Serve the product website locally\n"
	@printf "  make domain-plan   Show Cloudflare domain automation plan\n"
	@printf "  make domain-verify Verify Harrier DNS and HTTPS endpoints\n"
	@printf "  make run           Start the local MCP server\n"
	@printf "  make smoke         Run local smoke tests\n"
	@printf "  make docker        Build the local Docker image\n"
	@printf "  make compose-up    Start Harrier with Docker Compose\n"
	@printf "  make local-sample  Run a no-AWS sample investigation\n"
	@printf "  make clean         Remove local caches and generated sample output\n"

setup:
	cd mcp-server && $(PIP) install -e ".[dev]"

test:
	cd mcp-server && $(PYTHON) -m pytest -q

lint:
	cd mcp-server && $(PYTHON) -m ruff check .

hygiene:
	./scripts/check-repo-hygiene.sh

docs-build:
	$(PYTHON) -m mkdocs build --strict

docs-serve:
	$(PYTHON) -m mkdocs serve

website-build:
	cd website && npm run build

website-dev:
	cd website && npm run dev

domain-plan:
	scripts/domain/configure-cloudflare-dns.sh
	scripts/domain/configure-cloudflare-pages-domain.sh

domain-verify:
	scripts/domain/verify-harrier-domains.sh

run:
	HARRIER_MCP_PORT=$(PORT) ./scripts/local-run.sh

smoke:
	./scripts/smoke-test.sh

docker:
	docker build --platform linux/amd64 -t harrier-emr-mcp:local mcp-server

compose-up:
	docker compose up --build

compose-down:
	docker compose down

local-sample:
	PYTHONPATH=mcp-server $(PYTHON) scripts/run-local-sample.py $(LOCAL_SAMPLE)

clean:
	rm -rf .harrier-local site website/dist website/.astro mcp-server/.pytest_cache mcp-server/.ruff_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
