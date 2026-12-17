#!/usr/bin/env bash
# Run ON THE POD (boot.sh starts it): stop the pod when nobody has used the app for IDLE_MINUTES (default 15).
# A GPU bills every hour it is on; a stopped pod bills only its disk. Open live calls always count as "in use".
#
#   every 60 s: GET localhost:8000/api/activity ─► {"idle_s": 912.4, "active_calls": 0} ─► idle too long? ─► stop
set -uo pipefail
LIMIT=$(( ${IDLE_MINUTES:-15} * 60 ))
# RunPod puts RUNPOD_POD_ID and a pod-scoped RUNPOD_API_KEY in the main process's environment (PID 1), not
# always in ours (an SSH shell, nohup): take them from there. The key is never printed.
for v in RUNPOD_POD_ID RUNPOD_API_KEY; do
  [ -n "${!v:-}" ] || export "$(tr '\0' '\n' < /proc/1/environ | grep "^$v=" | head -1)"
done
echo "idle_stop: will stop pod ${RUNPOD_POD_ID:-?} after ${LIMIT} s without use"
while sleep 60; do
  a=$(curl -sf localhost:8000/api/activity) || continue   # app restarting: never stop because of that
  idle=$(echo "$a" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(0 if d["active_calls"] else int(d["idle_s"]))')
  if [ "$idle" -ge "$LIMIT" ]; then
    echo "$(date -u +%FT%TZ) idle ${idle} s: stopping the pod"
    # runpodctl comes with RunPod pods, which also set RUNPOD_POD_ID (and a pod-scoped RUNPOD_API_KEY) for it.
    runpodctl stop pod "$RUNPOD_POD_ID" && exit 0
    echo "runpodctl failed; trying again in a minute"
  fi
done
