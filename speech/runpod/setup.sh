#!/usr/bin/env bash
# Run ON THE POD, once per new pod. Installs Maya 2 (voice) and our speech service (Maya Transcribe).
#
#   /workspace is the pod's volume: it survives "stop" and "start", so models download only once.
#
#   /workspace/maya3     Maya 2 Native engine, its own venv (torch 2.8 + transformers 5.6.2, pinned by Maya)
#   /workspace/speech    our speech service, its own venv (newer transformers for Maya Transcribe)
#   /workspace/hf        Hugging Face model cache (several GB)
#
# Two venvs because the two models pin different library versions. They talk over localhost:8080.
set -euo pipefail
export HF_HOME=/workspace/hf
# A status file the Mac can poll: "running", then "ok" or "failed at line N".
echo running > /workspace/setup.status
trap 'echo "failed at line $LINENO" > /workspace/setup.status' ERR

echo "== GPU =="
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
python3 --version

echo "== uv (fast Python package manager) =="
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"

echo "== Maya 2 Native =="
cd /workspace
[ -d maya3 ] || git clone https://github.com/MayaResearch/maya2-native maya3
cd maya3
[ -d .venv ] || uv venv --python 3.12 .venv
# unsafe-best-match: take each package's best version from EITHER index. Without it uv takes "packaging" from the
# PyTorch index (an old copy) and the build fails with "Cannot import packaging.licenses".
uv pip install --python .venv/bin/python -e ".[server]" \
  --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match

echo "== our speech service (copied here from the Mac by rsync) =="
cd /workspace/speech
uv sync

echo "== download model weights now, not during the first call =="
.venv/bin/python -c "from huggingface_hub import snapshot_download as d; d('maya-research/maya-transcribe'); d('maya-research/maya2-native')"

echo ok > /workspace/setup.status
echo "setup done. Next: bash /workspace/speech/runpod/start.sh"
