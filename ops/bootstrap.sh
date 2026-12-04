#!/usr/bin/env bash
# Sets up the training app in its NAS container, or repairs it. Run as root, from the checkout:
#   /opt/training/app/ops/bootstrap.sh              check, then set up what is missing
#   /opt/training/app/ops/bootstrap.sh --preflight  only the checks; changes nothing
#
# Safe to run again: every step looks first and only changes what is missing. It never prints a
# secret or anything from your data, so every line is safe to paste. Tool output goes to the log.
set -euo pipefail
umask 022
here=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")  # before the cd: the path may be relative
cd /
# shellcheck source=ops/lib.sh
source "$here/lib.sh"

readonly UV_VERSION=0.13.8
# sha256 of uv-x86_64-unknown-linux-gnu.tar.gz, from GitHub's own release record (api.github.com).
readonly UV_SHA256=5acfd9177cfecf0bf87578f059728215ccc884388988f55f7a65041b57387d91
readonly UV_URL="https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-x86_64-unknown-linux-gnu.tar.gz"
readonly LOG=/var/log/training-bootstrap.log
readonly PACKAGES=(python3 postgresql-16 curl ca-certificates git openssh-client)

log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >>"$LOG"; }

# --- checks: change nothing -------------------------------------------------------------------------

preflight() {
    local bad=0 who owner group mode free_gb

    if [[ $(. /etc/os-release && echo "$ID $VERSION_ID") == "ubuntu 24.04" ]]; then ok "system"
    else failed "system" "not Ubuntu 24.04"; bad=1; fi

    if [[ $(uname -m) == x86_64 ]]; then ok "processor"
    else failed "processor" "not x86_64 (the pinned uv download is for x86_64)"; bad=1; fi

    if [[ -d /run/systemd/system ]]; then ok "systemd"
    else failed "systemd" "not running"; bad=1; fi

    if [[ $(readlink -f "$here/..") == "$CODE_DIR" ]]; then ok "code in $CODE_DIR"
    else failed "code location" "this checkout isn't $CODE_DIR"; bad=1; fi

    if [[ -f $CONF_DIR/deploy_key && -f $CONF_DIR/known_hosts ]]; then ok "GitHub key"
    else failed "GitHub key" "$CONF_DIR/deploy_key or known_hosts missing"; bad=1; fi

    who=$(getent passwd "$APP_UID" | cut -d: -f1 || true)
    if [[ -z $who || $who == "$APP_USER" ]]; then ok "user id $APP_UID"
    else failed "user id $APP_UID" "taken by another user"; bad=1; fi
    who=$(getent group "$APP_UID" | cut -d: -f1 || true)
    if [[ -z $who || $who == "$APP_USER" ]]; then ok "group id $APP_UID"
    else failed "group id $APP_UID" "taken by another group"; bad=1; fi
    if ! getent passwd "$APP_USER" >/dev/null || [[ $(id -u "$APP_USER") == "$APP_UID" ]]; then ok "user name $APP_USER"
    else failed "user name $APP_USER" "exists with another id"; bad=1; fi

    for dir in inbox data; do
        if mountpoint -q "$SRV/$dir"; then ok "$SRV/$dir mounted"
        else failed "$SRV/$dir" "not a mounted NAS dataset"; bad=1; fi
    done

    read -r owner group mode < <(stat -c '%u %g %a' "$SRV/data" 2>/dev/null || echo "- - -")
    if [[ $owner == "$APP_UID" && $group == "$APP_UID" && $mode == 750 ]]; then ok "data owner, group, mode"
    else failed "data owner, group, mode" "$owner $group $mode, expected $APP_UID $APP_UID 750"; bad=1; fi
    if as_app sh -c "mkdir '$SRV/data/.probe' && rmdir '$SRV/data/.probe'" 2>/dev/null; then ok "data writable by app"
    else failed "data writable by app" "no"; bad=1; fi

    if as_app ls "$SRV/inbox" >/dev/null 2>&1; then ok "inbox readable by app"
    else failed "inbox readable by app" "no"; bad=1; fi
    if as_app touch "$SRV/inbox/.probe" 2>/dev/null; then
        as_app rm -f "$SRV/inbox/.probe"
        failed "inbox read-only for app" "the app can write there"; bad=1
    else ok "inbox read-only for app"; fi

    free_gb=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
    if ((free_gb >= 5)); then ok "free disk space"
    else failed "free disk space" "${free_gb} GB, need 5"; bad=1; fi

    return "$bad"
}

# --- setup steps: each one prints one line ------------------------------------------------------------

step_packages() {
    log "apt: ${PACKAGES[*]}"
    # C.UTF-8 makes PostgreSQL's first cluster UTF-8 (a bare container has no locale set).
    if ! { apt-get update -q && LANG=C.UTF-8 DEBIAN_FRONTEND=noninteractive \
        apt-get install -y -q --no-install-recommends "${PACKAGES[@]}"; } </dev/null >>"$LOG" 2>&1; then
        failed "packages" "apt-get failed, see $LOG"; return 1
    fi
    ok "packages"
}

step_uv() {
    local tmp
    if [[ $(/usr/local/bin/uv --version 2>/dev/null) == "uv $UV_VERSION"* ]]; then ok "uv $UV_VERSION"; return 0; fi
    tmp=$(mktemp -d) || return 1
    # The host is fixed here, and the file is checked against the pinned checksum before anything runs.
    if ! curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fsSL -o "$tmp/uv.tar.gz" "$UV_URL" </dev/null >>"$LOG" 2>&1; then
        rm -rf "$tmp"; failed "uv" "download failed, see $LOG"; return 1
    fi
    if ! echo "$UV_SHA256  $tmp/uv.tar.gz" | sha256sum --check --status; then
        rm -rf "$tmp"; failed "uv" "checksum doesn't match, nothing installed"; return 1
    fi
    if ! { tar -xzf "$tmp/uv.tar.gz" -C "$tmp" --no-same-owner &&
        install -m 755 "$tmp/uv-x86_64-unknown-linux-gnu/uv" "$tmp/uv-x86_64-unknown-linux-gnu/uvx" /usr/local/bin/; } >>"$LOG" 2>&1; then
        rm -rf "$tmp"; failed "uv" "install failed, see $LOG"; return 1
    fi
    rm -rf "$tmp"
    ok "uv $UV_VERSION"
}

step_user() {
    if ! getent group "$APP_USER" >/dev/null; then
        groupadd --system --gid "$APP_UID" "$APP_USER" >>"$LOG" 2>&1 || { failed "app user" "groupadd failed"; return 1; }
    fi
    if ! getent passwd "$APP_USER" >/dev/null; then
        useradd --system --uid "$APP_UID" --gid "$APP_UID" --home-dir "$APP_HOME" --no-create-home \
            --shell /usr/sbin/nologin "$APP_USER" >>"$LOG" 2>&1 || { failed "app user" "useradd failed"; return 1; }
    fi
    install -d -o "$APP_UID" -g "$APP_UID" -m 700 "$APP_HOME" || { failed "app user" "home folder"; return 1; }
    ok "app user $APP_USER ($APP_UID)"
}

step_python() {
    log "uv sync"
    if ! (cd "$CODE_DIR" && UV_PROJECT_ENVIRONMENT="$VENV" UV_CACHE_DIR=/var/cache/training/uv \
        UV_PYTHON_DOWNLOADS=never UV_NO_PROGRESS=1 \
        /usr/local/bin/uv sync --locked --no-dev --no-editable --compile-bytecode) </dev/null >>"$LOG" 2>&1; then
        failed "python packages" "uv sync failed, see $LOG"; return 1
    fi
    if ! as_app env HOME="$APP_HOME" "$VENV/bin/python" -c "import wolftrail_engine, wolftrail_connectors" </dev/null >>"$LOG" 2>&1; then
        failed "python packages" "the app user can't load them"; return 1
    fi
    ok "python packages"
}

step_database() {
    systemctl enable --now postgresql </dev/null >>"$LOG" 2>&1 || { failed "database" "postgresql didn't start"; return 1; }
    for _ in $(seq 30); do
        pg_isready -q && break
        sleep 1
    done
    pg_isready -q || { failed "database" "postgresql isn't answering"; return 1; }
    if [[ $(runuser -u postgres -- psql -XqtAc "SELECT 1 FROM pg_roles WHERE rolname = '$APP_USER'" </dev/null 2>>"$LOG") != 1 ]]; then
        runuser -u postgres -- psql -Xqc "CREATE ROLE $APP_USER LOGIN" </dev/null >>"$LOG" 2>&1 || { failed "database" "can't create the role"; return 1; }
    fi
    if [[ $(runuser -u postgres -- psql -XqtAc "SELECT 1 FROM pg_database WHERE datname = '$APP_USER'" </dev/null 2>>"$LOG") != 1 ]]; then
        runuser -u postgres -- createdb -E UTF8 --locale=C.UTF-8 -T template0 -O "$APP_USER" "$APP_USER" </dev/null >>"$LOG" 2>&1 ||
            { failed "database" "can't create the database"; return 1; }
    fi
    if [[ $(as_app env HOME="$APP_HOME" psql -XqtAc "SELECT 1" -d "$APP_USER" </dev/null 2>>"$LOG") != 1 ]]; then
        failed "database" "the app user can't connect"; return 1
    fi
    ok "database"
}

step_updates() {
    git -C "$CODE_DIR" config core.sshCommand \
        "ssh -i $CONF_DIR/deploy_key -o IdentitiesOnly=yes -o UserKnownHostsFile=$CONF_DIR/known_hosts -o StrictHostKeyChecking=yes" ||
        { failed "updates" "git config failed"; return 1; }
    ok "updates use the read-only key"
}

step_secrets() {
    local status=0
    install -d -m 700 "$CONF_DIR" || { failed "secrets" "can't create $CONF_DIR"; return 1; }
    if has_secret GARMIN_API_KEY; then ok "Garmin key"; return 0; fi
    echo "Last step: the Garmin key. Paste it now; nothing is shown while you type."
    "$here/set-secret.sh" garmin || status=$?
    [[ $status == 0 || $status == 3 ]] # 3 = skipped on purpose
}

main() {
    require_root
    echo "Checks (these change nothing):"
    if ! preflight; then
        echo "bootstrap: stopped before changing anything. Paste these lines to Claude."
        exit 1
    fi
    [[ ${1:-} == --preflight ]] && exit 0

    touch "$LOG" && chmod 600 "$LOG"
    log "bootstrap start, version $(git -C "$CODE_DIR" describe --tags --always 2>/dev/null || echo unknown)"
    echo "Setup:"
    for step in packages uv user python database updates secrets; do
        if ! "step_$step"; then
            echo "bootstrap: stopped at '$step'. Paste these lines to Claude (and, if asked, the end of $LOG)."
            exit 1
        fi
    done
    log "bootstrap done"
    echo "bootstrap: done, version $(git -C "$CODE_DIR" describe --tags --always 2>/dev/null || echo unknown)"
    echo "Next: $CODE_DIR/ops/garmin-check.sh"
}

main "$@"
