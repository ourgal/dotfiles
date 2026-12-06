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

geminicommit:
	gmc -ap
