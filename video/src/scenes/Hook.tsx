// 0:00 The problem, in three beats. Each line slides up out of a blur; the one before it steps back.
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { ease, sceneFade } from "../components/motion";
import { C, FONT } from "../theme";

const LINES = ["A missed delivery.", "An unanswered call.", "A customer, gone."];
export const HOOK_FRAMES = 70;

export function Hook() {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const v = height > width;
  const size = v ? 92 : 104;
  return (
    <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", opacity: sceneFade(frame, HOOK_FRAMES, 6) }}>
      <div style={{ display: "flex", flexDirection: "column", gap: size * 0.18, alignItems: v ? "center" : "flex-start", textAlign: v ? "center" : "left" }}>
        {LINES.map((line, i) => {
          const at = i * 19;
          const t = ease(frame, at, 11);
          const active = frame < at + 19 || i === LINES.length - 1;
          return (
            <div
              key={line}
              style={{
                fontFamily: i === 2 ? FONT.displayItalic : FONT.display,
                fontSize: size,
                lineHeight: 1,
                color: i === 2 ? C.peach : C.text,
                opacity: t * (active ? 1 : 0.28),
                transform: `translateY(${(1 - t) * 40}px)`,
                filter: `blur(${(1 - t) * 12}px)`,
              }}
            >
              {line}
            </div>
          );
        })}
      </div>
      <div style={{ position: "absolute", bottom: v ? 220 : 90, width: interpolate(frame, [42, 66], [0, v ? 420 : 560], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }), height: 2, background: C.peach, opacity: 0.8 }} />
    </AbsoluteFill>
  );
}
