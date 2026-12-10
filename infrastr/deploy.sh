#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

fail() { printf 'Deploy: %s\n' "$*" >&2; exit 1; }

[[ ${DEPLOY_HOST:-} =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]] || fail 'Set DEPLOY_HOST in .env.deploy.'
[[ ${DEPLOY_USER:-} =~ ^[a-z_][a-z0-9_-]*$ ]] || fail 'Invalid DEPLOY_USER.'
[[ ${DEPLOY_PORT:-} =~ ^[1-9][0-9]{0,4}$ ]] && (( DEPLOY_PORT <= 65535 )) || fail 'Invalid DEPLOY_PORT.'
[[ ${DEPLOY_PATH:-} =~ ^/[a-zA-Z0-9_-]+(/[a-zA-Z0-9_-]+)*$ ]] || fail 'DEPLOY_PATH must be an absolute directory path without a trailing slash.'
[[ -f ${DEPLOY_KEY:-} ]] || fail 'SSH key not found. Set DEPLOY_KEY in .env.deploy.'
if [[ -n ${SITE_ADDRESS:-} ]]; then
  [[ $SITE_ADDRESS =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*\.[a-zA-Z]{2,}$ ]] || fail 'SITE_ADDRESS must be a public hostname without https:// or a path.'
fi

for tool in ssh tar mktemp; do
  command -v "$tool" >/dev/null || fail "Required command not found: $tool"
done

ssh_options=(-F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes
  -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=3
  -p "$DEPLOY_PORT" -i "$DEPLOY_KEY")
destination="$DEPLOY_USER@$DEPLOY_HOST"

remote() {
  local command
  printf -v command '%q ' "$@"
  ssh "${ssh_options[@]}" "$destination" "$command"
}

printf 'Checking %s...\n' "$destination"
remote bash -s -- "$DEPLOY_PATH" "${SITE_ADDRESS:-}" <<'REMOTE'
set -euo pipefail
command -v python3 >/dev/null
command -v curl >/dev/null
docker compose version >/dev/null
docker info >/dev/null
if [[ ! -f "$1/.env.production" && -z $2 ]]; then
  echo 'First deploy requires SITE_ADDRESS in .env.deploy.' >&2
  exit 1
fi
mkdir -p "$1"
REMOTE

workdir=$(mktemp -d)
trap 'rm -rf -- "$workdir"' EXIT
tar -czf "$workdir/source.tar.gz" \
  --exclude=node_modules --exclude=dist --exclude=.venv --exclude=__pycache__ \
  --exclude=.pytest_cache --exclude=.git --exclude='.env*' --exclude=uploads \
  backend frontend infrastr Makefile

printf 'Uploading source files...\n'
remote bash -c 'umask 077; tar -xzf - -C "$1"' bash "$DEPLOY_PATH" < "$workdir/source.tar.gz"

remote bash -s -- "$DEPLOY_PATH" "${SITE_ADDRESS:-}" <<'REMOTE'
set -euo pipefail
cd "$1"

# Generate secrets on the VPS once. Never copy the development .env or print secrets.
python3 - "$2" <<'PY'
import os
from pathlib import Path
import secrets
import sys

path = Path('.env.production')
if not path.exists():
    values = {
        'SITE_ADDRESS': sys.argv[1],
        'POSTGRES_USER': 'reportformatter',
        'POSTGRES_DB': 'reportformatter',
        'POSTGRES_PASSWORD': secrets.token_hex(32),
        'SECRET_KEY': secrets.token_hex(64),
        'LLM_BASE_URL': '',
        'LLM_MODEL': '',
        'LLM_API_KEY': '',
    }
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as output:
        output.write(''.join(f'{key}={value}\n' for key, value in values.items()))
path.chmod(0o600)
PY

compose=(docker compose --env-file .env.production -f infrastr/docker-compose.prod.yaml)
"${compose[@]}" config --quiet
"${compose[@]}" build
"${compose[@]}" run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile < /dev/null
"${compose[@]}" up -d --wait --wait-timeout 180 db backend
# Recreate Caddy so changes to the bind-mounted Caddyfile always take effect.
"${compose[@]}" up -d --no-deps --force-recreate --wait --wait-timeout 60 caddy

site_address=$(python3 - <<'PY'
from pathlib import Path
for line in Path('.env.production').read_text().splitlines():
    if line.startswith('SITE_ADDRESS='):
        print(line.split('=', 1)[1].strip().strip('\"\x27'))
        break
PY
)

printf 'Checking HTTPS...\n'
curl --fail --silent --show-error --retry 12 --retry-delay 5 --retry-all-errors \
  --max-time 10 --resolve "$site_address:443:127.0.0.1" "https://$site_address/api/ping"
curl --fail --silent --show-error --max-time 10 \
  --resolve "$site_address:443:127.0.0.1" "https://$site_address/" -o /dev/null
printf '\nDeploy completed: https://%s\n' "$site_address"
"${compose[@]}" ps
REMOTE
