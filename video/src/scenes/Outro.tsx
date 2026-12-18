// The end card.
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { Orb } from "../components/Orb";
import { ease, pop } from "../components/motion";
import { C, FONT } from "../theme";

export const OUTRO_FRAMES = 105;

export function Outro() {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const v = height > width;
  return (
    <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", flexDirection: "column", gap: 30 }}>
      <div style={{ transform: `scale(${pop(frame, fps, 0)})` }}>
        <Orb size={v ? 170 : 140} glow={1.4} />
      </div>
      <div style={{ fontFamily: FONT.display, fontSize: v ? 140 : 150, color: C.text, lineHeight: 0.9, opacity: ease(frame, 8, 14) }}>earshot</div>
      <div style={{ fontFamily: FONT.sans, fontSize: v ? 34 : 32, color: C.muted, opacity: ease(frame, 22, 16) }}>Voice agents that speak like India.</div>
    </AbsoluteFill>
  );
}
