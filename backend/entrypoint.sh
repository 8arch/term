#!/usr/bin/env bash
set -euo pipefail

mkdir -p /workspace /var/log/lab

# Seed starter lab files only if workspace is empty
if [ ! -f /workspace/README_LAB.md ] && [ -d /app/seed_workspace ]; then
    cp -rn /app/seed_workspace/. /workspace/ || true
fi

# Initialize git repository in /workspace if not yet initialized so beginners can practice Git immediately
if [ ! -d /workspace/.git ]; then
    git -C /workspace init -q
    git -C /workspace config user.name "lab-user"
    git -C /workspace config user.email "user@docker-sandbox.local"
fi

# Ensure inner nginx log dir exists for nginx practice
mkdir -p /var/log/nginx

echo "[lab_init] Starting Python FastAPI backend on :8000..." | tee -a /var/log/lab/backend.log

exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port 8000 \
    --ws-ping-interval 20 \
    --ws-ping-timeout 20 \
    --log-level info
