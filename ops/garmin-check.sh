#!/usr/bin/env bash
# Checks the Garmin key: gets a token, counts recent workouts, downloads one and says whether it is the
# full FIT file. Prints counts, field names and yes/no only: safe to paste.
#   ops/garmin-check.sh            the check
#   ops/garmin-check.sh --details  also the file's structure report (no values either)
#
# The key reaches the check through systemd, which reads the secrets file as root and starts the check
# as the app user: it is never on a command line and never in this shell.
set -euo pipefail
here=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")
# shellcheck source=ops/lib.sh
source "$here/lib.sh"
require_root

if ! has_secret GARMIN_API_KEY; then
    echo "No Garmin key yet. Run: ops/set-secret.sh garmin"
    exit 2
fi
exec systemd-run --quiet --pipe --wait --collect \
    --uid="$APP_UID" --gid="$APP_UID" \
    --working-directory="$APP_HOME" \
    --setenv=HOME="$APP_HOME" \
    --property=EnvironmentFile="$SECRETS" \
    --property=NoNewPrivileges=yes \
    "$VENV/bin/wolftrail-garmin-check" "$@"
