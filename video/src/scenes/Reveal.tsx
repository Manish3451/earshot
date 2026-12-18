// 0:03 The answer: the orb lights up, then the name, then what it does.
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { Orb } from "../components/Orb";
import { ease, pop, sceneFade } from "../components/motion";
import { C, FONT } from "../theme";

export const REVEAL_FRAMES = 105;

export function Reveal() {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const v = height > width;
  const orb = pop(frame, fps, 0);
  const name = ease(frame, 18, 16);
  const tag = ease(frame, 38, 18);
  return (
    <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", opacity: sceneFade(frame, REVEAL_FRAMES, 8) }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 34 }}>
        <div style={{ transform: `scale(${orb})` }}>
          <Orb size={v ? 230 : 200} glow={1.3} />
        </div>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 150 : 168, color: C.text, lineHeight: 0.9, opacity: name, letterSpacing: `${(1 - name) * 0.2}em` }}>earshot</div>
        <div style={{ fontFamily: FONT.sans, fontSize: v ? 40 : 38, color: C.muted, opacity: tag, transform: `translateY(${(1 - tag) * 16}px)`, textAlign: "center", maxWidth: v ? 860 : 1300, lineHeight: 1.35 }}>
          A voice agent that <span style={{ color: C.text }}>calls your customers</span>, in Hindi and English.
        </div>
      </div>
    </AbsoluteFill>
  );
}
