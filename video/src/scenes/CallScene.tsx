// The real call. Audio, captions, the orb's loudness, the tool cards and the "answered in" badges all come from
// timeline.json, cut from the live-site recordings (scripts/make_edit.py): nothing here is invented.
import { AbsoluteFill, Html5Audio, interpolate, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Orb } from "../components/Orb";
import { ease, pop, sceneFade } from "../components/motion";
import { C, FONT } from "../theme";

type Line = { start: number; end: number; who: "agent" | "customer"; hi: string; en: string };
type Tool = { at: number; name: string; detail: string; ok: boolean };
type Gap = { at: number; seconds: number };
export type Clip = { duration: number; lines: Line[]; tools: Tool[]; gaps: Gap[]; level: number[] };

export const LEAD = 14; // frames of the scene before the audio starts (the header arrives first)
export const TAIL = 10;
export const callFrames = (clip: Clip, fps: number) => LEAD + Math.ceil(clip.duration * fps) + TAIL;

export function CallScene({ clip, audio, chip, sub, agentName, customerName }: { clip: Clip; audio: string; chip: string; sub: string; agentName: string; customerName: string }) {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const v = height > width;
  const total = callFrames(clip, fps);
  const t = (frame - LEAD) / fps; // seconds into the audio
  const level = clip.level[Math.max(0, Math.min(clip.level.length - 1, frame - LEAD))] ?? 0;
  const speaking = clip.lines.find((l) => t >= l.start - 0.05 && t <= l.end + 0.15);
  const shown = clip.lines.filter((l) => l.start <= t + 0.05);
  const current = shown[shown.length - 1];
  const previous = shown[shown.length - 2];
  const status = speaking ? (speaking.who === "agent" ? `${agentName} is speaking` : `${customerName} is speaking`) : t < 0 ? "Calling…" : "Thinking…";
  const head = ease(frame, 0, 14);

  return (
    <AbsoluteFill style={{ background: C.bg, opacity: sceneFade(frame, total, 8), fontFamily: FONT.sans, color: C.text }}>
      <Sequence from={LEAD} layout="none">
        <Html5Audio src={staticFile(audio)} />
      </Sequence>

      {/* header: what call this is */}
      <div style={{ position: "absolute", top: v ? 120 : 64, left: v ? 70 : 96, right: v ? 70 : 96, display: "flex", justifyContent: "space-between", alignItems: "center", opacity: head, transform: `translateY(${(1 - head) * -14}px)` }}>
        <div style={{ display: "flex", alignItems: "center", gap: 16, fontSize: v ? 30 : 26 }}>
          <span style={{ width: 14, height: 14, borderRadius: 7, background: C.error, opacity: 0.6 + 0.4 * Math.sin(frame / 5) }} />
          <span style={{ letterSpacing: "0.14em", fontWeight: 600, fontSize: v ? 24 : 20, color: C.error }}>LIVE CALL</span>
          <span style={{ color: C.text }}>{chip}</span>
        </div>
        {!v && <div style={{ color: C.muted, fontSize: 22 }}>{sub}</div>}
      </div>

      <div style={{ position: "absolute", inset: 0, display: "flex", flexDirection: v ? "column" : "row", alignItems: "center", justifyContent: "center", gap: v ? 70 : 110, padding: v ? "260px 70px 300px" : "0 140px" }}>
        {/* the orb + who is talking + the measured "answered in" badge */}
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 36, flex: "none", width: v ? undefined : 470 }}>
          <Orb size={v ? 300 : 330} level={speaking?.who === "agent" ? level : 0} listening={speaking?.who === "customer"} />
          <div style={{ fontSize: v ? 30 : 24, color: speaking?.who === "customer" ? C.sage : C.muted, letterSpacing: "0.02em" }}>{status}</div>
          <div style={{ height: 52, position: "relative" }}>
            {clip.gaps.map((g) => {
              const at = LEAD + g.at * fps - 4;
              const o = interpolate(frame, [at, at + 6, at + 52, at + 62], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
              return o > 0 ? (
                <div key={g.at} style={{ position: "absolute", left: "50%", transform: `translateX(-50%) scale(${0.9 + o * 0.1})`, opacity: o, whiteSpace: "nowrap", padding: "10px 22px", borderRadius: 999, background: "rgba(143,196,161,0.14)", border: `1px solid ${C.sage}`, color: C.sage, fontSize: v ? 28 : 24, fontFamily: FONT.mono }}>
                  answered in {g.seconds.toFixed(2)} s
                </div>
              ) : null;
            })}
          </div>
        </div>

        {/* captions: the line being said (Hindi as spoken + English), the one before it dimmed */}
        <div style={{ flex: v ? "none" : 1, width: v ? "100%" : undefined, minHeight: v ? 430 : 420, display: "flex", flexDirection: "column", justifyContent: "center", gap: 34 }}>
          {previous && <Caption line={previous} dim agentName={agentName} customerName={customerName} v={v} />}
          {current && <Caption key={current.start} line={current} enter={ease(frame, LEAD + current.start * fps - 3, 10)} agentName={agentName} customerName={customerName} v={v} />}
        </div>
      </div>

      {/* tool cards: what the agent DID, from the call's own tool events */}
      <div style={{ position: "absolute", right: v ? 70 : 96, left: v ? 70 : undefined, bottom: v ? 170 : 120, display: "flex", flexDirection: "column", gap: 14, alignItems: v ? "stretch" : "flex-end" }}>
        {clip.tools.map((tool) => {
          const p = pop(frame, fps, LEAD + tool.at * fps);
          return p > 0.01 ? (
            <div key={tool.at} style={{ transform: `translateX(${(1 - p) * 80}px)`, opacity: Math.min(1, p), display: "flex", alignItems: "center", gap: 18, padding: "18px 26px", borderRadius: 18, background: C.panel, border: `1px solid ${C.line}`, boxShadow: "0 20px 60px rgba(0,0,0,0.5)" }}>
              <span style={{ width: 34, height: 34, borderRadius: 17, background: tool.ok ? C.sage : C.error, color: C.bg, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 20, fontWeight: 600 }}>✓</span>
              <span style={{ fontFamily: FONT.mono, fontSize: v ? 28 : 24, color: C.text }}>{tool.name}()</span>
              <span style={{ fontSize: v ? 26 : 22, color: C.muted }}>{tool.detail}</span>
            </div>
          ) : null;
        })}
      </div>

      <div style={{ position: "absolute", bottom: v ? 80 : 44, left: 0, right: 0, textAlign: "center", fontSize: v ? 20 : 17, color: "rgba(143,135,124,0.75)" }}>
        {v ? (
          <>
            Real call on the live app · 18 Dec 2026 · silences trimmed
            <br />
            Customer voice generated by Earshot&apos;s second voice
          </>
        ) : (
          "Real call on the live app · recorded 18 Dec 2026 · silences trimmed · customer voice generated by Earshot's second voice"
        )}
      </div>
    </AbsoluteFill>
  );
}

function Caption({ line, dim = false, enter = 1, agentName, customerName, v }: { line: Line; dim?: boolean; enter?: number; agentName: string; customerName: string; v: boolean }) {
  const agent = line.who === "agent";
  return (
    <div style={{ opacity: (dim ? 0.32 : 1) * enter, transform: `translateY(${(1 - enter) * 26}px)`, display: "flex", flexDirection: "column", gap: 12, textAlign: v ? "center" : "left" }}>
      <div style={{ fontSize: v ? 24 : 20, letterSpacing: "0.16em", textTransform: "uppercase", color: agent ? C.peach : C.sage, fontWeight: 600 }}>{agent ? agentName : customerName}</div>
      <div style={{ fontFamily: FONT.hindi, fontSize: dim ? (v ? 40 : 38) : v ? 60 : 58, lineHeight: 1.35, color: C.text, fontWeight: 500 }}>{line.hi}</div>
      <div style={{ fontSize: dim ? (v ? 26 : 24) : v ? 34 : 32, color: C.muted, lineHeight: 1.3 }}>{line.en}</div>
    </div>
  );
}
