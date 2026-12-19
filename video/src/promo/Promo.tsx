// The 45 s promo: fast cuts, four calls in three accents and two languages, then "live in days", proof and a CTA.
//   Hook 2.7 s → Reveal 2.3 s → 4 calls ~22 s → Any voice 3 s → Days 5 s → Proof 3.5 s → CTA 4 s
// Voices: Kokoro-82M (English, scripted lines) and one REAL Hindi line from a recorded live call (scripts/make_promo_audio.py).
import { AbsoluteFill, Html5Audio, interpolate, Sequence, Series, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Orb } from "../components/Orb";
import { ease, pop, sceneFade } from "../components/motion";
import { C, FONT, FPS } from "../theme";
import promo from "../promo.json";

type Scene = {
  id: string;
  flag: string;
  title: string;
  voice: string;
  persona: string;
  caller: string;
  caller_en?: string;
  agent: string;
  agent_en?: string;
  tool: string[];
  model: string;
  real: boolean;
  duration: number;
  level: number[];
};
const SCENES = promo.scenes as Scene[];

const CALLER = 26; // frames the caller's line is on screen before the agent answers
const AFTER = 12;
const callLen = (s: Scene) => CALLER + Math.ceil(s.duration * FPS) + AFTER;
const F = { hook: 80, reveal: 70, any: 95, days: 165, proof: 120, cta: 140 };
export const PROMO_SCENES = [F.hook, F.reveal, ...SCENES.map(callLen), F.any, F.days, F.proof, F.cta];
export const PROMO_FRAMES = PROMO_SCENES.reduce((a, b) => a + b, 0);
const CALLS_START = F.hook + F.reveal;
const CALLS_END = CALLS_START + SCENES.map(callLen).reduce((a, b) => a + b, 0);

const useV = () => {
  const { width, height } = useVideoConfig();
  return height > width;
};
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

// A whole-scene "whip": slides in from the right with a blur, leaves to the left.
function Whip({ total, children }: { total: number; children: React.ReactNode }) {
  const f = useCurrentFrame();
  const x = interpolate(f, [0, 8, total - 6, total], [120, 0, 0, -120], clamp);
  const blur = interpolate(f, [0, 8, total - 6, total], [14, 0, 0, 14], clamp);
  return <AbsoluteFill style={{ transform: `translateX(${x}px)`, filter: `blur(${blur}px)`, opacity: sceneFade(f, total, 6) }}>{children}</AbsoluteFill>;
}

function Hook() {
  const f = useCurrentFrame();
  const v = useV();
  const lines = ["Your phone rings.", "Nobody answers.", "They call someone else."];
  return (
    <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", opacity: sceneFade(f, F.hook, 5) }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12, textAlign: "center" }}>
        {lines.map((l, i) => {
          const t = ease(f, i * 20, 9);
          return (
            <div key={l} style={{ fontFamily: i === 2 ? FONT.displayItalic : FONT.display, fontSize: v ? 104 : 120, lineHeight: 1.02, color: i === 2 ? C.peach : C.text, opacity: t * (f > i * 20 + 20 && i < 2 ? 0.35 : 1), transform: `translateY(${(1 - t) * 36}px) scale(${0.96 + t * 0.04})`, filter: `blur(${(1 - t) * 10}px)` }}>
              {l}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
}

function Reveal() {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const v = useV();
  const name = ease(f, 8, 12);
  return (
    <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", opacity: sceneFade(f, F.reveal, 6) }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 28 }}>
        <div style={{ transform: `scale(${pop(f, fps, 0)})` }}>
          <Orb size={v ? 220 : 180} glow={1.5} />
        </div>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 150 : 160, lineHeight: 0.9, color: C.text, opacity: name, letterSpacing: `${(1 - name) * 0.25}em` }}>earshot</div>
        <div style={{ fontFamily: FONT.sans, fontSize: v ? 40 : 38, color: C.muted, opacity: ease(f, 20, 12), textAlign: "center", maxWidth: v ? 860 : 1400 }}>
          AI voice agents that <span style={{ color: C.text }}>answer, book and follow up.</span>
        </div>
      </div>
    </AbsoluteFill>
  );
}

function Call({ s, n }: { s: Scene; n: number }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const v = useV();
  const total = callLen(s);
  const a = f - CALLER; // frames into the agent's audio
  const level = a >= 0 ? (s.level[Math.min(s.level.length - 1, a)] ?? 0) : 0;
  const callerIn = ease(f, 2, 10);
  const agentIn = ease(f, CALLER - 2, 10);
  const toolAt = CALLER + Math.round(s.duration * fps * 0.55);
  const tool = pop(f, fps, toolAt);
  const hindi = !!s.agent_en;
  const bubble = (who: string, text: string, en: string | undefined, mine: boolean, o: number) => (
    <div style={{ alignSelf: mine ? "flex-start" : "flex-end", maxWidth: v ? 900 : 920, opacity: o, transform: `translateY(${(1 - o) * 24}px)` }}>
      <div style={{ fontSize: v ? 22 : 18, letterSpacing: "0.14em", fontWeight: 600, color: mine ? C.peach : C.sage, marginBottom: 10, textAlign: mine ? "left" : "right" }}>{who}</div>
      <div style={{ padding: v ? "24px 30px" : "22px 30px", borderRadius: 26, background: mine ? "rgba(227,147,107,0.10)" : C.panel, border: `1px solid ${mine ? "rgba(227,147,107,0.35)" : C.line}` }}>
        <div style={{ fontFamily: hindi ? FONT.hindi : FONT.sans, fontSize: mine ? (v ? 50 : 46) : v ? 38 : 34, fontWeight: mine ? 500 : 400, lineHeight: 1.25, color: C.text }}>{text}</div>
        {en && <div style={{ fontSize: v ? 28 : 24, color: C.muted, marginTop: 10 }}>{en}</div>}
      </div>
    </div>
  );
  return (
    <Whip total={total}>
      <AbsoluteFill style={{ background: C.bg, fontFamily: FONT.sans, color: C.text }}>
        <Sequence from={CALLER} layout="none">
          <Html5Audio src={staticFile(`promo/${s.id}.wav`)} />
        </Sequence>
        {/* top: which call, which voice */}
        <div style={{ position: "absolute", top: v ? 130 : 60, left: v ? 70 : 90, right: v ? 70 : 90, display: "flex", flexDirection: v ? "column" : "row", gap: v ? 18 : 0, justifyContent: "space-between", alignItems: v ? "flex-start" : "center" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
            <span style={{ fontFamily: FONT.mono, fontSize: v ? 26 : 22, color: C.muted }}>0{n + 1}/0{SCENES.length}</span>
            <span style={{ padding: "6px 14px", borderRadius: 8, background: C.text, color: C.bg, fontWeight: 600, fontSize: v ? 24 : 20, letterSpacing: "0.08em" }}>{s.flag}</span>
            <span style={{ fontSize: v ? 38 : 34, fontWeight: 500 }}>{s.title}</span>
          </div>
          <div style={{ fontSize: v ? 26 : 22, color: C.muted }}>
            Voice: <span style={{ color: C.text }}>{s.persona}</span> · {s.model}
          </div>
        </div>
        {/* middle: orb + the exchange */}
        <div style={{ position: "absolute", inset: 0, display: "flex", flexDirection: v ? "column" : "row", alignItems: "center", justifyContent: "center", gap: v ? 60 : 110, padding: v ? "300px 70px 260px" : "0 130px" }}>
          <div style={{ flex: "none", display: "flex", flexDirection: "column", alignItems: "center", gap: 26 }}>
            <Orb size={v ? 260 : 300} level={level} listening={a < 0} />
            <div style={{ fontSize: v ? 28 : 22, color: a < 0 ? C.sage : C.muted }}>{a < 0 ? "Caller speaking" : `${s.persona} answering`}</div>
          </div>
          <div style={{ flex: v ? "none" : 1, display: "flex", flexDirection: "column", gap: 30, width: v ? "100%" : undefined }}>
            {bubble("CALLER", s.caller, s.caller_en, false, callerIn)}
            {bubble(s.persona.toUpperCase(), s.agent, s.agent_en, true, agentIn)}
            <div style={{ alignSelf: "flex-start", display: "flex", alignItems: "center", gap: 14, padding: "14px 22px", borderRadius: 14, background: "rgba(143,196,161,0.10)", border: `1px solid ${C.sage}`, opacity: Math.min(1, tool), transform: `scale(${0.85 + 0.15 * tool})` }}>
              <span style={{ width: 26, height: 26, borderRadius: 13, background: C.sage, color: C.bg, display: "grid", placeItems: "center", fontWeight: 700, fontSize: 16 }}>✓</span>
              <span style={{ fontFamily: FONT.mono, fontSize: v ? 28 : 24, color: C.text }}>{s.tool[0]}()</span>
              <span style={{ fontSize: v ? 24 : 21, color: C.muted }}>{s.tool[1]}</span>
            </div>
          </div>
        </div>
        <div style={{ position: "absolute", bottom: v ? 90 : 40, left: 0, right: 0, textAlign: "center", fontSize: v ? 22 : 18, color: "rgba(143,135,124,0.8)" }}>
          {s.real ? "Real call on the live app · recorded 18 Dec 2026 · caller voice generated" : "Scripted demo · voice generated by Earshot (Kokoro-82M)"}
        </div>
      </AbsoluteFill>
    </Whip>
  );
}

function AnyVoice() {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const v = useV();
  const voices = [
    ["Ava", "US"],
    ["Michael", "US"],
    ["Emma", "UK"],
    ["George", "UK"],
    ["Meera", "IN · Hindi"],
    ["Kabir", "IN · Hindi"],
  ];
  return (
    <Whip total={F.any}>
      <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", gap: 54, fontFamily: FONT.sans, color: C.text }}>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 96 : 104, lineHeight: 1, textAlign: "center", opacity: ease(f, 0, 10) }}>
          One agent. <span style={{ fontFamily: FONT.displayItalic, color: C.peach }}>Any voice.</span>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: v ? "repeat(2, 1fr)" : "repeat(6, auto)", gap: 18 }}>
          {voices.map(([name, where], i) => {
            const p = pop(f, fps, 8 + i * 4);
            return (
              <div key={name} style={{ padding: v ? "22px 34px" : "20px 30px", borderRadius: 18, background: C.panel, border: `1px solid ${C.line}`, opacity: Math.min(1, p), transform: `translateY(${(1 - p) * 40}px)`, display: "flex", flexDirection: "column", gap: 6 }}>
                <span style={{ fontSize: v ? 38 : 34, fontWeight: 500 }}>{name}</span>
                <span style={{ fontSize: v ? 22 : 19, color: where.startsWith("IN") ? C.peach : C.muted }}>{where}</span>
              </div>
            );
          })}
        </div>
        <div style={{ fontSize: v ? 32 : 30, color: C.muted, opacity: ease(f, 40, 12) }}>English and Hindi · open-source voices on our own GPU</div>
      </AbsoluteFill>
    </Whip>
  );
}

function Days() {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const v = useV();
  const steps = [
    ["Day 1", "Your script, your voice, your rules"],
    ["Day 2", "Connected to your phone line and calendar"],
    ["Day 3", "Live: answering every call, 24/7"],
  ];
  const line = interpolate(f, [24, 110], [0, 1], clamp);
  return (
    <Whip total={F.days}>
      <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", gap: v ? 60 : 70, fontFamily: FONT.sans, color: C.text, padding: v ? "0 70px" : "0 140px" }}>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 110 : 120, lineHeight: 1, textAlign: "center", opacity: ease(f, 0, 10) }}>
          Live in days, <span style={{ fontFamily: FONT.displayItalic, color: C.peach }}>not weeks.</span>
        </div>
        <div style={{ position: "relative", display: "flex", flexDirection: v ? "column" : "row", gap: v ? 26 : 34, width: "100%" }}>
          {!v && <div style={{ position: "absolute", top: 34, left: 40, height: 3, width: `calc(${line * 100}% - 80px)`, background: C.sage, opacity: 0.6 }} />}
          {steps.map(([day, what], i) => {
            const p = pop(f, fps, 20 + i * 28);
            return (
              <div key={day} style={{ flex: 1, position: "relative", padding: v ? "30px 36px" : "30px 34px", borderRadius: 22, background: C.panel, border: `1px solid ${i === 2 ? C.sage : C.line}`, opacity: Math.min(1, p), transform: `translateY(${(1 - p) * 34}px)` }}>
                <div style={{ fontFamily: FONT.mono, fontSize: v ? 30 : 26, color: i === 2 ? C.sage : C.peach, marginBottom: 12 }}>{day}</div>
                <div style={{ fontSize: v ? 38 : 34, lineHeight: 1.25 }}>{what}</div>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </Whip>
  );
}

function Proof() {
  const f = useCurrentFrame();
  const v = useV();
  const stats = [
    ["1.1 s", "to answer", "measured on live calls", C.sage],
    ["24/7", "never misses a call", "nights, weekends, holidays", C.text],
    ["2", "languages, 6 voices", "English (US, UK) · Hindi", C.peach],
  ] as const;
  return (
    <Whip total={F.proof}>
      <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", fontFamily: FONT.sans, color: C.text, padding: v ? "0 70px" : "0 140px" }}>
        <div style={{ display: "flex", flexDirection: v ? "column" : "row", gap: v ? 28 : 34, width: "100%" }}>
          {stats.map(([big, what, note, color], i) => {
            const t = ease(f, 4 + i * 12, 12);
            return (
              <div key={big} style={{ flex: 1, padding: v ? "34px 40px" : "40px 40px", borderRadius: 24, background: C.panel, border: `1px solid ${C.line}`, opacity: t, transform: `translateY(${(1 - t) * 30}px)` }}>
                <div style={{ fontFamily: FONT.display, fontSize: v ? 140 : 150, lineHeight: 1, color }}>{big}</div>
                <div style={{ fontSize: v ? 38 : 34, marginTop: 14 }}>{what}</div>
                <div style={{ fontSize: v ? 26 : 22, color: C.muted, marginTop: 8 }}>{note}</div>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </Whip>
  );
}

function CTA() {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const v = useV();
  const btn = pop(f, fps, 26);
  return (
    <AbsoluteFill style={{ background: C.bg, justifyContent: "center", alignItems: "center", flexDirection: "column", gap: 30, fontFamily: FONT.sans, color: C.text, opacity: interpolate(f, [0, 8], [0, 1], clamp) }}>
      <div style={{ transform: `scale(${pop(f, fps, 0)})` }}>
        <Orb size={v ? 170 : 140} glow={1.5} />
      </div>
      <div style={{ fontFamily: FONT.display, fontSize: v ? 140 : 150, lineHeight: 0.9, opacity: ease(f, 6, 12) }}>earshot</div>
      <div style={{ fontSize: v ? 38 : 34, color: C.muted, opacity: ease(f, 14, 12), textAlign: "center" }}>Never miss a customer call again.</div>
      <div style={{ marginTop: 18, padding: v ? "26px 56px" : "24px 54px", borderRadius: 999, background: C.peach, color: C.bg, fontSize: v ? 40 : 36, fontWeight: 600, opacity: Math.min(1, btn), transform: `scale(${0.8 + 0.2 * btn})`, boxShadow: "0 20px 60px rgba(227,147,107,0.35)" }}>Book a demo →</div>
    </AbsoluteFill>
  );
}

// Music: fuller between calls, low while a voice speaks, faded at both ends.
const musicVolume = (fr: number) =>
  interpolate(fr, [0, 10, CALLS_START - 10, CALLS_START + 6, CALLS_END - 6, CALLS_END + 10, PROMO_FRAMES - 40, PROMO_FRAMES], [0, 0.5, 0.5, 0.12, 0.12, 0.5, 0.5, 0], clamp);

export function PromoVideo() {
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      <Html5Audio src={staticFile("promo/music.wav")} volume={musicVolume} />
      <Series>
        <Series.Sequence durationInFrames={F.hook}>
          <Hook />
        </Series.Sequence>
        <Series.Sequence durationInFrames={F.reveal}>
          <Reveal />
        </Series.Sequence>
        {SCENES.map((s, i) => (
          <Series.Sequence key={s.id} durationInFrames={callLen(s)}>
            <Call s={s} n={i} />
          </Series.Sequence>
        ))}
        <Series.Sequence durationInFrames={F.any}>
          <AnyVoice />
        </Series.Sequence>
        <Series.Sequence durationInFrames={F.days}>
          <Days />
        </Series.Sequence>
        <Series.Sequence durationInFrames={F.proof}>
          <Proof />
        </Series.Sequence>
        <Series.Sequence durationInFrames={F.cta}>
          <CTA />
        </Series.Sequence>
      </Series>
    </AbsoluteFill>
  );
}
