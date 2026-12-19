// The beat-synced promo (v3), light theme. Timeline and music come from one script (scripts/make_promo3.py):
// 150 bpm = 12 frames a beat, so every cut and pop below is on the beat.
//   hook · voice roll (6 voices, colour blocks) · WALL (the screen fills with live calls, voices overlap) ·
//   same voice in two languages · stats slams · CTA
import { AbsoluteFill, Html5Audio, interpolate, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ease, pop } from "../components/motion";
import { Orb } from "../components/Orb";
import { FONT } from "../theme";
import clipsJson from "../promo2.json";
import tl from "../promo3.json";

type Clip = { voice: string; lang: string; text: string; model: string; duration: number; level: number[] };
const CLIPS = clipsJson as Record<string, Clip>;
const B = tl.fpb; // frames per beat
export const PROMO3_FRAMES = tl.total_frames;
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

// Earshot's light theme (frontend/src/index.css)
const L = {
  paper: "#f5f0e8",
  paper2: "#fbf8f3",
  paper3: "#ede6da",
  ink: "#2f2b27",
  muted: "#6f675e",
  rule: "#e0d7c9",
  sage: "#4f7a63",
  sageSoft: "#dce7de",
  peach: "#e3936b",
  peachInk: "#a85a36",
};
// voice roll colour blocks: background, text, tag pill, tag text
const BLOCKS: [string, string, string, string][] = [
  [L.paper, L.ink, L.peachInk, L.paper2],
  [L.ink, L.paper, L.peach, L.ink],
  [L.peach, L.ink, L.ink, L.paper2],
  [L.sage, L.paper2, L.sageSoft, L.ink],
  [L.paper3, L.ink, L.peachInk, L.paper2],
  [L.ink, L.paper, L.peach, L.ink],
];

const useV = () => {
  const { width, height } = useVideoConfig();
  return height > width;
};
const sec = (k: keyof typeof tl.sections) => tl.sections[k];
const fr = (beat: number) => Math.round(beat * B);

// Sequence by beats: [start, beats) on the global timeline.
function At({ beat, beats, children }: { beat: number; beats: number; children: React.ReactNode }) {
  return (
    <Sequence from={fr(beat)} durationInFrames={fr(beats)}>
      {children}
    </Sequence>
  );
}

// Each scene enters with a punch (1.08 → 1) on its first beat.
function Punch({ children, bg }: { children: React.ReactNode; bg: string }) {
  const f = useCurrentFrame();
  return <AbsoluteFill style={{ background: bg, transform: `scale(${interpolate(f, [0, 5], [1.08, 1], clamp)})` }}>{children}</AbsoluteFill>;
}

const beatPulse = (f: number) => 1 + 0.025 * Math.exp(-(f % B) / 3); // a small kick on every beat

function Bars({ level, color, n = 30, h = 110 }: { level: number; color: string; n?: number; h?: number }) {
  const f = useCurrentFrame();
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 7, height: h }}>
      {Array.from({ length: n }, (_, i) => {
        const shape = Math.sin((i / (n - 1)) * Math.PI);
        const v = Math.max(0.07, level * shape * (0.55 + 0.45 * Math.sin(f / 2.2 + i * 1.9)));
        return <div key={i} style={{ width: 8, height: h * v, borderRadius: 4, background: color }} />;
      })}
    </div>
  );
}
const lvl = (id: string, f: number) => CLIPS[id].level[f] ?? 0;

// ---- scenes ----------------------------------------------------------------------------------------------

function Hook() {
  const f = useCurrentFrame();
  const v = useV();
  const words: [string, number, boolean][] = [
    ["Every call.", 0, false],
    ["Every language.", 2, false],
    ["Answered.", 4, true],
  ];
  return (
    <Punch bg={L.paper}>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "column", gap: 6 }}>
        {words.map(([w, at, big]) => {
          const p = pop(f, 30, fr(at));
          return (
            <div key={w} style={{ fontFamily: big ? FONT.displayItalic : FONT.display, fontSize: big ? (v ? 210 : 230) : v ? 120 : 130, lineHeight: 1, color: big ? L.peachInk : L.ink, opacity: Math.min(1, p), transform: `translateY(${(1 - p) * 60}px) scale(${big ? beatPulse(f) : 1})` }}>
              {w}
            </div>
          );
        })}
      </AbsoluteFill>
    </Punch>
  );
}

function VoiceBlock({ id, name, tag, n }: { id: string; name: string; tag: string; n: number }) {
  const f = useCurrentFrame();
  const v = useV();
  const [bg, fg, accent, pillText] = BLOCKS[n % BLOCKS.length];
  const c = CLIPS[id];
  const t = ease(f, 0, 6);
  return (
    <Punch bg={bg}>
      <Sequence from={2} layout="none">
        <Html5Audio src={staticFile(`promo2/${id}.wav`)} />
      </Sequence>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", gap: v ? 36 : 26, color: fg, fontFamily: FONT.sans }}>
        <div style={{ fontFamily: FONT.mono, fontSize: v ? 28 : 24, letterSpacing: "0.22em", opacity: 0.7 }}>VOICE 0{n + 1}/06</div>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 320 : 330, lineHeight: 0.82, opacity: t, transform: `translateY(${(1 - t) * 50}px)` }}>{name}</div>
        <div style={{ padding: v ? "12px 30px" : "10px 28px", borderRadius: 999, background: accent, color: pillText, fontSize: v ? 32 : 28, fontWeight: 600, letterSpacing: "0.12em", textTransform: "uppercase" }}>{tag}</div>
        <Bars level={lvl(id, f - 2)} color={fg} n={v ? 22 : 34} h={v ? 120 : 100} />
        <div style={{ fontFamily: c.lang === "hi" ? FONT.hindi : FONT.sans, fontSize: v ? 46 : 42, fontWeight: 500 }}>“{c.text}”</div>
      </AbsoluteFill>
    </Punch>
  );
}

// The wall: tiles pop in on eighth notes until the screen is full of live calls; the tile whose voice is
// playing lights up; everything kicks on the beat; the last bar zooms in.
const ACTIONS = ["✓ Appointment booked", "✓ Slot rescheduled", "✓ Technician dispatched", "✓ Payment link sent", "✓ Table for 4 booked", "✓ Reminder confirmed", "↗ Handed to a human", "✓ Address fixed"];
const WHO: Record<string, [string, string]> = {
  uc_dental: ["Ava", "Dental · US"],
  uc_delivery: ["Meera", "Delivery · Hindi"],
  uc_plumbing: ["Michael", "Plumbing · US"],
  uc_payment: ["Kabir", "COD · Hindi"],
  uc_clinic: ["Emma", "Clinic · UK"],
  uc_table: ["George", "Restaurant · UK"],
};

function Wall() {
  const f = useCurrentFrame();
  const v = useV();
  const s = sec("wall");
  const cols = v ? 3 : 5;
  const rows = v ? 5 : 3;
  const calls = tl.wall.map((w) => ({ ...w, rel: fr(w.start - s.start) }));
  // 15 tiles: the six calls in fixed spots (in the order their voices play), actions and a stat in between
  type Tile = { kind: "call"; id: string; rel: number } | { kind: "action"; text: string } | { kind: "stat"; big: string; small: string };
  const CALL_SPOTS = [0, 3, 5, 8, 10, 13];
  const extras: Tile[] = [...ACTIONS.map((text) => ({ kind: "action", text }) as Tile), { kind: "stat", big: "1.1 s", small: "to answer" }];
  let e = 0;
  const tiles: Tile[] = Array.from({ length: cols * rows }, (_, i) => {
    const k = CALL_SPOTS.indexOf(i);
    return k >= 0 ? ({ kind: "call", ...calls[k] } as Tile) : extras[e++ % extras.length];
  });
  const zoomFrom = fr(s.beats - 4);
  const zoom = interpolate(f, [zoomFrom, fr(s.beats)], [1, 2.6], { ...clamp, easing: (x) => x * x * x });
  const blur = interpolate(f, [fr(s.beats) - 8, fr(s.beats)], [0, 10], clamp);
  return (
    <AbsoluteFill style={{ background: L.paper, fontFamily: FONT.sans, color: L.ink }}>
      {calls.map((c) => (
        <Sequence key={c.id} from={c.rel} layout="none">
          <Html5Audio src={staticFile(`promo2/${c.id}.wav`)} volume={0.85} />
        </Sequence>
      ))}
      <AbsoluteFill style={{ padding: v ? "150px 40px 150px" : "70px 70px", transform: `scale(${zoom})`, filter: `blur(${blur}px)` }}>
        <div style={{ display: "grid", gridTemplateColumns: `repeat(${cols}, 1fr)`, gridTemplateRows: `repeat(${rows}, 1fr)`, gap: v ? 18 : 20, width: "100%", height: "100%" }}>
          {tiles.map((t, i) => {
            const p = pop(f, 30, Math.round(i * (B / 2)));
            const base: React.CSSProperties = { borderRadius: 22, padding: v ? "20px 22px" : "22px 26px", display: "flex", flexDirection: "column", justifyContent: "space-between", overflow: "hidden", opacity: Math.min(1, p), transform: `scale(${(0.7 + 0.3 * p) * beatPulse(f + i)})`, boxShadow: "0 10px 30px rgba(47,43,39,0.08)" };
            if (t.kind === "call") {
              const c = CLIPS[t.id];
              const a = f - t.rel;
              const live = a >= 0 && a < c.duration * 30 + 4;
              const [name, what] = WHO[t.id];
              return (
                <div key={i} style={{ ...base, background: live ? L.ink : L.paper2, color: live ? L.paper : L.ink, border: `1px solid ${live ? L.ink : L.rule}` }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: v ? 22 : 20 }}>
                    <span style={{ fontWeight: 600 }}>{name}</span>
                    <span style={{ color: live ? L.peach : L.muted }}>{live ? "● LIVE" : what}</span>
                  </div>
                  <div style={{ fontFamily: c.lang === "hi" ? FONT.hindi : FONT.sans, fontSize: v ? 26 : 25, lineHeight: 1.2, opacity: a >= 0 ? 1 : 0.35 }}>“{c.text}”</div>
                  <Bars level={live ? lvl(t.id, a) : 0.05} color={live ? L.peach : L.rule} n={14} h={v ? 34 : 30} />
                </div>
              );
            }
            if (t.kind === "action") {
              const done = t.text.startsWith("✓");
              return (
                <div key={i} style={{ ...base, background: done ? L.sageSoft : "#f6ddd0", justifyContent: "center", gap: 6 }}>
                  <div style={{ fontSize: v ? 28 : 28, fontWeight: 600, color: done ? L.sage : L.peachInk }}>{t.text}</div>
                  <div style={{ fontFamily: FONT.mono, fontSize: v ? 18 : 16, color: L.muted }}>{done ? "tool call · 0.4 s" : "escalate()"}</div>
                </div>
              );
            }
            return (
              <div key={i} style={{ ...base, background: L.peach, justifyContent: "center" }}>
                <div style={{ fontFamily: FONT.display, fontSize: v ? 76 : 80, lineHeight: 1, color: L.ink }}>{t.big}</div>
                <div style={{ fontSize: v ? 22 : 22, color: L.ink }}>{t.small}</div>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}

function SwitchTitle() {
  const f = useCurrentFrame();
  const v = useV();
  return (
    <Punch bg={L.paper3}>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "column", textAlign: "center" }}>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 140 : 150, lineHeight: 1, color: L.ink, opacity: ease(f, 0, 6) }}>Same voice.</div>
        <div style={{ fontFamily: FONT.displayItalic, fontSize: v ? 140 : 150, lineHeight: 1, color: L.peachInk, opacity: ease(f, fr(1.5), 6) }}>Two languages.</div>
      </AbsoluteFill>
    </Punch>
  );
}

function SwitchVoice({ id, name }: { id: string; name: string }) {
  const f = useCurrentFrame();
  const v = useV();
  const c = CLIPS[id];
  return (
    <Punch bg={L.ink}>
      <Sequence from={2} layout="none">
        <Html5Audio src={staticFile(`promo2/${id}.wav`)} />
      </Sequence>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", gap: 30, color: L.paper, fontFamily: FONT.sans }}>
        <div style={{ display: "flex", gap: 22, fontSize: v ? 36 : 32, letterSpacing: "0.14em" }}>
          <span style={{ opacity: 0.5, textDecoration: "line-through" }}>HINDI</span>
          <span style={{ opacity: 0.5 }}>→</span>
          <span style={{ color: L.peach }}>ENGLISH</span>
        </div>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 280 : 280, lineHeight: 0.85, opacity: ease(f, 0, 6) }}>{name}</div>
        <Bars level={lvl(id, f - 2)} color={L.peach} n={v ? 22 : 34} h={v ? 120 : 100} />
        <div style={{ fontSize: v ? 48 : 46, maxWidth: v ? 920 : 1500, textAlign: "center" }}>“{c.text}”</div>
      </AbsoluteFill>
    </Punch>
  );
}

function Stat({ big, small, bg, fg }: { big: string; small: string; bg: string; fg: string }) {
  const f = useCurrentFrame();
  const v = useV();
  const p = pop(f, 30, 0);
  return (
    <AbsoluteFill style={{ background: bg, justifyContent: "center", alignItems: "center", flexDirection: "column", gap: 14, color: fg, fontFamily: FONT.sans }}>
      <div style={{ fontFamily: FONT.display, fontSize: v ? 300 : 320, lineHeight: 0.9, transform: `scale(${1.25 - 0.25 * Math.min(1, p)})` }}>{big}</div>
      <div style={{ fontSize: v ? 46 : 44, opacity: ease(f, 2, 5) }}>{small}</div>
    </AbsoluteFill>
  );
}

function CTA() {
  const f = useCurrentFrame();
  const v = useV();
  const b = pop(f, 30, fr(1.5));
  return (
    <Punch bg={L.paper}>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "column", gap: 28, color: L.ink, fontFamily: FONT.sans }}>
        <div style={{ transform: `scale(${beatPulse(f)})` }}>
          <Orb size={v ? 160 : 130} glow={0.9} />
        </div>
        <div style={{ fontFamily: FONT.display, fontSize: v ? 150 : 160, lineHeight: 0.9 }}>earshot</div>
        <div style={{ fontFamily: FONT.displayItalic, fontSize: v ? 66 : 64, color: L.peachInk, opacity: ease(f, 4, 6) }}>Hear it for yourself.</div>
        <div style={{ marginTop: 8, padding: v ? "26px 60px" : "22px 56px", borderRadius: 999, background: L.ink, color: L.paper, fontSize: v ? 40 : 36, fontWeight: 600, transform: `scale(${0.8 + 0.2 * Math.min(1, b)})`, opacity: Math.min(1, b) }}>Try it · Book a demo →</div>
      </AbsoluteFill>
    </Punch>
  );
}

// Music: loud, Cluely-style energy; dips under the solo voices, a little more under the busy wall.
function musicVolume(f: number) {
  const s = tl.sections;
  const at = (b: number) => fr(b);
  return interpolate(
    f,
    [0, 4, at(s.roll.start), at(s.roll.start) + 3, at(s.wall.start), at(s.switch.start), at(s.stats.start) - 3, at(s.stats.start), PROMO3_FRAMES - 30, PROMO3_FRAMES],
    [0, 0.95, 0.95, 0.5, 0.42, 0.5, 0.5, 1, 1, 0],
    clamp,
  );
}

export function Promo3Video() {
  const v = useV();
  const s = tl.sections;
  const stats: [string, string, string, string][] = [
    ["1.1 s", "replies, measured on live calls", L.sage, L.paper2],
    ["24/7", "never misses a call", L.ink, L.paper],
    ["6", "voices, ready today", L.peach, L.ink],
    ["EN + HI", "English and Hindi", L.paper3, L.ink],
  ];
  return (
    <AbsoluteFill style={{ background: L.paper }}>
      <Html5Audio src={staticFile("promo3/music.wav")} volume={musicVolume} />
      <At beat={s.hook.start} beats={s.hook.beats}>
        <Hook />
      </At>
      {tl.roll.map((r, i) => (
        <At key={r.id} beat={r.start} beats={r.beats}>
          <VoiceBlock id={r.id} name={r.name} tag={r.tag} n={i} />
        </At>
      ))}
      <At beat={s.wall.start} beats={s.wall.beats}>
        <Wall />
      </At>
      {tl.switch.map((x) =>
        x.kind === "title" ? (
          <At key="title" beat={x.start} beats={x.beats}>
            <SwitchTitle />
          </At>
        ) : (
          <At key={x.id} beat={x.start} beats={x.beats}>
            <SwitchVoice id={x.id as string} name={x.name as string} />
          </At>
        ),
      )}
      {stats.map(([big, small, bg, fg], i) => (
        <At key={big} beat={s.stats.start + i * 2} beats={2}>
          <Stat big={big} small={small} bg={bg} fg={fg} />
        </At>
      ))}
      <At beat={s.cta.start} beats={s.cta.beats}>
        <CTA />
      </At>
      <div style={{ position: "absolute", bottom: v ? 60 : 26, left: 0, right: 0, textAlign: "center", fontFamily: FONT.sans, fontSize: v ? 20 : 16, color: "rgba(111,103,94,0.8)" }}>
        Scripted demo · every voice generated by Earshot (Kokoro-82M, Maya 2)
      </div>
    </AbsoluteFill>
  );
}
