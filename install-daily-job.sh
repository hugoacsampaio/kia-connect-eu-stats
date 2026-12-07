#!/bin/sh
# Install, run or remove the daily log job (macOS launchd).
#   ./install-daily-job.sh            install, runs daily at 21:47
#   ./install-daily-job.sh 7 30       install, runs daily at 07:30
#   ./install-daily-job.sh --run      run the installed job now and show the log
#   ./install-daily-job.sh --remove   remove the job
# Data dir: $KIA_DATA_DIR, else ~/Library/Application Support/kia-connect-eu-stats
set -eu

LABEL="com.kia-connect-eu-stats.log"
REPO="$(cd "$(dirname "$0")" && pwd)"
DATA_DIR="${KIA_DATA_DIR:-$HOME/Library/Application Support/kia-connect-eu-stats}"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

case "${1:-}" in
  --remove)
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Removed $LABEL."
    exit 0 ;;
  --run)
    launchctl kickstart "$DOMAIN/$LABEL"
    sleep 20
    tail -5 "$DATA_DIR/logs/kia-stats.log"
    exit 0 ;;
esac

HOUR="${1:-21}"
MINUTE="${2:-47}"
[ -x "$REPO/.venv/bin/kia-stats" ] || { echo "No .venv/bin/kia-stats. Run: python3 -m venv .venv && .venv/bin/pip install -e ."; exit 1; }
[ -f "$DATA_DIR/config.env" ] || { echo "No $DATA_DIR/config.env. Run: .venv/bin/kia-stats init"; exit 1; }

mkdir -p "$DATA_DIR/logs" "$HOME/Library/LaunchAgents"
chmod 700 "$DATA_DIR"
sed -e "s|{{REPO}}|$REPO|g" -e "s|{{DATA_DIR}}|$DATA_DIR|g" \
    -e "s|{{HOUR}}|$HOUR|g" -e "s|{{MINUTE}}|$MINUTE|g" \
    "$REPO/launchd/kia-connect-eu-stats.plist.template" > "$PLIST"
plutil -lint "$PLIST" >/dev/null
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"
echo "Installed $LABEL: daily at $HOUR:$(printf %02d "$MINUTE")."
echo "Data dir: $DATA_DIR"
