# Single task runner. Everything runs inside this workspace, offline after `make setup`,
# without Docker, cloud credentials or model keys. Services bind to loopback only.
SHELL := /bin/bash
PY := .venv/bin/python
DEMO_DIR ?= .demo
export ACI_DATA_DIR ?= $(DEMO_DIR)

.PHONY: setup setup-web demo validate test test-all e2e benchmark export projection-rebuild clean-demo lint typecheck codegen serve web ci opa docs

setup:            ## create .venv and install pinned dependencies
	@if command -v uv >/dev/null 2>&1; then \
	  uv venv -q --python 3.13 .venv 2>/dev/null || uv venv -q .venv; \
	  uv pip install -q --python $(PY) -r requirements.lock && uv pip install -q --python $(PY) --no-deps -e .; \
	else python3 -m venv .venv && $(PY) -m pip install -q -r requirements.lock && $(PY) -m pip install -q --no-deps -e .; fi
	@$(PY) -c "import ucio, aci; print('ucio', ucio.__version__, 'ready')"

setup-web:        ## install and build the web client (needs npm)
	cd apps/web && npm ci --no-audit --no-fund && npm run build

demo:             ## deterministic end-to-end walkthrough in simulated mode (brief §15)
	$(PY) -m aci.cli.main demo --data-dir $(DEMO_DIR) --fresh

validate:         ## parse every module, validate fixtures, check generated artifacts are in sync
	$(PY) -m ucio.cli codegen --check
	$(PY) -m ucio.cli validate ontology/examples/freight-booking.ttl
	$(PY) -m pytest tests/semantic -q

test:             ## fast lane: unit, semantic, contract, integration (no slow benchmarks)
	$(PY) -m pytest tests -m "not slow" -q

test-all:         ## everything including slow simulations
	$(PY) -m pytest tests -q

e2e:              ## API + CLI end-to-end, then browser walkthrough if the web build exists
	$(PY) -m pytest tests/e2e -q
	@if [ -d apps/web/dist ]; then cd apps/web && npm run e2e; else echo "SKIPPED browser tests: run 'make setup-web' first"; fi

enterprise-scenario: ## the enterprise end-to-end walk on the synthetic estate (simulated execution only)
	$(PY) scripts/enterprise_scenario.py

enterprise-benchmarks: ## roll-up of every benchmark result; unmeasured targets read NOT EVALUATED
	$(PY) scripts/enterprise_benchmarks.py

benchmark:        ## four-controller benchmark + graph/history performance at two fixture sizes
	$(PY) -m aci.cli.main benchmark --out experiments/benchmarks --seeds 5

export:           ## ontology, shapes, context, snapshot, evidence manifest, experiment and decisions
	$(PY) -m aci.cli.main export --data-dir $(DEMO_DIR) --out $(DEMO_DIR)/export

projection-rebuild: ## rebuild RDF/graph projections from the event store and verify parity
	$(PY) -m aci.cli.main projection-rebuild --data-dir $(DEMO_DIR)

clean-demo:       ## remove ONLY demo artifacts (the directory must carry the .aci-demo marker)
	@if [ -f "$(DEMO_DIR)/.aci-demo" ]; then rm -rf "$(DEMO_DIR)"; echo "removed $(DEMO_DIR)"; \
	else echo "refusing: $(DEMO_DIR) has no .aci-demo marker"; fi

lint:
	$(PY) -m ruff check packages tests scripts

typecheck:
	$(PY) -m mypy

codegen:
	$(PY) -m ucio.cli codegen

serve:            ## API + built web client on http://127.0.0.1:8765 (loopback only)
	$(PY) -m aci.cli.main serve --data-dir $(DEMO_DIR) --host 127.0.0.1 --port 8765

opa:              ## download the pinned OPA binary into .tools/ (optional; enables OPA tests)
	bash scripts/get-opa.sh

docs:             ## regenerate derived documentation (coverage, competency answers, API examples, integration status)
	$(PY) scripts/build_docs.py

ci: lint typecheck validate test
	$(PY) scripts/build_docs.py --check
	$(PY) scripts/dependency_inventory.py --check
	$(PY) scripts/secret_scan.py

dependency-inventory:
	$(PY) scripts/dependency_inventory.py
