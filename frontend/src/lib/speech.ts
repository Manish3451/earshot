// Thin wrappers over the browser's own speech engines. Nothing leaves the browser for these two steps.

type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((e: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onspeechend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
};

export function makeRecognition(): Recognition | null {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  return Ctor ? new Ctor() : null;
}

export const canSpeak = () => typeof window !== "undefined" && "speechSynthesis" in window;

const DEVANAGARI = /[ऀ-ॿ]/;

/** Queue one sentence. Devanagari goes to a Hindi voice; the rest to the chosen language. */
export function speak(text: string, lang: string, onStart?: () => void, onEnd?: () => void) {
  if (!canSpeak()) return;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = DEVANAGARI.test(text) ? "hi-IN" : lang;
  const voice = speechSynthesis.getVoices().find((v) => v.lang === u.lang);
  if (voice) u.voice = voice;
  if (onStart) u.onstart = onStart;
  if (onEnd) u.onend = onEnd;
  speechSynthesis.speak(u);
}

export const stopSpeaking = () => canSpeak() && speechSynthesis.cancel();
