#!/bin/zsh
# Stop and remove the launchd agent. State and logs are left in place.
set -eu
LABEL=com.e3notify
launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "removed $LABEL"
