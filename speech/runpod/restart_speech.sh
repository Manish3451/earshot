#!/usr/bin/env bash
# Run ON THE POD: restart only our speech service (Maya 2 keeps running). Use after copying new code.
# Stops whatever listens on port 8100 (by port, not by name, so this script never matches itself).
set -euo pipefail
. /workspace/.speech_token
export HF_HOME=/workspace/hf PATH="$HOME/.local/bin:$PATH"
pid=$(ss -ltnp 'sport = :8100' | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2 || true)
[ -n "$pid" ] && kill "$pid" && sleep 2
cd /workspace/speech
TTS_BACKEND=maya2 MAYA2_URL=http://127.0.0.1:8080 MAYA2_VOICE="${MAYA2_VOICE:-Nivedita}" MAYA2_TEMPERATURE="${MAYA2_TEMPERATURE:-}" TTS_SPEED="${TTS_SPEED:-1.25}" SPEECH_TOKEN="$SPEECH_TOKEN" \
  nohup .venv/bin/uvicorn speech.server:app --host 0.0.0.0 --port 8100 > /workspace/logs/speech.log 2>&1 < /dev/null &
start=$(date +%s)
echo -n "warming up (compiles the transcriber, ~1-3 min) "
until curl -sf -H "x-speech-token: $SPEECH_TOKEN" localhost:8100/health >/dev/null; do
  sleep 3; echo -n .
  [ $(( $(date +%s) - start )) -gt 600 ] && { echo " timed out"; tail -20 /workspace/logs/speech.log; exit 1; }
done
echo " ready after $(( $(date +%s) - start )) s"
grep -i "ready on" /workspace/logs/speech.log
