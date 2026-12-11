# Everything the project must pass, in one command: make check
#
# Python 3.14 everywhere, on the workstation of the bank as on the servers (25/11/2026: 3.13 is no longer supported by the bank). The environment is
# made by hand once, with uv, which installs the packages everywhere on this project:
#   uv sync --frozen -p 3.14 --extra web --extra dev
# It can be pointed somewhere else: make check VENV=/path/to/.venv

VENV ?= .venv
# The tests run on a real PostgreSQL (lot 80, 25/11/2026: ITO Production Service Management is on PostgreSQL only, nothing on SQLite): make
# test-db starts one in Docker on this port, or BNP_TEST_POSTGRES names another server (an administrator account)
TEST_DB_PORT ?= 55432
TEST_DB_IMAGE ?= postgres:16-alpine
TEST_DB_NAME ?= ito-production-service-management-test-postgres
export BNP_TEST_POSTGRES ?= postgresql://postgres:admin-test@127.0.0.1:$(TEST_DB_PORT)/postgres

.PHONY: check style types tests test-db test-db-stop help

check: style types tests
	@echo "All checks passed."

style:                     # ruff: style, imports, security, broad excepts (140 columns)
	$(VENV)/bin/ruff check .
	$(VENV)/bin/ruff format --check .

types:                     # mypy
	$(VENV)/bin/mypy

tests:                     # the whole suite with the coverage (the floor is in pyproject.toml)
	$(VENV)/bin/pytest --cov --cov-report=term-missing

test-db:                   # a PostgreSQL for the tests, in Docker, nothing kept when it stops (TEST_DB_IMAGE: the registry of the bank)
	@docker start $(TEST_DB_NAME) >/dev/null 2>&1 || docker run -d --rm --name $(TEST_DB_NAME) \
	  -e POSTGRES_PASSWORD=admin-test -p 127.0.0.1:$(TEST_DB_PORT):5432 $(TEST_DB_IMAGE) >/dev/null
	@until docker exec $(TEST_DB_NAME) pg_isready -q -U postgres; do sleep 1; done
	@echo "PostgreSQL of the tests on 127.0.0.1:$(TEST_DB_PORT)"

test-db-stop:
	docker stop $(TEST_DB_NAME)

help:
	@echo "make check    style, types and tests"
	@echo "make style    ruff only"
	@echo "make types    mypy only"
	@echo "make tests    the tests and the coverage (on a PostgreSQL: make test-db starts one)"
