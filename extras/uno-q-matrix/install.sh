#!/usr/bin/env bash
# Installs the LED matrix pictures and the "OK" / "X" display on an Arduino UNO Q. Run it on the board:
#   bash extras/uno-q-matrix/install.sh                    time and outdoor temperature
#   bash extras/uno-q-matrix/install.sh logo               the Arduino logo
#   bash extras/uno-q-matrix/install.sh tree 2027-01-02    the Christmas tree; the clock takes over on that date
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
picture="${1:-clock}"
until="${2:-}"
apps="$HOME/ArduinoApps"
units="$HOME/.config/systemd/user"
watcher="$HOME/.local/share/lychnos-matrix"

case "$picture" in
    clock) show=clock ;;
    logo) show=arduino-logo ;;
    tree) show=christmas-tree ;;
    *) echo "Usage: install.sh [clock | logo | tree [YYYY-MM-DD]]" >&2; exit 2 ;;
esac
if [ -n "$until" ] && ! { [[ "$until" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] && date -d "$until" >/dev/null 2>&1; }; then
    echo "Not a date: $until" >&2
    exit 2
fi

# The logo animation belongs to Arduino and comes with the board's core.
animation="$(find "$HOME/.arduino15/packages/arduino/hardware/zephyr" \
    -path '*/Reflash_Bootanimation/bootanimation.h' 2>/dev/null | sort -V | tail -n 1 || true)"
if [ -z "$animation" ]; then
    echo "bootanimation.h not found: start any app once in Arduino App Lab, then run this again." >&2
    exit 1
fi

for app in christmas-tree clock arduino-logo; do
    mkdir -p "$apps/$app/sketch" "$apps/$app/python"
    cp "$here/$app/app.yaml" "$apps/$app/"
    cp "$here/$app/sketch/sketch.ino" "$here/shared/result.h" "$here/shared/sketch.yaml" "$apps/$app/sketch/"
    cp "$here/shared/main.py" "$apps/$app/python/"
done
for app in christmas-tree clock; do cp "$here/shared/info.h" "$apps/$app/sketch/"; done
cp "$animation" "$apps/arduino-logo/sketch/bootanimation.h"

mkdir -p "$watcher" "$units"
cp "$here/lychnos_matrix.py" "$watcher/"
cp "$here/lychnos-matrix.service" "$here/matrix-after-tree.service" "$units/"
for old in matrix-after-tree matrix-logo; do  # matrix-logo: the name in the first version
    systemctl --user disable --now "$old.timer" >/dev/null 2>&1 || true
    rm -f "$units/$old.timer"
done
rm -f "$units/matrix-logo.service"
if [ "$picture" = tree ] && [ -n "$until" ]; then
    cat > "$units/matrix-after-tree.timer" <<EOF
[Unit]
Description=End of the Christmas tree on the LED matrix

[Timer]
OnCalendar=$until 00:00:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
fi
systemctl --user daemon-reload
if [ -f "$units/matrix-after-tree.timer" ]; then systemctl --user enable --now matrix-after-tree.timer; fi

for app in christmas-tree clock arduino-logo; do
    arduino-app-cli app stop "user:$app" >/dev/null 2>&1 || true
done
arduino-app-cli properties set default "user:$show"
arduino-app-cli app start "user:$show"
systemctl --user enable lychnos-matrix.service
systemctl --user restart lychnos-matrix.service
