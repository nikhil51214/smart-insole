#!/bin/sh
set -e

# Apply database migrations.
alembic upgrade head

# Auto-reseed sample data in the background if the uploads directory is empty
# (happens after Render restarts wipe ephemeral storage, or on first deploy).
# The script waits for the API to be healthy before uploading.
python scripts/auto_reseed.py &

# Start the API server.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers "${UVICORN_WORKERS:-1}"
