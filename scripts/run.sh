#!/bin/zsh
# launchd entry point: load secrets from the login Keychain, then run one check-and-notify pass.
set -eu
cd "${0:A:h:h}"

LOG="$HOME/Library/Logs/e3notify.log"
if [[ -f $LOG && $(stat -f%z "$LOG") -gt 5000000 ]]; then
  mv -f "$LOG" "$LOG.old"
fi

secret() { /usr/bin/security find-generic-password -s e3notify -a "$1" -w 2>/dev/null }

for name in E3_USERNAME E3_PASSWORD DISCORD_WEBHOOK_URL; do
  value=$(secret $name) || { echo "$(date '+%F %T') missing Keychain item: service=e3notify account=$name" >&2; exit 2 }
  export $name="$value"
done

exec .venv/bin/python -m e3notify "$@"
