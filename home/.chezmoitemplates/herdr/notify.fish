# [[[ herdr notify
# Notify when a foreground command runs longer than HERDR_NOTIFY_AFTER seconds.
# Inert outside herdr; set HERDR_NOTIFY_AFTER=0 to disable.
if status is-interactive
    if test -n "$HERDR_ENV"; and type -q herdr
        set -q HERDR_NOTIFY_AFTER; or set -g HERDR_NOTIFY_AFTER 5
        if not string match -qr '^[0-9]+$' -- "$HERDR_NOTIFY_AFTER"
            set -g HERDR_NOTIFY_AFTER 5
        end
        if test "$HERDR_NOTIFY_AFTER" -gt 0
            function __herdr_notify_preexec --on-event fish_preexec
                set -g __herdr_notify_start (date +%s)
                set -l cmd (string split -m1 ' ' -- $argv[1])
                switch $cmd[1]
                    case herdr vim nvim helix less more man top htop btop ssh screen tmux lazygit lg gitui omh omp hermes maki crush codex opencode pi claude gemini cursor droid amp grok cline kiro qoder copilot letta kilo goose aider qwen kimi
                        set -g __herdr_notify_start -1
                end
            end

            function __herdr_notify_postexec --on-event fish_postexec
                set -l exit_status $status
                if set -q __herdr_notify_start; and test $__herdr_notify_start -ge 0
                    set -l now (date +%s)
                    set -l elapsed (math $now - $__herdr_notify_start)
                    if test $elapsed -ge $HERDR_NOTIFY_AFTER
                        if test $exit_status -eq 0
                            herdr notification show "Command finished" --body "$elapsed s (exit 0)" --sound done >/dev/null 2>&1
                        else
                            herdr notification show "Command failed" --body "$elapsed s (exit $exit_status)" --sound request >/dev/null 2>&1
                        end
                    end
                    set -e __herdr_notify_start
                end
                return $exit_status
            end
        end
    end
end
# ]]]