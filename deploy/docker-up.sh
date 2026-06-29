#!/usr/bin/env bash
# Docker one-click deploy
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env — please edit ECANG_* and DEEPSEEK_API_KEY, then re-run."
  exit 1
fi

docker compose up -d --build
echo ""
echo "Dashboard: http://localhost:8000"
echo "Logs:      docker compose logs -f app"
echo "Stop:      docker compose down"
