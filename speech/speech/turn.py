"""Smart turn detection: has the speaker FINISHED, or just paused? Judged from the sound, not the words.

    "कल…"            (voice stays up, trailing)   ─► 0.1  not finished: keep listening
    "हाँ, कर दीजिए।"   (voice falls, a full stop)   ─► 0.9  finished: answer now

Model: Pipecat Smart Turn v3.2 (BSD-2, 8 MB ONNX, Whisper-tiny encoder + a small classifier, 23 languages).
Their published accuracy: Hindi 90.1%, Bengali 83.8%, Marathi 82.4% (benchmarks/smart-turn-v3.2-cpu.md on the
model page). Input: the last 8 s of the turn, 16 kHz mono; shorter audio is padded at the START.
Adapters, picked with TURN_BACKEND: smart (the model) | fake (fixed answer, for tests) | off.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

import numpy as np

from speech.ports import STT_RATE

REPO, FILE = "pipecat-ai/smart-turn-v3", "smart-turn-v3.2-cpu.onnx"
SECONDS = 8


@dataclass
class Judgement:
    complete: float  # probability the speaker has finished
    ms: float


class SmartTurn:
    name = f"{REPO}/{FILE}"

    def __init__(self) -> None:
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        from transformers import WhisperFeatureExtractor

        so = ort.SessionOptions()
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(hf_hub_download(REPO, FILE), sess_options=so)
        self.features = WhisperFeatureExtractor(chunk_length=SECONDS)
        self.judge(np.zeros(STT_RATE, np.float32))  # warm up once

    def judge(self, audio: np.ndarray) -> Judgement:
        t = time.perf_counter()
        audio = audio[-SECONDS * STT_RATE :]  # keep the END: that is where "finished or not" is heard
        audio = np.pad(audio, (SECONDS * STT_RATE - len(audio), 0))  # pad at the start, as the model was trained
        x = self.features(
            audio,
            sampling_rate=STT_RATE,
            return_tensors="np",
            padding="max_length",
            max_length=SECONDS * STT_RATE,
            truncation=True,
            do_normalize=True,
        ).input_features.astype(np.float32)
        p = float(self.session.run(None, {"input_features": x})[0].reshape(-1)[0])
        return Judgement(round(p, 4), round((time.perf_counter() - t) * 1000, 1))


class FakeTurn:
    """Says "finished" with a fixed probability (TURN_FAKE_P, default 0.9). No model, instant."""

    name = "fake"

    def judge(self, audio: np.ndarray) -> Judgement:
        return Judgement(float(os.environ.get("TURN_FAKE_P", "0.9")), 0.0)


TURNS = {"smart": SmartTurn, "fake": FakeTurn}


def make_turn() -> SmartTurn | FakeTurn | None:
    backend = os.environ.get("TURN_BACKEND", "off")
    if backend == "off":
        return None
    if backend not in TURNS:
        raise ValueError(f"TURN_BACKEND={backend!r}: choose one of {sorted(TURNS)} or off")
    return TURNS[backend]()
