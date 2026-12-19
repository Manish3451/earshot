"""Speech to text with Maya Transcribe (maya-research/maya-transcribe, Apache-2.0, 0.8B, built on Qwen3-ASR).

    audio (16 kHz mono, ≤ 30 s) ──► processor (audio → features + a text prompt) ──► model.generate ──► text

It is an "audio language model": like an LLM, it writes the transcript token by token, and a
prompt steers it. "style: mixed" keeps English words in Latin letters ("payment pending है"),
which suits Hinglish; "style: native" writes everything in Devanagari.

Runs on CUDA (RunPod), Apple Silicon (MPS, float32, as validated on the model card) or CPU.
"""

from __future__ import annotations

import os
import time

import numpy as np
import torch

from speech.ports import STT_RATE, Ears, Transcript

MODEL_ID = "maya-research/maya-transcribe"
SAMPLE_RATE = STT_RATE
MAX_SECONDS = 30


def pick_device() -> tuple[str, torch.dtype]:
    if torch.cuda.is_available():
        return "cuda", torch.bfloat16  # the weights are stored in bf16
    if torch.backends.mps.is_available():
        return "mps", torch.float32  # the model card validated float32 on Apple Silicon
    return "cpu", torch.float32


class MayaTranscriber:
    """Adapter for the Ears port: Maya Transcribe through Hugging Face transformers."""

    def __init__(self, model_id: str = MODEL_ID, device: str | None = None):
        self.name = model_id
        from transformers import AutoModelForMultimodalLM, AutoProcessor

        self.device, self.dtype = pick_device() if device is None else (device, torch.float32)
        start = time.perf_counter()
        self.processor = AutoProcessor.from_pretrained(model_id, trust_remote_code=False)
        self.model = AutoModelForMultimodalLM.from_pretrained(model_id, dtype=self.dtype, trust_remote_code=False)
        self.model.to(self.device).eval()
        self.load_s = time.perf_counter() - start
        self.warm_s = 0.0
        if self.device == "cuda" and os.environ.get("STT_COMPILE", "1") == "1":
            self._make_fast()

    def _make_fast(self) -> None:
        """CUDA graphs: ~6x faster on an RTX 4090 (Hindi 3.7 s clip: 1,780 → 303 ms, same text).

        Plain generate() makes Python launch hundreds of tiny GPU jobs for every token written, and the GPU
        waits on Python between them (36 ms per token, measured). A *static* KV cache has a fixed shape, so
        transformers can torch.compile the step and record it as a CUDA graph: one replay per token.
        Compiling takes ~45 s, so we pay it here, at startup, with clips of several lengths,
        never during a call.
        """
        self.model.generation_config.cache_implementation = "static"
        start = time.perf_counter()
        rng = np.random.default_rng(0)
        for seconds in (1, 3, 6, 12):  # different lengths → different prompt sizes; compile each shape family now
            self.transcribe((rng.standard_normal(seconds * SAMPLE_RATE) * 0.01).astype(np.float32))
        self.warm_s = time.perf_counter() - start

    @torch.inference_mode()
    def transcribe(self, audio: np.ndarray, style: str = "mixed", language: str = "Hindi") -> Transcript:
        """audio: float32 samples at 16 kHz, mono, at most 30 seconds."""
        audio_s = len(audio) / SAMPLE_RATE
        if audio_s > MAX_SECONDS:
            raise ValueError(f"clip is {audio_s:.1f} s; the model takes at most {MAX_SECONDS} s")
        start = time.perf_counter()
        inputs = self.processor.apply_transcription_request(
            audio=audio, prompt=f"style: {style}", language=language
        ).to(self.device, self.dtype)
        output_ids = self.model.generate(**inputs, max_new_tokens=256, do_sample=False)
        new_ids = output_ids[:, inputs["input_ids"].shape[1] :]  # drop the prompt; keep only what it wrote
        text = self.processor.decode(new_ids, return_format="transcription_only")[0].strip()
        return Transcript(text, round(audio_s, 2), round((time.perf_counter() - start) * 1000, 1), self.device)


WHISPER_ID = "openai/whisper-large-v3-turbo"  # MIT, 0.8B: native English (Maya writes "I"/"you" in Devanagari)
ENGLISH = {"English", "english", "en"}


class WhisperEars:
    """Adapter for the Ears port: Whisper large-v3-turbo, forced to English. Used for calls with a US/UK voice.

    Measured on Kokoro clips (2026-12-19): 5/5 word for word, names included ("Oak Street Plumbing"), where Maya
    Transcribe wrote "ओक stream swimming" and "आई can book यू" even with language=English.
    """

    def __init__(self, model_id: str = WHISPER_ID, device: str | None = None):
        from transformers import pipeline

        self.name = model_id
        self.device, self.dtype = pick_device() if device is None else (device, torch.float32)
        start = time.perf_counter()
        self.asr = pipeline("automatic-speech-recognition", model=model_id, dtype=self.dtype, device=self.device)
        self.load_s = time.perf_counter() - start
        start = time.perf_counter()
        self.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32))  # first call sets up kernels: pay it at start-up
        self.warm_s = time.perf_counter() - start

    @torch.inference_mode()
    def transcribe(self, audio: np.ndarray, style: str = "mixed", language: str = "English") -> Transcript:
        audio_s = len(audio) / SAMPLE_RATE
        if audio_s > MAX_SECONDS:
            raise ValueError(f"clip is {audio_s:.1f} s; the model takes at most {MAX_SECONDS} s")
        start = time.perf_counter()
        out = self.asr(
            {"raw": audio, "sampling_rate": SAMPLE_RATE}, generate_kwargs={"language": "english", "task": "transcribe"}
        )
        text = out["text"].strip()
        return Transcript(text, round(audio_s, 2), round((time.perf_counter() - start) * 1000, 1), self.device)


class MixedEars:
    """A router for the Ears port: language "English" goes to the English model, everything else to Maya."""

    def __init__(self, default: Ears, english: Ears):
        self.default, self.english = default, english
        self.name = f"{default.name} + {english.name}"
        self.device = default.device
        self.load_s = default.load_s + english.load_s
        self.warm_s = default.warm_s + english.warm_s

    def transcribe(self, audio: np.ndarray, style: str = "mixed", language: str = "Hindi") -> Transcript:
        ears = self.english if language in ENGLISH else self.default
        return ears.transcribe(audio, style, language)


class FakeEars:
    """Adapter for the Ears port that loads nothing: always "hears" the same words. For tests and for running the
    service with no GPU and no model download (STT_BACKEND=fake)."""

    name = "fake (no model)"
    device = "none"
    load_s = 0.0
    warm_s = 0.0

    def __init__(self, text: str = "haan ji"):
        self.text = text

    def transcribe(self, audio: np.ndarray, style: str = "mixed", language: str = "Hindi") -> Transcript:
        return Transcript(self.text, round(len(audio) / SAMPLE_RATE, 2), 0.0, self.device)


# The adapter table: STT_BACKEND picks one. Add a model here (and nowhere else in the service).
EARS = {
    "maya": MayaTranscriber,
    "whisper": WhisperEars,
    "mixed": lambda: MixedEars(MayaTranscriber(), WhisperEars()),  # production: Hindi by Maya, English by Whisper
    "fake": FakeEars,
}


def make_ears() -> Ears:
    backend = os.environ.get("STT_BACKEND", "maya")
    if backend not in EARS:
        raise ValueError(f"STT_BACKEND={backend!r}: choose one of {sorted(EARS)}")
    return EARS[backend]()


def load_wav(path: str) -> np.ndarray:
    """Any audio file → float32 mono at 16 kHz."""
    import librosa

    audio, _ = librosa.load(path, sr=SAMPLE_RATE, mono=True)
    return audio.astype(np.float32)


if __name__ == "__main__":  # uv run python -m speech.stt samples/*.wav
    import sys

    stt = MayaTranscriber()
    print(f"loaded on {stt.device} in {stt.load_s:.1f} s")
    for path in sys.argv[1:]:
        clip = load_wav(path)
        stt.transcribe(clip)  # warm-up: the first call compiles GPU kernels and is always slower
        t = stt.transcribe(clip)
        print(f"{path}: {t.audio_s} s audio → {t.ms:.0f} ms → {t.text}")
