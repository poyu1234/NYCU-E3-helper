#!/bin/zsh
# Set up the venv, migrate state, and install/reload the launchd agent that runs every 30 minutes.
set -eu
ROOT="${0:A:h:h}"
LABEL=com.e3notify
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
STATE_DIR="$HOME/Library/Application Support/e3notify"
LOG="$HOME/Library/Logs/e3notify.log"

PY=/opt/homebrew/bin/python3.12
[[ -x $PY ]] || PY=python3
[[ -d $ROOT/.venv ]] || "$PY" -m venv "$ROOT/.venv"
"$ROOT/.venv/bin/pip" install -q --disable-pip-version-check -r "$ROOT/requirements.txt"

mkdir -p "$STATE_DIR" "${PLIST:h}" "${LOG:h}"
chmod 700 "$STATE_DIR"
if [[ ! -f $STATE_DIR/state.json && -f $ROOT/state/state.json ]]; then
  cp "$ROOT/state/state.json" "$STATE_DIR/state.json"
  echo "migrated state from $ROOT/state/state.json"
fi

cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/zsh</string>
    <string>$ROOT/scripts/run.sh</string>
  </array>
  <key>StartInterval</key><integer>1800</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
PLIST
plutil -lint -s "$PLIST"

launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$UID" "$PLIST"
echo "installed $LABEL (every 30 min); log: $LOG"
