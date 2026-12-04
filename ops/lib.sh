# shellcheck shell=bash
# shellcheck disable=SC2034  # the paths are used by the scripts that source this file
# Shared by the ops scripts. Paths and ids of the NAS container, and small helpers.
# Nothing here prints a secret or a value from your data: every line the scripts print is safe to paste.

readonly APP_UID=568            # "apps" on TrueNAS: the one id that is the same on the NAS and in the container
readonly APP_USER=training
readonly APP_HOME=/var/lib/training
readonly OPT_DIR=/opt/training
readonly CODE_DIR=$OPT_DIR/app  # this git checkout, owned by root: the app can't change its own code
readonly VENV=$OPT_DIR/venv
readonly SRV=/srv/training      # the two NAS datasets: inbox (read-only for the app) and data
# Tests point this at a temporary folder; on the NAS it is always /etc/training.
readonly CONF_DIR=${TRAINING_CONF_DIR:-/etc/training}
readonly SECRETS=$CONF_DIR/secrets.env

ok() { printf '%-30s ok\n' "$1:"; }
failed() { printf '%-30s FAILED: %s\n' "$1:" "$2"; }

require_root() {
    if [[ $EUID -ne 0 ]]; then
        echo "Run this as root inside the container (ssh truenas, then: sudo incus exec training -- bash)."
        exit 2
    fi
}

# Run a command as the app user, with no extra groups. The environment is not cleaned here: never
# use this for a command that needs secrets (ops/garmin-check.sh shows the way for those).
as_app() { setpriv --reuid="$APP_UID" --regid="$APP_UID" --clear-groups -- "$@"; }

# A secret must be one line of printable ASCII without spaces, and without the characters that
# systemd or a shell could read as something else. Then it can be stored in single quotes as is.
valid_secret() {
    local LC_ALL=C value=$1
    ((${#value} >= 8 && ${#value} <= 4096)) || return 1
    [[ $value =~ ^[!-~]+$ ]] || return 1
    [[ $value != *[\'\"\\\$\`]* ]] || return 1
}

has_secret() { [[ -f $SECRETS ]] && grep -q "^$1=" "$SECRETS"; }

# Store NAME='value' in the secrets file (root only), replacing an older value of the same name.
# printf is a shell builtin, so the value never appears in a process list.
write_secret() {
    local name=$1 value=$2 temporary
    install -d -m 700 "$CONF_DIR" || return 1
    temporary=$(mktemp "$CONF_DIR/.secrets.XXXXXX") || return 1
    if [[ -f $SECRETS ]]; then
        grep -v "^$name=" "$SECRETS" >"$temporary" || true
    fi
    printf "%s='%s'\n" "$name" "$value" >>"$temporary" &&
        chmod 600 "$temporary" &&
        mv -f "$temporary" "$SECRETS"
}
