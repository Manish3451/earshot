#!/usr/bin/env bash
# Run ON THE POD at every start (set it as the pod's start command, see docs/DEPLOY.md): everything, in order.
#
#   Maya 2 :8080 ─► speech :8100 ─► app :8000 (public via the RunPod proxy, behind ACCESS_CODE) ─► idle_stop.sh
#
# Needs, in /workspace (it survives a pod stop; mode 600, never in git):
#   .speech_token  export SPEECH_TOKEN=...       .llm_env  LLM_API_KEY=... LLM_MAX_COST_USD=0.50
#   .app_env       ACCESS_CODE=...  (optional: IDLE_MINUTES=15, MAYA2_VOICE, TTS_SPEED)
set -euo pipefail
mkdir -p /workspace/logs /workspace/data
exec >>/workspace/logs/boot.log 2>&1
echo "=== boot $(date -u +%FT%TZ)"
. /workspace/.speech_token
if [ -f /workspace/.app_env ]; then set -a; . /workspace/.app_env; set +a; fi
bash /workspace/speech/runpod/start.sh
APP_HOST=0.0.0.0 RESCUE_BRAIN=llm bash /workspace/speech/runpod/start_app.sh
pkill -f idle_stop.sh || true
nohup bash /workspace/speech/runpod/idle_stop.sh >>/workspace/logs/idle.log 2>&1 < /dev/null &
echo "=== ready $(date -u +%FT%TZ)"
