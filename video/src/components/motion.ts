// Small motion helpers, so every scene moves the same way.
import { Easing, interpolate, spring } from "remotion";

// 0 → 1 over `dur` frames, starting at `from`, with a soft ease-out.
export const ease = (frame: number, from: number, dur: number) =>
  interpolate(frame, [from, from + dur], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });

// A springy 0 → 1 (slight overshoot), for things that pop in.
export const pop = (frame: number, fps: number, from: number) => spring({ frame: frame - from, fps, config: { damping: 14, stiffness: 140, mass: 0.7 } });

// Fade a whole scene in at its start and out at its end.
export const sceneFade = (frame: number, total: number, edge = 10) =>
  interpolate(frame, [0, edge, total - edge, total], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
