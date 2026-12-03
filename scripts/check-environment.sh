#!/bin/sh
# Invoke from the repository root. Owns only its random smoke resources.
set -eu
project=${COMPOSE_PROJECT_NAME:-queuekit}
token=$(python3 -c 'import secrets; print(secrets.token_hex(8))')
compose() { docker compose -p "$project" "$@"; }
diagnostics() { compose ps -a; compose logs --tail=80 postgres rabbitmq; }
cleanup() {
    result=$?
    trap - EXIT
    if [ "$result" -ne 0 ]; then diagnostics; fi
    compose run --rm -T app python scripts/environment_smoke.py cleanup "$token" || {
        echo "Cleanup failed; retry with token $token in project $project" >&2
        result=1
    }
    exit "$result"
}
docker info >/dev/null
compose config --quiet
compose build app
compose up -d --wait --wait-timeout 180 postgres rabbitmq || { diagnostics; exit 1; }
trap cleanup EXIT
compose run --rm -T app python scripts/environment_smoke.py prepare "$token"
compose restart postgres rabbitmq
compose up -d --wait --wait-timeout 180 postgres rabbitmq
compose run --rm -T app python scripts/environment_smoke.py verify "$token"
echo "PASS environment smoke including retained-volume restart ($project)"
