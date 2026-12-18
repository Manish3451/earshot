// The look: a dark launch style built from Earshot's own colours (frontend/src/index.css), brightened for black.
import { loadFont as loadGeist } from "@remotion/google-fonts/Geist";
import { loadFont as loadGeistMono } from "@remotion/google-fonts/GeistMono";
import { loadFont as loadSerif } from "@remotion/google-fonts/InstrumentSerif";
import { loadFont as loadDeva } from "@remotion/google-fonts/NotoSansDevanagari";

export const FONT = {
  display: loadSerif("normal", { weights: ["400"] }).fontFamily, // the "earshot" wordmark, big headlines
  displayItalic: loadSerif("italic", { weights: ["400"] }).fontFamily,
  sans: loadGeist("normal", { weights: ["400", "500", "600"] }).fontFamily,
  mono: loadGeistMono("normal", { weights: ["400"] }).fontFamily,
  hindi: loadDeva("normal", { weights: ["400", "500"] }).fontFamily,
};

export const C = {
  bg: "#0c0b0a", // warm near-black
  panel: "#161412",
  line: "rgba(245,240,232,0.10)",
  text: "#f5f0e8", // the app's sand, as text
  muted: "#8f877c",
  sage: "#8fc4a1", // the app's sage accent, lighter for a dark background
  peach: "#e3936b", // the voice
  peachLight: "#f6c3a4",
  error: "#e07b67",
};

export const FPS = 30;
