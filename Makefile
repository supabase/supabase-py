.PHONY: ci, default, clean, start-infra, stop-infra

PACKAGES := utils functions realtime storage auth postgrest supabase typegen
FORALL_PKGS = $(foreach pkg, $(PACKAGES), $(pkg).$(1))

help::
	@echo "Available commands"
	@echo "  help           -- (default) print this message"

ci: ruff markdown-check snippets $(call FORALL_PKGS,tests)
help::
	@echo "  ci             -- Run tests for all packages, the same way as CI does"

clean: $(call FORALL_PKGS,clean)
	rm -rf dist .ruff_cache .pytest_cache
help::
	@echo "  clean          -- Delete cache files and coverage reports from tests"

publish: $(call FORALL_PKGS,build)
	uv publish

# not all packages have infra, so just manually instantiate the ones that do for now
start-infra: realtime.start-infra storage.start-infra auth.start-infra postgrest.start-infra functions.start-infra
help::
	@echo "  start-infra    -- Start all containers necessary for tests."
	@echo "                    NOTE: it is not necessary to this command before running CI tests"

stop-infra: realtime.stop-infra storage.stop-infra auth.stop-infra postgrest.stop-infra functions.stop-infra
help::
	@echo "  stop-infra     -- Stop all infra used by tests."
	@echo "                    NOTE: run this command to ensure all containers are stopped after tests"

snippets:
	uv run --all-packages --all-extras python .github/scripts/check_markdown_snippets.py
help::
	@echo "  snippets       -- Type-check the Python snippets of the Markdown files"

markdown:
	@bun install --frozen-lockfile --silent
	@bun run --silent format
help::
	@echo "  markdown       -- Format the Markdown files with oxfmt, wrapping prose at 80 characters"

markdown-check:
	@bun install --frozen-lockfile --silent
	@bun run --silent format:check
help::
	@echo "  markdown-check -- Check the format of the Markdown files, as CI does"

pyrefly: $(call FORALL_PKGS,pyrefly)
help::
	@echo "  pyrefly        -- Run pyrefly on all packages"

ruff:
	@uv run python .github/scripts/generate_select_overloads.py
	@uv run ruff check --fix
	@uv run ruff format
	@uv run python .github/scripts/check_docstrings.py
	@uv run pydoclint --quiet src/*/src
help::
	@echo "  ruff           -- Generate the select() overloads, run ruff checks on all files, and check that docstrings are in Google style and match their signatures."

define COMMITIZEN_HOOK_CONTENTS
#!/bin/sh
MSG_FILE=$$1
uv tool run --from commitizen cz check --allow-abort --commit-msg-file $$MSG_FILE
endef
export COMMITIZEN_HOOK_CONTENTS
install-hooks:
	@printf '%s\n' '#!/bin/sh' 'set -e' 'make ruff' \
		'if command -v bun >/dev/null; then make markdown-check; fi' > .git/hooks/pre-commit
	@chmod +x .git/hooks/pre-commit
	@echo "$$COMMITIZEN_HOOK_CONTENTS" > .git/hooks/commit-msg
	@chmod +x .git/hooks/commit-msg
help::
	@echo "  install-hooks  -- Install custom pre-commit hooks locally."
	@echo "                 -- NOTE: Do this at least once after cloning the repo."

realtime.%:
	@$(MAKE) -C src/realtime $*

utils.%:
	@$(MAKE) -C src/utils $*

functions.%:
	@$(MAKE) -C src/functions $*

storage.%:
	@$(MAKE) -C src/storage $*

auth.%:
	@$(MAKE) -C src/auth $*

postgrest.%:
	@$(MAKE) -C src/postgrest $*

supabase.%:
	@$(MAKE) -C src/supabase $*

typegen.%:
	@$(MAKE) -C src/typegen $*

help::
	@echo
	@echo "Package specific commands can be ran by prefixing the command with the package name. Examples:"
	@echo "  realtime.pyrefly -- runs realtime's pyrefly target"
	@echo "  supabase.build -- runs supabase's build target"
