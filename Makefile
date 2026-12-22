all: config ssh-keys
	chezmoi apply

config:
	@if [ ! -f ~/.config/chezmoi/chezmoi.toml ]; then \
		mkdir -p ~/.config/chezmoi; \
		chezmoi apply -- ~/.config/chezmoi/chezmoi.toml; \
	fi

ssh-keys:
	@if [ ! -f ~/.ssh/id_ed25519 ] || [ ! -f ~/.ssh/id_ed25519.pub ]; then \
		chezmoi apply -- ~/.ssh/id_ed25519 ~/.ssh/id_ed25519.pub; \
	fi

hermes-tui:
	hermes --tui --continue chezmoi

# Consolidate Mnemosyne memory (compresses old working memories into episodic
# summaries). Uses the CLI directly since mnemosyne_sleep is a Hermes tool,
# not a shell command. Run periodically (e.g. weekly) to keep recall sharp.
mnemosyne-sleep:
	mnemosyne sleep

# Manual bidirectional Mnemosyne sync. v4 CLI rejects cleartext non-loopback
# remotes, so tunnel brix's port to localhost. Hermes memories are copied into
# a dedicated surface DB if that DB is empty.
# Hermes exports a 768-dim MNEMOSYNE_EMBEDDING_MODEL; the shared surface DB and
# brix's sync server use the CLI default 384-dim model, so drop it for uvx.
mnemosyne-sync:
	@umask 077; \
	unset MNEMOSYNE_EMBEDDING_MODEL MNEMOSYNE_EMBEDDING_DIM; \
	native() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$$1"; else printf '%s' "$$1"; fi; }; \
	keyfile=$$(mktemp "$${TMPDIR:-/tmp}/mnemosyne-api.XXXXXX"); \
	encfile=$$(mktemp "$${TMPDIR:-/tmp}/mnemosyne-enc.XXXXXX"); \
	exportfile=$$(mktemp "$${TMPDIR:-/tmp}/mnemosyne-export.XXXXXX.json"); \
	tunnel_pid=; \
	trap 'rm -f "$$keyfile" "$$encfile" "$$exportfile"; [ -n "$$tunnel_pid" ] && kill "$$tunnel_pid" 2>/dev/null || true' EXIT; \
	chezmoi execute-template '{{ includeTemplate "secrets" . | fromToml | dig "mnemosyne" "api" "" }}' > "$$keyfile"; \
	chezmoi execute-template '{{ includeTemplate "secrets" . | fromToml | dig "mnemosyne" "encrypt" "" }}' > "$$encfile"; \
	[ -s "$$keyfile" ] || { echo 'mnemosyne.api is missing in chezmoi secrets' >&2; exit 1; }; \
	[ -s "$$encfile" ] || { echo 'mnemosyne.encrypt is missing in chezmoi secrets' >&2; exit 1; }; \
	surface_db=$$(native "$$HOME/.mnemosyne/data/shared/mnemosyne.db"); \
	surface_dir=$$(native "$$HOME/.mnemosyne/data/shared"); \
	ssh_opts=; if [ -f "$$HOME/.ssh/id_ed25519_brix" ]; then ssh_opts="-i $$HOME/.ssh/id_ed25519_brix -o IdentitiesOnly=yes"; fi; \
	mkdir -p "$$surface_dir"; \
	if [ "$$(MNEMOSYNE_DATA_DIR="$$surface_dir" uvx --from 'mnemosyne-memory[sync]' mnemosyne stats 2>/dev/null | awk '/Working memory:/ {print $$3}')" = "0" ]; then \
		hermes_db=$$(native "$$HOME/.hermes/mnemosyne/data/mnemosyne.db"); \
		if [ ! -f "$$hermes_db" ]; then hermes_db=$$(native "$$LOCALAPPDATA/hermes/mnemosyne/data/mnemosyne.db"); fi; \
		if [ ! -f "$$hermes_db" ]; then echo 'No Hermes Mnemosyne DB found' >&2; exit 1; fi; \
		MNEMOSYNE_DATA_DIR="$$(native "$$(dirname "$$hermes_db")")" uvx --from 'mnemosyne-memory[sync]' mnemosyne export --include-sync-events "$$(native "$$exportfile")"; \
		MNEMOSYNE_DATA_DIR="$$surface_dir" uvx --from 'mnemosyne-memory[sync]' mnemosyne import "$$(native "$$exportfile")"; \
		uv run --quiet --with sqlite-vec python scripts/mnemosyne_sync_seed.py "$$surface_db"; \
	fi; \
	if ! (exec 3<>/dev/tcp/127.0.0.1/18765) 2>/dev/null; then \
		ssh $$ssh_opts -o ExitOnForwardFailure=yes -N \
			-L 127.0.0.1:18765:127.0.0.1:8765 brix & \
		tunnel_pid=$$!; \
		for i in 1 2 3 4 5; do (exec 3<>/dev/tcp/127.0.0.1/18765) 2>/dev/null && break; sleep 1; done; \
		(exec 3<>/dev/tcp/127.0.0.1/18765) 2>/dev/null || { echo 'SSH tunnel to brix did not open port 18765' >&2; exit 1; }; \
	fi; \
	uvx --from 'mnemosyne-memory[sync]' mnemosyne sync-init \
		--db-path "$$surface_db" --claim-existing --yes; \
	uvx --from 'mnemosyne-memory[sync]' mnemosyne sync \
		--remote http://127.0.0.1:18765 \
		--db-path "$$surface_db" \
		--mode bidirectional \
		--api-key-file "$$(native "$$keyfile")" \
		--encrypt-key-file "$$(native "$$encfile")"

geminicommit:
	gmc -ap
