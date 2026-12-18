// What it does: the real app (screen recording) on one side, the jobs it handles popping in on the other.
import { AbsoluteFill, OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ease, pop, sceneFade } from "../components/motion";
import { C, FONT } from "../theme";

export const USECASES_FRAMES = 150;
const CASES: [string, string][] = [
  ["Failed delivery", "rebooks the slot"],
  ["Cash on delivery", "sends a payment link"],
  ["Unclear address", "gets a landmark"],
  ["Clinic reminder", "confirms or moves it"],
  ["Free talk", "chats, checks live news"],
  ["Two voices", "female or male · Hindi or English"],
];

export function UseCases() {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const v = height > width;
  const shot = ease(frame, 0, 18);
  return (
    <AbsoluteFill style={{ background: C.bg, opacity: sceneFade(frame, USECASES_FRAMES, 8), fontFamily: FONT.sans, color: C.text, flexDirection: v ? "column" : "row", alignItems: "center", justifyContent: "center", gap: v ? 60 : 90, padding: v ? "0 60px" : "0 110px" }}>
      {/* the real app, filmed in Chrome (public/material/app_screen.mp4) */}
      <div style={{ width: v ? 900 : 940, flex: "none", borderRadius: 22, overflow: "hidden", border: `1px solid ${C.line}`, boxShadow: "0 40px 120px rgba(0,0,0,0.6)", opacity: shot, transform: `perspective(1600px) rotateY(${v ? 0 : (1 - shot) * -18 + 6}deg) translateY(${(1 - shot) * 30}px)` }}>
        <div style={{ height: 38, background: C.panel, display: "flex", alignItems: "center", gap: 9, padding: "0 16px" }}>
          {["#e07b67", "#e3b26b", "#8fc4a1"].map((c) => (
            <span key={c} style={{ width: 12, height: 12, borderRadius: 6, background: c, opacity: 0.8 }} />
          ))}
          <span style={{ marginLeft: 16, fontSize: 15, color: C.muted, fontFamily: FONT.mono }}>earshot · live call</span>
        </div>
        <OffthreadVideo src={staticFile("material/app_screen.mp4")} startFrom={3 * fps} muted style={{ width: "100%", display: "block" }} />
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: v ? 18 : 16, width: v ? 900 : undefined, flex: v ? "none" : 1 }}>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 74 : 70, lineHeight: 1, marginBottom: 14, opacity: ease(frame, 4, 14) }}>One agent, many calls.</div>
        {CASES.map(([title, what], i) => {
          const p = pop(frame, fps, 14 + i * 9);
          return (
            <div key={title} style={{ opacity: Math.min(1, p), transform: `translateX(${(1 - p) * 60}px)`, display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 24, padding: v ? "22px 28px" : "18px 26px", borderRadius: 16, background: C.panel, border: `1px solid ${C.line}` }}>
              <span style={{ fontSize: v ? 34 : 30, fontWeight: 500 }}>{title}</span>
              <span style={{ fontSize: v ? 26 : 23, color: i === 5 ? C.peach : C.muted }}>{what}</span>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
}
