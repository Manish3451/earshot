// The voice orb: Earshot's peach "blob". It swells with the real loudness of the call audio (timeline.json "level"),
// and a sage ring ripples out while the customer talks.
import { interpolate, useCurrentFrame } from "remotion";
import { C } from "../theme";

export function Orb({ size, level = 0, listening = false, glow = 1, breathe = true }: { size: number; level?: number; listening?: boolean; glow?: number; breathe?: boolean }) {
  const frame = useCurrentFrame();
  const idle = breathe ? Math.sin(frame / 18) * 0.015 : 0;
  const scale = 1 + idle + level * 0.14;
  const ring = (frame % 36) / 36; // one ripple every 1.2 s
  return (
    <div style={{ position: "relative", width: size, height: size }}>
      <div style={{ position: "absolute", inset: -size * 0.6, borderRadius: "50%", background: `radial-gradient(circle, rgba(227,147,107,${0.28 * glow + level * 0.25}) 0%, rgba(227,147,107,0) 60%)`, transform: `scale(${scale})` }} />
      {listening && (
        <div style={{ position: "absolute", inset: 0, borderRadius: "50%", border: `2px solid ${C.sage}`, opacity: interpolate(ring, [0, 1], [0.7, 0]), transform: `scale(${1 + ring * 0.6})` }} />
      )}
      <div
        style={{
          position: "absolute",
          inset: 0,
          borderRadius: "50%",
          transform: `scale(${scale})`,
          background: `radial-gradient(circle at 34% 30%, #fff1e6 0%, ${C.peachLight} 22%, ${C.peach} 62%, #b8603d 100%)`,
          boxShadow: `0 0 ${size * 0.35}px rgba(227,147,107,${0.35 * glow}), inset -${size * 0.06}px -${size * 0.08}px ${size * 0.2}px rgba(120,50,20,0.35)`,
          filter: listening ? "saturate(0.75) brightness(0.85)" : "none",
        }}
      />
    </div>
  );
}
