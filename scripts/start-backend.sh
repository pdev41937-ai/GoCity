#!/bin/sh
set -eu

if [ "${APP_ENV:-}" = "hosted-demo" ]; then
    python -m backend.hosted_demo
fi
python -m alembic -c backend/alembic.ini upgrade head
if [ "${GOCITY_ENABLE_REVIEW_ACCOUNTS:-}" = "1" ]; then
  python -m backend.seed --review-accounts
else
  python -m backend.seed --fares-only
fi
exec python -m uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}"
