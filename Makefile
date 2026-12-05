.PHONY: install run test lint benchmark smoke verify docker-up

PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)

install:
	python3 -m venv .venv
	.venv/bin/python -m pip install --upgrade pip
	.venv/bin/python -m pip install -r requirements.txt
	npm --prefix frontend ci

run:
	$(PYTHON) scripts/run_app.py

test:
	$(PYTHON) -m pytest

lint:
	$(PYTHON) -m ruff check backend src tests scripts
	npm --prefix frontend run typecheck
	npm --prefix frontend run lint

benchmark:
	$(PYTHON) scripts/benchmark.py --n 1000 --seed 42

smoke:
	$(PYTHON) scripts/smoke_test.py

verify:
	$(PYTHON) scripts/verify_submission.py

docker-up:
	docker compose up --build
