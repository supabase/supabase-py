help::
	@echo "Available commands"
	@echo "  help           -- (default) print this message"

include ../../infra.mk

FUNCTIONS_EXCLUDED_SERVICES := studio,gotrue,postgrest,mailpit,realtime,storage-api,imgproxy,logflare,vector,supavisor,postgres-meta

start-infra:
	@$(call retry_start_infra,$(call supabase_cleanup,functions-py-tests),supabase --workdir infra start -x $(FUNCTIONS_EXCLUDED_SERVICES))
help::
	@echo "  start-infra    -- start containers for tests"

stop-infra:
	supabase --workdir infra stop
help::
	@echo "  stop-infra     -- stop containers for tests"

tests: pyrefly pytest
help::
	@echo "  tests          -- run all tests for supabase_functions package"

pytest: start-infra
	uv run --package supabase_functions pytest --cov=./ --cov-report=xml --cov-report=html -vv
help::
	@echo "  pytest         -- run pytest on supabase_functions package"

pyrefly:
	uv run --package supabase_functions pyrefly check
help::
	@echo "  pyrefly        -- run pyrefly on supabase_functions"

clean:
	rm -rf htmlcov .pytest_cache .ruff_cache
	rm -f .coverage coverage.xml
help::
	@echo "  clean          -- clean intermediary files"

build:
	uv build --package supabase_functions
help::
	@echo "  build          -- invoke uv build on supabase_functions package"
