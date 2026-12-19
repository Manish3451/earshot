"""The promo's voices: scripted English lines spoken by Kokoro-82M, plus one REAL Hindi line from a recorded call.

    SCENES (text, voice)  ─► Kokoro-82M (the same model the live app uses)  ─►  public/promo/<id>.wav
    real call recording   ─► cut one line                                   ─►  public/promo/hindi.wav
                                                                             └► src/promo.json  (lengths, loudness per frame)
The English scenes are scripted demos (labelled so in the video). Run: cd speech && uv run python ../video/scripts/make_promo_audio.py
"""

import json
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro import KPipeline

VIDEO = Path(__file__).resolve().parents[1]
OUT = VIDEO / "public" / "promo"
FPS, SR = 30, 24_000

SCENES = [
    {
        "id": "dental",
        "flag": "US",
        "title": "Dental receptionist",
        "voice": "af_heart",
        "persona": "Ava",
        "caller": "Hi, can I book a cleaning this week?",
        "agent": "Of course! I have tomorrow at ten, or Thursday at two. Which works best?",
        "tool": ["book_appointment", "Tomorrow · 10:00 · Cleaning"],
    },
    {
        "id": "plumbing",
        "flag": "US",
        "title": "After-hours plumbing",
        "voice": "am_michael",
        "persona": "Michael",
        "caller": "My kitchen pipe just burst!",
        "agent": "I'm so sorry! A technician can be there by seven tonight. Shall I send them?",
        "tool": ["dispatch_technician", "Tonight · by 19:00 · Urgent"],
    },
    {
        "id": "clinic",
        "flag": "UK",
        "title": "Clinic reschedule",
        "voice": "bf_emma",
        "persona": "Emma",
        "caller": "Could I move my appointment?",
        "agent": "No problem at all. You're now booked for Thursday at three.",
        "tool": ["reschedule", "Thursday · 15:00"],
    },
]
# The real one: Meera (Maya 2, Nivedita) closing the live delivery call recorded on 2026-12-18 (see make_edit.py).
HINDI = {
    "id": "hindi",
    "flag": "IN",
    "title": "Failed delivery · Hindi",
    "voice": "Nivedita",
    "persona": "Meera",
    "caller": "हाँ, पाँच से सात ठीक है।",
    "caller_en": "Yes, 5 to 7 is fine.",
    "agent": "बहुत बढ़िया, कल शाम पाँच से सात का स्लॉट बुक हो गया है।",
    "agent_en": "Great, tomorrow 5–7 pm is booked.",
    "tool": ["reschedule", "Tomorrow · 17:00–19:00"],
    "cut": (44.00, 47.45),
}


def level(audio: np.ndarray) -> list[float]:
    hop = SR // FPS
    rms = np.array([np.sqrt((audio[i : i + hop] ** 2).mean()) for i in range(0, len(audio) - hop + 1, hop)])
    ref = np.percentile(rms[rms > 0.006], 95) if (rms > 0.006).any() else 1
    return [round(float(v), 3) for v in np.clip(rms / ref, 0, 1)]


def write(name: str, audio: np.ndarray) -> dict:
    audio = audio / max(1e-6, np.abs(audio).max()) * 0.89  # same peak for every line, so the cuts sound even
    sf.write(OUT / f"{name}.wav", audio.astype(np.float32), SR)
    return {"duration": round(len(audio) / SR, 3), "level": level(audio)}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    pipes = {lang: KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M") for lang in ("a", "b")}
    scenes = []
    for s in SCENES:
        parts = [a.numpy() for _, _, a in pipes[s["voice"][0]](s["agent"], voice=s["voice"], speed=1.08)]
        scenes.append({**s, "model": "Kokoro-82M", "real": False, **write(s["id"], np.concatenate(parts))})
    x, sr = sf.read(VIDEO / "public" / "material" / "call_delivery.wav")
    a, b = HINDI["cut"]
    clip = x[int(a * sr) : int(b * sr)]
    scenes.append({**{k: v for k, v in HINDI.items() if k != "cut"}, "model": "Maya 2", "real": True, **write("hindi", clip)})
    (VIDEO / "src" / "promo.json").write_text(json.dumps({"scenes": scenes}, ensure_ascii=False))
    for s in scenes:
        print(f"{s['id']:<9} {s['voice']:<10} {s['duration']:.2f} s  {'REAL call' if s['real'] else 'scripted'}")
