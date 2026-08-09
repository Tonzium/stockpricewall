#!/usr/bin/env bash
# Pull the latest code, sync dependencies, and restart the systemd service.
#
# Run as root (or with sudo). uv creates .venv owned by the invoking user, so
# ownership is handed back to the service user afterwards - skipping that step
# leaves the service unable to exec its own interpreter.
set -euo pipefail
cd "$(dirname "$0")/.."

SERVICE=stockwall
SERVICE_USER=stockwall

# Containers often run as root without sudo installed.
SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    SUDO="sudo"
fi

git pull --ff-only

# Keep uv's managed Python out of /root: the unit sets ProtectHome=true, which
# hides home directories from the service and would break ExecStart.
export UV_PYTHON_INSTALL_DIR=/opt/uv-python
uv sync --frozen

$SUDO chown -R "$SERVICE_USER:$SERVICE_USER" .
$SUDO systemctl restart "$SERVICE"
$SUDO systemctl --no-pager status "$SERVICE"
