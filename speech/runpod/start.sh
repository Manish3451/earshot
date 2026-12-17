#!/usr/bin/env bash
# Run ON THE POD after every pod start. Starts both servers in the background; logs in /workspace/logs.
#
#   internet ─► RunPod proxy ─► :8100 our speech service (needs X-Speech-Token)
#                                  ├─ Maya Transcribe (in this process, on the GPU)
#                                  └─► 127.0.0.1:8080 Maya 2 server (NOT exposed: only reachable from inside)
set -euo pipefail
export HF_HOME=/workspace/hf PATH="$HOME/.local/bin:$PATH"
: "${SPEECH_TOKEN:?set SPEECH_TOKEN first, e.g. export SPEECH_TOKEN=... (same value as in your Mac .env)}"
mkdir -p /workspace/logs

pkill -f "maya3.server" || true
pkill -f "uvicorn speech.server" || true

cd /workspace/maya3
nohup .venv/bin/python -m maya3.server --ckpt maya-research/maya2-native --host 127.0.0.1 --port 8080 \
  --max-seats 8 > /workspace/logs/maya2.log 2>&1 &

echo -n "waiting for Maya 2 "
until curl -sf localhost:8080/health >/dev/null; do sleep 2; echo -n .; done; echo " up"

cd /workspace/speech
TTS_BACKEND=maya2 MAYA2_URL=http://127.0.0.1:8080 MAYA2_VOICE="${MAYA2_VOICE:-Nivedita}" MAYA2_TEMPERATURE="${MAYA2_TEMPERATURE:-}" TTS_SPEED="${TTS_SPEED:-1.25}" SPEECH_TOKEN="$SPEECH_TOKEN" \
  nohup .venv/bin/uvicorn speech.server:app --host 0.0.0.0 --port 8100 > /workspace/logs/speech.log 2>&1 &

echo -n "waiting for the speech service "
until curl -sf -H "x-speech-token: $SPEECH_TOKEN" localhost:8100/health >/dev/null; do sleep 2; echo -n .; done; echo
curl -s -H "x-speech-token: $SPEECH_TOKEN" localhost:8100/health; echo
nvidia-smi --query-gpu=memory.used,memory.total --format=csv
