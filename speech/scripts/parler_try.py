"""Indic Parler-TTS on the pod: the same lines as voice_try/, with the style described in words.

Run on the pod (after the model download is allowed, see docs/rescue/LEARN.md):
    cd /workspace/parler && HF_TOKEN=$(cat /workspace/.hf_token) .venv/bin/python /workspace/speech/scripts/parler_try.py

Writes /workspace/voice_try/parler_*.wav and prints how long each took to make (the GPU is shared with Maya 2).
"""

import time

import soundfile as sf
import torch
from parler_tts import ParlerTTSForConditionalGeneration
from transformers import AutoTokenizer

MODEL = "ai4bharat/indic-parler-tts"
OUT = "/workspace/voice_try"

TEXT = "अच्छा, समझ गई। आपका पार्सल आज डिलीवर नहीं हो पाया, क्योंकि घर पर कोई नहीं था। तो बताइए, कल शाम को भेज दें?"

# Divya is one of the model card's recommended Hindi voices; "female speaker" without a name = a random voice.
STYLES = {
    "warm": "Divya speaks in a warm, friendly and expressive tone at a moderately fast pace. "
    "The recording is very clear with no background noise.",
    "lively": "Divya speaks with high energy and a lively, expressive tone, quite fast, with a slightly high pitch. "
    "The recording is very clear with no background noise.",
    "calm": "Divya speaks in a calm, polite and slightly expressive tone at a moderate pace. "
    "The recording is very clear with no background noise.",
}


def main() -> None:
    dev = "cuda"
    t = time.perf_counter()
    model = ParlerTTSForConditionalGeneration.from_pretrained(MODEL, torch_dtype=torch.float16).to(dev)
    tok = AutoTokenizer.from_pretrained(MODEL)
    desc_tok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
    print(f"loaded in {time.perf_counter() - t:.1f} s")

    prompt = tok(TEXT, return_tensors="pt").to(dev)
    for name, style in STYLES.items():
        desc = desc_tok(style, return_tensors="pt").to(dev)
        t = time.perf_counter()
        audio = model.generate(
            input_ids=desc.input_ids,
            attention_mask=desc.attention_mask,
            prompt_input_ids=prompt.input_ids,
            prompt_attention_mask=prompt.attention_mask,
        )
        took = time.perf_counter() - t
        wav = audio.to(torch.float32).cpu().numpy().squeeze()
        rate = model.config.sampling_rate
        sf.write(f"{OUT}/parler_{name}.wav", wav, rate)
        print(f"parler_{name}.wav: {len(wav) / rate:.2f} s of audio, made in {took:.2f} s (whole reply, not streamed)")


if __name__ == "__main__":
    main()
