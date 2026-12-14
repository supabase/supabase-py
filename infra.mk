# The local Supabase stack in supabase/ that the tests of every package and the
# examples run against. Include this file to get its targets.

REPO_ROOT := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))

# The Supabase CLI release the stack runs on, which picks the image versions.
# It follows the beta channel, so CLI regressions show up here before they reach
# a stable release. Pin a release, or use the CLI on your PATH, with:
#   make start-infra SUPABASE_CLI_VERSION=3.6.0
#   make start-infra SUPABASE=supabase
SUPABASE_CLI_VERSION ?= beta
SUPABASE ?= npx --yes supabase@$(SUPABASE_CLI_VERSION)
SUPABASE_PROJECT_ID := supabase-py
SIGNING_KEYS := $(REPO_ROOT)/supabase/signing_keys.json

# Services that `start-infra` leaves out, as a comma separated list, for
# example INFRA_EXCLUDED_SERVICES=studio in CI.
INFRA_EXCLUDED_SERVICES ?=

INFRA_START_ATTEMPTS := 3
INFRA_LOCK := $(REPO_ROOT)/supabase/.temp/start-infra.lock

# Start the stack, retrying after cleaning up a partial start. A failed start
# can leave containers holding host ports, which makes every following attempt
# fail with "address already in use". The first attempt keeps the data of a
# stopped stack.
define retry_start_infra
attempt=1; \
while true; do \
	if $(1); then sleep 2; break; fi; \
	$(infra_cleanup); \
	if [ $$attempt -ge $(INFRA_START_ATTEMPTS) ]; then \
		echo "Starting infrastructure failed after $(INFRA_START_ATTEMPTS) attempts" >&2; \
		exit 1; \
	fi; \
	delay=$$((attempt * 20)); \
	echo "Starting infrastructure failed (attempt $$attempt/$(INFRA_START_ATTEMPTS)), retrying in $${delay}s"; \
	sleep $$delay; \
	attempt=$$((attempt + 1)); \
done
endef

infra_cleanup = $(SUPABASE) --workdir $(REPO_ROOT) stop --no-backup >/dev/null 2>&1 || true; \
	docker ps -aq --filter "label=com.supabase.cli.project=$(SUPABASE_PROJECT_ID)" | xargs docker rm -f >/dev/null 2>&1 || true

$(SIGNING_KEYS):
	echo '[]' > $@
	$(SUPABASE) --workdir $(REPO_ROOT) gen signing-key --algorithm ES256 --append || { rm -f $@; exit 1; }

.PHONY: start-infra stop-infra reset-infra

# Test suites that run at once share the stack, so only one of them starts it
# and the others wait. A running or restarted stack gets the migrations it
# lacks.
start-infra: $(SIGNING_KEYS)
	@mkdir -p $(dir $(INFRA_LOCK)); \
	waited=0; \
	until mkdir $(INFRA_LOCK) 2>/dev/null; do \
		if [ $$waited -ge 600 ]; then \
			echo "Another start-infra holds $(INFRA_LOCK); remove it if none runs" >&2; \
			exit 1; \
		fi; \
		sleep 2; waited=$$((waited + 2)); \
	done; \
	trap 'rmdir $(INFRA_LOCK)' EXIT; \
	trap 'exit 1' INT TERM; \
	if ! $(SUPABASE) --workdir $(REPO_ROOT) status >/dev/null 2>&1; then \
		$(call retry_start_infra,$(SUPABASE) --workdir $(REPO_ROOT) start $(if $(INFRA_EXCLUDED_SERVICES),-x $(INFRA_EXCLUDED_SERVICES))); \
	fi; \
	$(REPO_ROOT)/src/storage/infra/enable-versioning.sh $(SUPABASE_PROJECT_ID) || exit $$?; \
	$(SUPABASE) --workdir $(REPO_ROOT) migration up
help::
	@echo "  start-infra    -- start the local stack the tests run against"

stop-infra:
	$(SUPABASE) --workdir $(REPO_ROOT) stop
help::
	@echo "  stop-infra     -- stop the local stack"

reset-infra:
	$(SUPABASE) --workdir $(REPO_ROOT) db reset
help::
	@echo "  reset-infra    -- apply the migrations and the seed again on an empty database"
