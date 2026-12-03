.PHONY: help start stop reset env types check-types demo report serve tests pyrefly

# The Supabase CLI release the examples are tested with. Override it to try
# another one: make types SUPABASE="supabase"
SUPABASE_CLI_VERSION := 3.6.0-beta.8
SUPABASE ?= npx --yes supabase@$(SUPABASE_CLI_VERSION)

SCHEMA := taskboard/src/taskboard/supabase_schema.py
ENV_FILE := taskboard/.env

help:
	@echo "Available commands"
	@echo "  start        -- start the local Supabase stack of the examples"
	@echo "  stop         -- stop it"
	@echo "  reset        -- apply the migrations and the seed again on an empty database"
	@echo "  env          -- write the URL and keys of the local stack to $(ENV_FILE)"
	@echo "  types        -- generate $(SCHEMA) from the local database"
	@echo "  check-types  -- fail when $(SCHEMA) is not what the database generates"
	@echo "  demo         -- walk through the taskboard as two users"
	@echo "  report       -- print the progress of every project, with the secret key"
	@echo "  serve        -- run the HTTP API of the taskboard"
	@echo "  tests        -- type check the taskboard and run its tests"

start:
	$(SUPABASE) start

stop:
	$(SUPABASE) stop

reset:
	$(SUPABASE) db reset

env:
	@$(SUPABASE) status -o env \
		--override-name api.url=SUPABASE_URL \
		--override-name auth.publishable_key=SUPABASE_PUBLISHABLE_KEY \
		--override-name auth.secret_key=SUPABASE_SECRET_KEY \
		2>/dev/null | grep '^SUPABASE_' > $(ENV_FILE)
	@echo "Wrote $(ENV_FILE)"

# Run from the taskboard project, so the CLI finds supabase_typegen in its
# virtual environment and emits types for supabase-py v3.
types:
	cd taskboard && $(SUPABASE) gen types --lang python --workdir .. > src/taskboard/supabase_schema.py.tmp
	mv $(SCHEMA).tmp $(SCHEMA)

check-types:
	cd taskboard && $(SUPABASE) gen types --lang python --workdir .. > src/taskboard/supabase_schema.py.tmp
	diff -u $(SCHEMA) $(SCHEMA).tmp; status=$$?; rm -f $(SCHEMA).tmp; exit $$status

demo:
	cd taskboard && uv run --env-file .env taskboard demo

report:
	cd taskboard && uv run --env-file .env taskboard report

serve:
	cd taskboard && uv run --env-file .env taskboard serve

pyrefly:
	cd taskboard && uv run --package taskboard pyrefly check

tests: pyrefly
	cd taskboard && uv run --env-file .env --package taskboard pytest -vv
