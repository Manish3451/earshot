// The numbers, all measured (EVAL.md 7s, and the calls in this video), each with what it means.
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { ease, sceneFade } from "../components/motion";
import { C, FONT } from "../theme";

export const NUMBERS_FRAMES = 225;

function count(frame: number, from: number, to: number, decimals: number) {
  const t = interpolate(frame, [from, from + 30], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (to * (1 - Math.pow(1 - t, 3))).toFixed(decimals);
}

export function Numbers({ aiCost, gpuPerMin, gapLow, gapHigh }: { aiCost: number; gpuPerMin: number; gapLow: number; gapHigh: number }) {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const v = height > width;
  const stat = (i: number) => ease(frame, 16 + i * 22, 16);
  const bar = interpolate(frame, [70, 110], [4.76, 1.96], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const big = v ? 128 : 116;
  const box = { flex: 1, display: "flex", flexDirection: "column" as const, gap: 14, padding: v ? "34px 40px" : "38px 40px", borderRadius: 24, background: C.panel, border: `1px solid ${C.line}` };
  return (
    <AbsoluteFill style={{ background: C.bg, opacity: sceneFade(frame, NUMBERS_FRAMES, 8), fontFamily: FONT.sans, color: C.text, justifyContent: "center", padding: v ? "0 60px" : "0 120px", gap: v ? 34 : 46 }}>
      <div style={{ fontFamily: FONT.display, fontSize: v ? 92 : 96, lineHeight: 1, opacity: ease(frame, 0, 14), textAlign: v ? "center" : "left" }}>
        Measured, <span style={{ fontFamily: FONT.displayItalic, color: C.peach }}>not promised.</span>
      </div>
      <div style={{ display: "flex", flexDirection: v ? "column" : "row", gap: 26 }}>
        <div style={{ ...box, opacity: stat(0), transform: `translateY(${(1 - stat(0)) * 30}px)` }}>
          <div style={{ fontFamily: FONT.display, fontSize: big, lineHeight: 1, color: C.sage }}>{count(frame, 16, gapHigh, 1)} s</div>
          <div style={{ fontSize: v ? 30 : 26, color: C.text }}>from your last word to its first sound</div>
          <div style={{ fontSize: v ? 22 : 19, color: C.muted }}>{gapLow.toFixed(2)}–{gapHigh.toFixed(2)} s in the calls above</div>
        </div>
        <div style={{ ...box, opacity: stat(1), transform: `translateY(${(1 - stat(1)) * 30}px)` }}>
          <div style={{ fontFamily: FONT.display, fontSize: big, lineHeight: 1, color: C.text }}>{bar.toFixed(2)} s</div>
          <div style={{ fontSize: v ? 30 : 26 }}>to its first full answer</div>
          <div style={{ height: 10, borderRadius: 5, background: "rgba(245,240,232,0.08)", overflow: "hidden" }}>
            <div style={{ width: `${(bar / 4.76) * 100}%`, height: "100%", background: bar < 2.5 ? C.sage : C.peach, borderRadius: 5 }} />
          </div>
          <div style={{ fontSize: v ? 22 : 19, color: C.muted }}>median, down from 4.76 s by moving the app next to the GPU</div>
        </div>
        <div style={{ ...box, opacity: stat(2), transform: `translateY(${(1 - stat(2)) * 30}px)` }}>
          <div style={{ fontFamily: FONT.display, fontSize: big, lineHeight: 1, color: C.peach }}>${count(frame, 60, aiCost, 4)}</div>
          <div style={{ fontSize: v ? 30 : 26 }}>AI cost of the whole delivery call</div>
          <div style={{ fontSize: v ? 22 : 19, color: C.muted }}>+ GPU ${gpuPerMin.toFixed(3)}/min while awake (Modal L40S list price)</div>
        </div>
      </div>
      <div style={{ fontSize: v ? 26 : 24, color: C.muted, textAlign: "center", opacity: ease(frame, 110, 16) }}>
        Hearing and speaking run on <span style={{ color: C.text }}>our own GPU</span> · Maya Transcribe + Maya 2 · no speech APIs
      </div>
    </AbsoluteFill>
  );
}
