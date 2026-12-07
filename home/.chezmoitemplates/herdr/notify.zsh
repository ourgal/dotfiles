# [[[ herdr notify
# Notify when a foreground command runs longer than HERDR_NOTIFY_AFTER seconds.
# Inert outside herdr; set HERDR_NOTIFY_AFTER=0 to disable.
if [[ -n ${HERDR_ENV:-} ]] && command -v herdr >/dev/null 2>&1; then
  if [[ ${HERDR_NOTIFY_AFTER:-5} =~ ^[0-9]+$ ]] && (( HERDR_NOTIFY_AFTER > 0 )); then
    _herdr_notify_start=-1

    _herdr_notify_preexec() {
      local cmd=${1##*/}
      case $cmd in
        herdr|vim|nvim|helix|less|more|man|top|htop|btop|ssh|screen|tmux|lazygit|lg|gitui|omh|omp|hermes|maki|crush|codex|opencode|pi|claude|gemini|cursor|droid|amp|grok|cline|kiro|qoder|copilot|letta|kilo|goose|aider|qwen|kimi)
          _herdr_notify_start=-1
          return
          ;;
      esac
      _herdr_notify_start=$SECONDS
    }

    _herdr_notify_precmd() {
      local status=$?
      if (( _herdr_notify_start >= 0 )); then
        local elapsed=$(( SECONDS - _herdr_notify_start ))
        if (( elapsed >= HERDR_NOTIFY_AFTER )); then
          if (( status == 0 )); then
            herdr notification show "Command finished" \
              --body "${elapsed}s (exit 0)" --sound done >/dev/null 2>&1
          else
            herdr notification show "Command failed" \
              --body "${elapsed}s (exit $status)" --sound request >/dev/null 2>&1
          fi
        fi
        _herdr_notify_start=-1
      fi
      return $status
    }

    preexec _herdr_notify_preexec
    precmd _herdr_notify_precmd
  fi
fi
# ]]]