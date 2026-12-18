#!/usr/bin/env bash
# Render one format, then bring the sound to the usual online loudness (-14 LUFS, peaks under -1.5 dB).
#   ./scripts/finish.sh Earshot16x9 earshot-16x9      →  out/earshot-16x9.mp4
set -euo pipefail
cd "$(dirname "$0")/.."
npx remotion render src/index.ts "$1" "out/$2.raw.mp4" --log=error
ffmpeg -v error -y -i "out/$2.raw.mp4" -c:v copy -af loudnorm=I=-14:TP=-1.5:LRA=11 -ar 48000 -c:a aac -b:a 192k "out/$2.mp4"
rm "out/$2.raw.mp4"
echo "out/$2.mp4"
