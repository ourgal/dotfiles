#!/bin/sh
# Battery status for the herdr tab bar. Reads Linux sysfs directly
# (/sys/class/power_supply), no dependencies beyond POSIX sh + awk.
#
# herdr's `command` status widgets render the LAST line of successful output,
# so this script prints exactly one line: an icon + percentage, e.g. "⚡46%".
#
# States:
#   ⚡NN%  charging / plugged in
#   🔋NN%  on battery (discharging)
#   🔌NN%  plugged in but held at full / not charging
#   NN%  low battery (nf-fa-battery_1, below LOW_PERCENT while on battery)

LOW_PERCENT=20

# Sum capacity/status across every BAT* supply (handles multi-battery laptops).
capacity=0
count=0
status=""
for bat in /sys/class/power_supply/BAT*; do
    [ -e "$bat/capacity" ] || continue
    c=$(cat "$bat/capacity" 2>/dev/null) || continue
    [ -n "$c" ] || continue
    capacity=$((capacity + c))
    count=$((count + 1))
    s=$(cat "$bat/status" 2>/dev/null)
    # Track charge status; "Charging" wins over "Discharging" for the icon.
    case "$s" in
        Charging|Full) status="Charging" ;;
        Discharging) [ "$status" = "Charging" ] || status="Discharging" ;;
    esac
done

[ "$count" -gt 0 ] || { echo "🔋--%"; exit 0; }
percent=$((capacity / count))

# Prefer a Nerd Font glyph, but fall back to ASCII if the terminal can't.
if [ -n "${HERDR_ASCII_STATUS:-}" ]; then
    icon="bat"
    [ "$status" = "Charging" ] && icon="chg"
    if [ "$status" != "Charging" ] && [ "$percent" -lt "$LOW_PERCENT" ]; then
        icon="low"
    fi
    echo "$icon$percent%"
    exit 0
fi

case "$status" in
    Charging) icon="⚡" ;;
    Full)     icon="🔌" ;;
    *)        icon="🔋" ;;
esac

# Low battery gets its own icon (only meaningful while on battery).
if [ "$status" != "Charging" ] && [ "$percent" -lt "$LOW_PERCENT" ]; then
    icon=""
fi

echo "${icon}${percent}%"
