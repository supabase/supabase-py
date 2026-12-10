help::
	@echo "Available commands"
	@echo "  help           -- (default) print this message"

tests: pyrefly pytest
help::
	@echo "  tests          -- run all tests for supabase_auth"

pytest: start-infra
	uv run --package supabase_auth pytest --cov=./ --cov-report=xml --cov-report=html -vv

pyrefly:
	uv run --package supabase_auth pyrefly check
help::
	@echo "  pyrefly        -- run pyrefly on supabase_auth"

include ../../infra.mk

build-sync:
	uv run --package supabase_auth scripts/run-unasync.py
help::
	@echo "  build-sync     -- generate _sync from _async code"

clean:
	rm -rf htmlcov .pytest_cache .ruff_cache
	rm -f .coverage coverage.xml
help::
	@echo "  clean          -- clean intermediary files"

build:
	uv build --package supabase_auth
help::
	@echo "  build          -- invoke uv build on supabase_auth package"
