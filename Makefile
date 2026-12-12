.PHONY: contracts-install contracts-check contracts-test contracts-baseline

contracts-install:
	cd contracts && uv sync --locked && npm ci --ignore-scripts --no-audit --no-fund

contracts-check:
	cd contracts && uv run --locked python tools/cli.py

contracts-test:
	cd contracts && uv run --locked pytest -q

# Accept the current contracts (base + overlays must already pass contracts-check) as the new compatibility baseline.
contracts-baseline:
	cd contracts && uv run --locked python tools/cli.py verify-mirror validate-openapi validate-asyncapi validate-jsonschema lint-openapi && \
	rm -rf baseline.new && mkdir -p baseline.new && cp -R openapi asyncapi json-schema baseline.new/ && \
	rm -rf baseline && mv baseline.new baseline

.PHONY: backend-install backend-check backend-test backend-test-core backend-test-bifrost backend-test-unit db-snapshot

backend-install:
	cd backend && uv sync --locked

backend-check:
	cd backend && uv run --locked ruff check . && uv run --locked mypy && uv run --locked lint-imports

# Includes PostgreSQL integration tests (needs Docker; Testcontainers). Skipping them is NOT evidence.
backend-test:
	cd backend && uv run --locked pytest -q

# Complementary CI jobs. Keep the unfiltered local pre-pr target above.
BIFROST_TESTS := $(patsubst backend/%,%,$(wildcard backend/tests/integration/test_*bifrost*.py))

backend-test-core:
	cd backend && uv run --locked pytest -q $(addprefix --ignore=,$(BIFROST_TESTS))

backend-test-bifrost:
	@test -n "$(BIFROST_TESTS)" || { echo "No Bifrost integration test files found" >&2; exit 1; }
	cd backend && uv run --locked pytest -q $(BIFROST_TESTS)

# Fast subset without Docker (graph, config, tenant-context argument safety, import rules, event envelope vs AsyncAPI).
backend-test-unit:
	cd backend && uv run --locked pytest -q tests/unit tests/architecture tests/contract

# Regenerate the reviewed design snapshot (PERSIST-024). Review `git diff backend/ops/postgres/schema_snapshot.sql` before committing.
db-snapshot:
	cd backend && UPDATE_SCHEMA_SNAPSHOT=1 uv run --locked pytest -q tests/integration/postgres/test_schema_drift.py::test_migrated_schema_matches_committed_snapshot -rs

.PHONY: infra-scan-secrets infra-install infra-check infra-test infra-test-static infra-verify-digests

infra-install:
	cd infra && uv sync --locked

# Static policy checks on the rendered Compose model for every profile combination (no containers started).
infra-check:
	cd infra && uv run --locked ruff check . && \
	uv run --locked python scripts/check_compose.py -f compose.yaml && \
	uv run --locked python scripts/check_compose.py -f compose.yaml -f compose.dev.yaml && \
	uv run --locked python scripts/check_compose.py -f compose.yaml -f compose.test.yaml && \
	uv run --locked python scripts/check_compose.py -f compose.yaml -f compose.dev.yaml -f compose.llm-poc.yaml

infra-test:
	cd infra && uv run --locked pytest -q

# The lifecycle gate runs the live-stack tests separately with AI_RES_REQUIRE_STACK=1.
infra-test-static:
	cd infra && uv run --locked pytest -q --ignore=tests/runtime

# Network-dependent: every pinned digest must still match the registry.
infra-verify-digests:
	cd infra && uv run --locked python scripts/verify_digests.py

.PHONY: secrets-dev secrets-clean up down reset backend-audit infra-test-runtime bootstrap
secrets-dev:
	cd infra && uv run --locked python scripts/secrets_dev.py init

secrets-clean:
	cd infra && uv run --locked python scripts/secrets_dev.py clean

COMPOSE := docker compose -f infra/compose.yaml -f infra/compose.dev.yaml
up: secrets-dev infra-check
	$(COMPOSE) up -d --build --remove-orphans
	cd infra && uv run --locked python scripts/wait_stack.py

# One-time first administrator (Auth v1.1 §3.3). Prompts for the bootstrap secret (infra/secrets/runtime/bootstrap_secret) and the password; nothing is passed via argv or env.
# Usage: make bootstrap ORG="Acme" EMAIL=admin@example.com NAME="Ada Admin"
bootstrap:
	@test -n "$(ORG)" -a -n "$(EMAIL)" -a -n "$(NAME)" || { echo 'usage: make bootstrap ORG="…" EMAIL=… NAME="…"'; exit 1; }
	$(COMPOSE) run --rm --build bootstrap --organization-name "$(ORG)" --admin-email "$(EMAIL)" --admin-name "$(NAME)"

# Stops the stack and removes containers and networks; named data volumes (Postgres, MinIO) are KEPT.
down:
	$(COMPOSE) down --remove-orphans

# DESTRUCTIVE (DOC-015 §15): also deletes the named data volumes of the local stack. Requires explicit confirmation: make reset CONFIRM=yes
reset:
	@test "$(CONFIRM)" = "yes" || { echo "reset deletes the local Postgres/MinIO volumes; run: make reset CONFIRM=yes"; exit 1; }
	$(COMPOSE) down --volumes --remove-orphans

# The migration job (Blueprint §10): the only place `alembic upgrade head` runs. Needs a running Postgres (`make up`); never called from API startup.
.PHONY: migrate test-integration
migrate:
	$(COMPOSE) run --rm --no-deps postgres-provision
	$(COMPOSE) run --rm --no-deps --build migrate

# PostgreSQL 16 integration suites (Testcontainers; needs Docker).
test-integration:
	cd backend && uv run --locked pytest -q tests/integration

# Dependency audit of the locked runtime set (ADR-037 layer 1). Network-dependent (vulnerability database).
# Owner-approved temporary exceptions until 2027-01-31 (ADR-346): orjson 3.13.0 is the newest release and each advisory names it as the last affected
# version, so no fix exists. Only these four ids are ignored, a new advisory still fails the gate; orjson is transitive (langgraph-sdk, langsmith).
ORJSON_ADVISORIES := PYSEC-2026-4403 PYSEC-2026-4404 PYSEC-2026-4405 PYSEC-2026-4406
backend-audit:
	cd backend && uv export --locked --no-dev --no-emit-project --format requirements-txt | uvx pip-audit@2.10.1 -r /dev/stdin --disable-pip --no-deps $(addprefix --ignore-vuln ,$(ORJSON_ADVISORIES))

# Live-stack evidence (needs `make up`); skipped tests are NOT evidence.
infra-test-runtime:
	cd infra && AI_RES_REQUIRE_STACK=1 uv run --locked pytest tests/runtime -q -rs

# Everything CI runs, in one command, before opening or updating a PR. A change to migrations/schema/contracts affects checks outside backend/ too
# (S05: a runtime test pinned the S04 migration head and failed in CI only). Starts the local stack (`make up` applies migrations to the LOCAL dev DB).
.PHONY: pre-pr pre-push-fast
# CI-01 step 6: the quick local layer before every push (no Docker needed). The full `make pre-pr` stays mandatory before a stage is called VERIFIED.
pre-push-fast: backend-check backend-test-unit
	@echo "pre-push-fast: lint, mypy --strict, import-linter and the Docker-free tests passed. This is NOT the evidence for VERIFIED: run make pre-pr."

infra-scan-secrets:
	cd infra && uv run --locked python scripts/scan_secrets.py

pre-pr: contracts-check contracts-test renovate-check backend-check backend-test infra-check infra-scan-secrets up infra-test-static infra-test-runtime llm-poc-up llm-poc-check
	@echo "pre-pr: all CI-equivalent checks passed. Linux CI on GitHub Actions is still the final evidence."

.PHONY: renovate-check
renovate-check:
	bash infra/scripts/check_renovate.sh

# Isolated S16 candidate only. Starts no product stack and enables no provider calls or approved profile.
.PHONY: llm-poc-up llm-poc-down llm-poc-check
LLM_POC_COMPOSE := docker compose -f infra/compose.yaml -f infra/compose.dev.yaml -f infra/compose.llm-poc.yaml --profile llm-poc
llm-poc-up: secrets-dev infra-check
	$(LLM_POC_COMPOSE) up -d --build --wait llm-gateway bifrost-poc

# Keep the normal dev services/volumes. No down --remove-orphans across the whole project.
llm-poc-down:
	$(LLM_POC_COMPOSE) stop bifrost-poc llm-gateway

llm-poc-check:
	infra/.venv/bin/python -B infra/scripts/check_llm_poc.py
