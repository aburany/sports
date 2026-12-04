# ops: running the app on the NAS

The app runs in its own container, `training`, on the NAS (Ubuntu 24.04). Claude has no login there:
Ákos runs these scripts as root inside it (`ssh truenas`, then `sudo incus exec training -- bash`) and
pastes what they print. Every line they print is safe to paste: no secrets, nothing from the data.

| Script | What it does |
|---|---|
| `bootstrap.sh` | Checks the container, then installs what is missing. Safe to run again. `--preflight` only checks. |
| `set-secret.sh garmin` | Asks for the Garmin key (hidden) and stores it. Run again to replace it. |
| `garmin-check.sh` | Does the key work, and does Garmin send the full FIT file? Counts and yes/no only. |

## Where things are in the container

| Path | What | Owner, mode |
|---|---|---|
| `/opt/training/app` | this repository, checked out at a release tag | root, 755 |
| `/opt/training/venv` | the Python packages (`uv sync --locked --no-dev --no-editable`) | root, 755 |
| `/usr/local/bin/uv` | uv, pinned version, checked against its sha256 before use | root |
| `/etc/training/deploy_key` | the container's read-only GitHub deploy key | root, 600 |
| `/etc/training/known_hosts` | GitHub's published host key | root |
| `/etc/training/secrets.env` | secrets, as `NAME='value'` lines | root, 600 |
| `/var/lib/training` | the app user's home: state such as the Garmin token cache | training, 700 |
| `/srv/training/inbox` | NAS dataset: your exports. The app can read but never write | NAS ACL |
| `/srv/training/data` | NAS dataset: the app's files and the nightly database dump | training, 750 |
| `/var/log/training-bootstrap.log` | output of apt, uv and the database tools during setup | root, 600 |

The app user is `training`, uid and gid **568**: on TrueNAS, the one id that is the same on the NAS and in
the container (`uid_map` row `568 568 1`), so it owns `data` on both sides. PostgreSQL 16 keeps its
database on the container's own disk; the app connects as `training` over the local socket (peer login,
no password).

## How a secret travels

You type it into `set-secret.sh` (`read -s`, nothing on screen). It is checked (one line of printable
ASCII, no quotes, backslash, `$` or backtick) and written with the shell's own `printf`, so it never
shows up in a process list. A program that needs it is started by systemd (`systemd-run` with
`EnvironmentFile=`): systemd reads the file as root and hands the value to the program, which runs as
the app user. The value is never on a command line, in this shell or in a log.

## Downloads during setup

- Ubuntu packages through apt (signed by Ubuntu).
- uv from `github.com/astral-sh/uv` releases, pinned version and sha256 in `bootstrap.sh`.
- Python packages from PyPI, every one pinned with its hash in `uv.lock`.
- The code from GitHub over SSH, with GitHub's host key pinned in `/etc/training/known_hosts`.
