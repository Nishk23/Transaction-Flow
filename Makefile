setup:
	uv sync --locked --extra client
test:
	uv run --no-sync pytest --cov=flow --cov-report=term-missing --cov-fail-under=85
check:
	uv run --no-sync ruff check
	uv run --no-sync ruff format --check
	uv run --no-sync mypy src clients
	uv run --no-sync openapi-spec-validator docs/api/openapi.yaml
local:
	uv run --no-sync python -m scripts.local
.PHONY: setup test check local benchmark infrastructure security
benchmark:
	@mkdir -p build
	@uv run --no-sync python -m scripts.benchmark > build/benchmark.log && tail -1 build/benchmark.log
infrastructure:
	bash scripts/build.sh
	terraform fmt -check -recursive infra
	@set -e; for dir in bootstrap dev; do \
		terraform -chdir=infra/$$dir init -backend=false -lockfile=readonly && \
		terraform -chdir=infra/$$dir validate || exit 1; \
	done
	trivy config --skip-check-update --severity HIGH,CRITICAL --exit-code 1 infra
security:
	@mkdir -p build
	uv export --locked --extra client --no-emit-project -o build/requirements.txt >/dev/null
	.venv/bin/pip-audit --disable-pip --no-deps -r build/requirements.txt
	git ls-files --cached --others --exclude-standard -z | xargs -0 .venv/bin/detect-secrets-hook --exclude-files '(^uv.lock|.terraform.lock.hcl)$$'
