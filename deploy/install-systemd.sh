#!/usr/bin/env bash
# Install Ecang Logistics Dashboard as systemd service (Linux).
# Usage: sudo bash deploy/install-systemd.sh /opt/ecang-logistics-dashboard

set -euo pipefail

APP_DIR="${1:-/opt/ecang-logistics-dashboard}"
ENV_DIR="/etc/ecang-logistics"
ENV_FILE="$ENV_DIR/env"
SERVICE_NAME="ecang-logistics.service"

if [[ $EUID -ne 0 ]]; then
  echo "Run as root: sudo bash deploy/install-systemd.sh"
  exit 1
fi

if [[ ! -f "$APP_DIR/requirements.txt" ]]; then
  echo "Invalid app dir: $APP_DIR"
  exit 1
fi

id -u logistics &>/dev/null || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin logistics

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

mkdir -p "$ENV_DIR"
if [[ ! -f "$ENV_FILE" ]]; then
  cp "$APP_DIR/deploy/systemd.env.example" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  echo "Created $ENV_FILE — edit before starting service."
fi

chown -R logistics:logistics "$APP_DIR"

cp "$APP_DIR/deploy/ecang-logistics.service" "/etc/systemd/system/$SERVICE_NAME"
systemctl daemon-reload
systemctl enable "$SERVICE_NAME"

echo "Done. Next:"
echo "  1. Edit $ENV_FILE"
echo "  2. Ensure PostgreSQL is running"
echo "  3. sudo systemctl start $SERVICE_NAME"
echo "  4. sudo systemctl status $SERVICE_NAME"
