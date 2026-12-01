#!/usr/bin/env bash
# Starts n8n, creates the credentials from .env and imports the workflow.
# Safe to run again after changing .env or anything in code/ or prompts/.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  echo "Create .env first:  cp .env.example .env  (then fill it in)"
  exit 1
fi

# "docker compose" (plugin) or "docker-compose" (standalone, e.g. Colima + Homebrew)
if docker compose version > /dev/null 2>&1; then
  COMPOSE="docker compose"
else
  COMPOSE="docker-compose"
fi

python build_workflow.py

$COMPOSE up -d
echo "waiting for n8n..."
until curl -sf http://localhost:5678/healthz > /dev/null; do sleep 2; done

# secrets go through stdin only, never to a file in this folder
python make_credentials.py | $COMPOSE exec -T n8n sh -c \
  'cat > /tmp/creds.json && n8n import:credentials --input=/tmp/creds.json; rm -f /tmp/creds.json'

$COMPOSE exec -T n8n n8n import:workflow --input=/workflow/incident_router.json

echo
echo "Done. Open http://localhost:5678, open 'ShopNow Incident Router' and click Execute workflow."
echo "(If the workflow isn't listed, restart n8n once: $COMPOSE restart n8n)"
