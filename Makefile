PKG ?= all

PKGS := python js cli examples

PREK_VERSION := 0.5.12

DATAMODEL_ARGS := --input ../spec/api.openapi.json --input-file-type openapi \
	--output src/slashinfra/_models.py --output-model-type pydantic_v2.BaseModel \
	--target-python-version 3.11 --disable-timestamp \
	--use-annotated --formatters ruff-check ruff-format

DATAMODEL_FIELDS_ARGS := --input ../spec/api.openapi.json --input-file-type openapi \
	--output src/slashinfra/_fields.py --output-model-type typing.TypedDict \
	--target-python-version 3.11 --disable-timestamp \
	--use-annotated --formatters ruff-check ruff-format

# The Python API baseline is the newest python-v* tag.
PYTHON_API_REF := $(shell git describe --tags --abbrev=0 --match 'python-v*' 2>/dev/null || \
	git log --reverse --format=%H -S'api-check:' -- Makefile | head -1)

ifeq ($(filter $(PKG),$(PKGS) all),)
$(error PKG must be all, python, js, cli or examples)
endif

ifeq ($(PKG),all)
ACTIVE := $(PKGS)
else
ACTIVE := $(PKG)
endif

ifeq ($(filter python,$(ACTIVE)),python)
setup: unasync
check: unasync
test: unasync
test-live: unasync
build: unasync
generate: unasync
api-check: unasync
api-update: unasync
endif
ifeq ($(filter examples,$(ACTIVE)),examples)
check: unasync
endif

unasync:
	uv run --project python python scripts/generate-python.py
	cd python && uv run ruff format --quiet src/slashinfra/_sync
	cd python && uv run ruff check --fix --unsafe-fixes --select UP028,I001,RUF022 --quiet src/slashinfra/_sync

.PHONY: help setup check api-check api-update test test-live build generate skill unasync

help:
	@echo "Usage: make <target> [PKG=python|js|cli|examples]"
	@echo ""
	@echo "  setup      Install dependencies, cargo-deny and the prek git hook"
	@echo "  check      Lint, format check, type check and the browser bundle gate"
	@echo "  api-check  Fail when the public API differs from the committed baseline"
	@echo "  api-update Record intended changes of the public Python and JavaScript API"
	@echo "  test       Run the test suites"
	@echo "  test-live  Run the live suites against a deployment (SI_API_KEY and SI_BASE_URL)"
	@echo "  build      Build wheels, JavaScript bundles and the CLI binary"
	@echo "  generate   Regenerate API models from spec/"
	@echo "  skill      Regenerate skills/si/SKILL.md from the command tree"
	@echo "  help       Show this help"
	@echo ""
	@echo "PKG defaults to all; PKG=python, PKG=js, PKG=cli or PKG=examples narrows a target."

setup:
ifeq ($(filter python,$(ACTIVE)),python)
	cd python && uv sync --locked
endif
ifeq ($(filter js,$(ACTIVE)),js)
	cd js && bun install --frozen-lockfile
endif
ifeq ($(filter cli,$(ACTIVE)),cli)
	cd cli && [ "$$(cargo deny --version 2>/dev/null)" = "cargo-deny 0.22.3" ] || cargo install cargo-deny --locked --version 0.22.3
endif
ifeq ($(filter examples,$(ACTIVE)),examples)
	cd examples && uv sync --locked
	cd examples && bun install --frozen-lockfile
endif
	uvx prek@$(PREK_VERSION) install --hook-command "uvx prek@$(PREK_VERSION)"

check:
ifeq ($(filter python,$(ACTIVE)),python)
	cd python && uv run ruff check .
	cd python && uv run ruff format --check .
	cd python && uv run ty check --error-on-warning
	cd python && ! uv run ty check --error-on-warning tests/type_fixtures/invalid_literals.py
	cd python && ! uv run ty check --error-on-warning tests/type_fixtures/invalid_project.py
endif
ifeq ($(filter js,$(ACTIVE)),js)
	cd js && bun run lint
	cd js && bun run format
	cd js && bun run typecheck
	cd js && bun run build:browser
	cd js && ! grep -Eq "(from |require\\()[\"'](node:|fs|path|os|crypto|http|https|stream|util|events|buffer|url|zlib|assert|net|tls|dns|child_process|worker_threads)" dist/browser.js
	@size=$$(gzip -9 -c js/dist/browser.js | wc -c); echo "browser bundle: $$size bytes gzipped (limit 15360)"; test $$size -le 15360
endif
ifeq ($(filter cli,$(ACTIVE)),cli)
	cd cli && cargo fmt --check
	cd cli && cargo clippy --all-targets --locked -- -D warnings
	cd cli && cargo deny check
endif
ifeq ($(filter examples,$(ACTIVE)),examples)
	cd examples && uv run ruff check .
	cd examples && uv run ruff format --check .
	cd examples && uv run ty check
	cd examples && bun run lint
	cd examples && bun run format
	cd examples && bun run typecheck
endif

api-check:
ifeq ($(filter python,$(ACTIVE)),python)
	uv run --project python python scripts/check-python-api.py $(PYTHON_API_REF)
endif
ifeq ($(filter js,$(ACTIVE)),js)
	cd js && bun run build
	cd js && diff -u api/index.d.ts dist/index.d.ts
	cd js && diff -u api/browser.d.ts dist/browser.d.ts
endif

api-update:
ifeq ($(filter python,$(ACTIVE)),python)
	uv run --project python python scripts/check-python-api.py $(PYTHON_API_REF) --update
endif
ifeq ($(filter js,$(ACTIVE)),js)
	cd js && bun run build
	cd js && cp dist/index.d.ts api/index.d.ts && cp dist/browser.d.ts api/browser.d.ts
endif

test:
ifeq ($(filter python,$(ACTIVE)),python)
	cd python && uv run pytest
endif
ifeq ($(filter js,$(ACTIVE)),js)
	cd js && bun run test:coverage
	cd js && bun test
endif
ifeq ($(filter cli,$(ACTIVE)),cli)
	cd cli && cargo test --locked
	cd cli && uv run --project ../python pytest scripts
endif

test-live:
	@[ -n "$$SI_API_KEY" ] || { echo "test-live: SI_API_KEY is not set; the live suites need an API key of the deployment" >&2; exit 1; }
	@[ -n "$$SI_BASE_URL" ] || { echo "test-live: SI_BASE_URL is not set; the live suites need the API URL of the deployment" >&2; exit 1; }
	@case "$$SI_BASE_URL" in https://api.slashinfra.com|https://api.slashinfra.com/) echo "test-live: refusing the production API $$SI_BASE_URL; the live suites run against dev" >&2; exit 1;; esac
ifeq ($(filter python,$(ACTIVE)),python)
	cd python && uv run pytest --no-cov tests/live
endif
ifeq ($(filter js,$(ACTIVE)),js)
	cd js && bun run test test/live/sdk.test.ts
	cd js && bun x playwright install chromium
	cd js && bun run test:live
endif

build:
ifeq ($(filter python,$(ACTIVE)),python)
	cd python && uv build
endif
ifeq ($(filter js,$(ACTIVE)),js)
	cd js && bun run build
endif
ifeq ($(filter cli,$(ACTIVE)),cli)
	cd cli && cargo build --release --locked
endif

generate:
ifeq ($(filter python,$(ACTIVE)),python)
	cd python && uv run datamodel-codegen $(DATAMODEL_ARGS)
	cd python && uv run ruff format src/slashinfra/_models.py
	cd python && uv run datamodel-codegen $(DATAMODEL_FIELDS_ARGS)
	cd python && uv run ruff format src/slashinfra/_fields.py
endif
ifeq ($(filter js,$(ACTIVE)),js)
	cd js && bun x openapi-typescript ../spec/api.openapi.json -o src/generated/api.ts
	cd js && bun x vp fmt src/generated/api.ts
	cd js && bun ../scripts/generate-js.ts
	cd js && bun x vp fmt src/generated/sdk.ts src/generated/guest.ts src/generated/guest-schemas.ts
endif

skill:
	cd cli && SI_GOLDEN_UPDATE=1 cargo test --locked --quiet generated_files_match_the_command_tree
