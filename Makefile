PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip
PYTEST ?= .venv/bin/pytest
PORT ?= 8000
PYTHONPATH := backend
export PYTHONPATH

.PHONY: setup seed run test eval frontend-build docker-build docker-run
.PHONY: reset-db flow vercel-build

setup:
	python3 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	cd frontend && npm install --no-audit --no-fund

frontend-build:
	cd frontend && npm run build

seed:
	$(PYTHON) -m app.seed

reset-db:
	rm -f data/demo.sqlite3
	$(PYTHON) -m app.seed

run: seed frontend-build
	$(PYTHON) -m uvicorn --app-dir backend app.main:app --host 0.0.0.0 --port $(PORT)

test:
	$(PYTEST) -q backend/tests

eval:
	@$(PYTHON) -m app.eval

flow:
	$(PYTHON) scripts/demo_flow.py

vercel-build:
	PYTHON_BIN=$(PYTHON) bash scripts/vercel_build.sh

docker-build:
	docker build -t practice-ops-demo:latest .

docker-run: docker-build
	docker run --rm -p $(PORT):8000 --name practice-ops-demo practice-ops-demo:latest
