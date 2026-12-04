#!/usr/bin/env bash
# Type a secret on the NAS. It goes into /etc/training/secrets.env (readable by root only) and is
# never printed, logged or put on a command line.
#   ops/set-secret.sh garmin    the Garmin Personal API key
set -euo pipefail
here=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")
# shellcheck source=ops/lib.sh
source "$here/lib.sh"

case "${1:-}" in
    garmin) name=GARMIN_API_KEY label="Garmin key" ;;
    *)
        echo "Usage: ops/set-secret.sh garmin"
        exit 2
        ;;
esac
[[ -n ${TRAINING_CONF_DIR:-} ]] || require_root

read -rsp "$label (paste it, nothing is shown; Enter alone skips): " value
echo
# Pasting often brings a space or a line end along: drop them at both ends.
value="${value#"${value%%[![:space:]]*}"}"
value="${value%"${value##*[![:space:]]}"}"

if [[ -z $value ]]; then
    echo "$label: skipped. Later: ops/set-secret.sh ${1}"
    exit 3
fi
if ! valid_secret "$value"; then
    unset value
    failed "$label" "unexpected characters or length, nothing saved. Tell Claude which kinds of characters it has (not the key)."
    exit 1
fi
write_secret "$name" "$value"
length=${#value}
unset value
# The length shows at once whether a whole pasted line was taken by mistake.
ok "$label saved ($length characters)"
