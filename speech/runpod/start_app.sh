#!/usr/bin/env bash
# Run ON THE POD: the Earshot app (backend + built UI) next to the GPU, the way production will run.
#   browser ══ streams mic audio while you talk ══► app :8000 ─ localhost ─► speech :8100 ─► Maya 2 :8080
# Free keyword brain by default. No .env (and so no LLM key) is copied to the pod.
set -euo pipefail
. /workspace/.speech_token
pid=$(ss -ltnp 'sport = :8000' | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2 || true)
[ -n "$pid" ] && kill "$pid" && sleep 1
cd /workspace/earshot/backend
RESCUE_BRAIN="${RESCUE_BRAIN:-keyword}" SPEECH_URL=http://127.0.0.1:8100 SPEECH_TOKEN="$SPEECH_TOKEN" \
  nohup .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > /workspace/logs/app.log 2>&1 < /dev/null &
until curl -sf localhost:8000/api/rescue/speech >/dev/null; do sleep 1; done
curl -s localhost:8000/api/rescue/speech; echo
