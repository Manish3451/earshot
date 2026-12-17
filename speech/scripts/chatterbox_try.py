"""Chatterbox Multilingual on the pod: the same reply as voice_try/, at three emotion levels.

Run on the pod:  cd /workspace/chatterbox && .venv/bin/python /workspace/speech/scripts/chatterbox_try.py
The voice is copied from one of our own Maya 2 samples (Nivedita), so it sounds like the same person.
Writes /workspace/voice_try/chatterbox_*.wav and prints how long each took to make (the GPU is shared with Maya 2).
"""

import time

import torch
import torchaudio
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

REF = "/workspace/voice_try/Nivedita_lively_t0.9.wav"
OUT = "/workspace/voice_try"
TEXT = "अच्छा, समझ गई। आपका पार्सल आज डिलीवर नहीं हो पाया, क्योंकि घर पर कोई नहीं था। तो बताइए, कल शाम को भेज दें?"

# exaggeration: 0.5 = the model's default; higher = more emotion. cfg_weight lower = looser, faster pacing
# (the project's README suggests lowering it when exaggeration is high).
TRIES = {"normal": (0.5, 0.5), "expressive": (0.8, 0.4), "very_expressive": (1.1, 0.3)}


def main() -> None:
    t = time.perf_counter()
    model = ChatterboxMultilingualTTS.from_pretrained(device="cuda")
    print(f"loaded in {time.perf_counter() - t:.1f} s")
    for name, (exaggeration, cfg) in TRIES.items():
        t = time.perf_counter()
        wav = model.generate(TEXT, language_id="hi", audio_prompt_path=REF, exaggeration=exaggeration, cfg_weight=cfg)
        took = time.perf_counter() - t
        torchaudio.save(f"{OUT}/chatterbox_{name}.wav", wav.to(torch.float32).cpu(), model.sr)
        secs = wav.shape[-1] / model.sr
        print(f"chatterbox_{name}.wav: {secs:.2f} s of audio, made in {took:.2f} s (whole reply, not streamed)")


if __name__ == "__main__":
    main()
