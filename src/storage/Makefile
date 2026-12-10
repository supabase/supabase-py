help::
	@echo "Available commands"
	@echo "  help           -- (default) print this message"

include ../../infra.mk

tests: pyrefly pytest
help::
	@echo "  tests          -- run all tests for storage3"

pyrefly:
	uv run --package storage3 --group typecheck pyrefly check
help::
	@echo "  pyrefly        -- run pyrefly on storage3"

pytest: start-infra
	uv run --package storage3 pytest --cov=./ --cov-report=xml --cov-report=html -vv
help::
	@echo "  pytest         -- run pytest on storage3"

clean:
	rm -rf htmlcov .pytest_cache .ruff_cache
	rm -f .coverage coverage.xml
help::
	@echo "  clean          -- clean intermediary files"

build:
	uv build --package storage3
help::
	@echo "  build          -- invoke uv build on storage3 package"
