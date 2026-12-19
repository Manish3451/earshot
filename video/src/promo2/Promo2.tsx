// The fast promo (~34 s): six voices, the same voice in two languages, six use cases in quick cuts, stats, CTA.
// Every cut: a small punch-in zoom + a whoosh. Lines are scripted, voiced by Earshot's own models
// (scripts/make_promo2_audio.py: Kokoro-82M for Ava/Michael/Emma/George, Maya 2 for Meera/Kabir).
import { AbsoluteFill, Html5Audio, interpolate, Sequence, Series, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ease, pop } from "../components/motion";
import { Orb } from "../components/Orb";
import { C, FONT, FPS } from "../theme";
import data from "../promo2.json";

type Clip = { voice: string; lang: string; text: string; model: string; duration: number; level: number[] };
const CLIPS = data as Record<string, Clip>;
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const PAD = 7; // frames after each line before the next cut
const len = (id: string) => 2 + Math.ceil(CLIPS[id].duration * FPS) + PAD;

const VOICES: [string, string, string][] = [
  ["ava", "Ava", "US · English"],
  ["michael", "Michael", "US · English"],
  ["emma", "Emma", "UK · English"],
  ["george", "George", "UK · English"],
  ["meera", "Meera", "India · Hindi"],
  ["kabir", "Kabir", "India · Hindi"],
];
const SAME: [string, string][] = [
  ["meera_en", "Meera"],
  ["kabir_en", "Kabir"],
];
const CASES: [string, string, string, string?][] = [
  ["uc_dental", "Dental clinic", "Ava · US"],
  ["uc_plumbing", "Plumbing, after hours", "Michael · US"],
  ["uc_clinic", "Clinic reschedule", "Emma · UK"],
  ["uc_delivery", "Failed delivery", "Meera · Hindi", "Tomorrow 5 to 7 pm: booked!"],
  ["uc_payment", "Cash on delivery", "Kabir · Hindi", "Payment link sent."],
  ["uc_table", "Restaurant booking", "George · UK"],
];
const F = { hook: 60, title: 30, stats: 48, cta: 80 };

export const PROMO2_SCENES = [
  F.hook,
  ...VOICES.map(([id]) => len(id)),
  F.title,
  ...SAME.map(([id]) => len(id)),
  F.title,
  ...CASES.map(([id]) => len(id)),
  F.stats,
  F.cta,
];
export const PROMO2_FRAMES = PROMO2_SCENES.reduce((a, b) => a + b, 0);

const useV = () => {
  const { width, height } = useVideoConfig();
  return height > width;
};

// Background: near-black with one slow peach glow that drifts, so even still frames feel alive.
function Backdrop() {
  const f = useCurrentFrame();
  const x = 50 + Math.sin(f / 70) * 18;
  const y = 45 + Math.cos(f / 90) * 12;
  return <AbsoluteFill style={{ background: `radial-gradient(60% 55% at ${x}% ${y}%, rgba(227,147,107,0.16) 0%, rgba(12,11,10,0) 70%), ${C.bg}` }} />;
}

// Every scene enters with a punch-in (1.07 → 1) and a whoosh.
function Cut({ children, whoosh = true }: { children: React.ReactNode; whoosh?: boolean }) {
  const f = useCurrentFrame();
  const s = interpolate(f, [0, 6], [1.07, 1], clamp);
  const o = interpolate(f, [0, 3], [0, 1], clamp);
  return (
    <AbsoluteFill style={{ transform: `scale(${s})`, opacity: o }}>
      {whoosh && <Html5Audio src={staticFile("promo2/whoosh.wav")} volume={0.55} />}
      {children}
    </AbsoluteFill>
  );
}

// Audio-reactive bars: a mirrored equaliser driven by the clip's real loudness.
function Bars({ level, n = 28, h = 120 }: { level: number; n?: number; h?: number }) {
  const f = useCurrentFrame();
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 7, height: h }}>
      {Array.from({ length: n }, (_, i) => {
        const shape = Math.sin((i / (n - 1)) * Math.PI); // taller in the middle
        const wobble = 0.55 + 0.45 * Math.sin(f / 2.3 + i * 1.7);
        const v = Math.max(0.06, level * shape * wobble);
        return <div key={i} style={{ width: 8, height: h * v, borderRadius: 4, background: i % 2 ? C.peach : C.peachLight, opacity: 0.55 + 0.45 * v }} />;
      })}
    </div>
  );
}

const levelAt = (id: string, f: number) => {
  const l = CLIPS[id].level;
  const k = f - 2;
  return k >= 0 && k < l.length ? l[k] : 0;
};

function Line({ id }: { id: string }) {
  return (
    <Sequence from={2} layout="none">
      <Html5Audio src={staticFile(`promo2/${id}.wav`)} />
    </Sequence>
  );
}

function Hook() {
  const f = useCurrentFrame();
  const v = useV();
  const words = ["Meet", "your new", "receptionist."];
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div style={{ display: "flex", flexDirection: v ? "column" : "row", gap: v ? 0 : 28, alignItems: "center", fontFamily: FONT.display, fontSize: v ? 150 : 150, lineHeight: 1.02, color: C.text }}>
        {words.map((w, i) => {
          const t = ease(f, i * 12, 8);
          return (
            <span key={w} style={{ opacity: t, transform: `translateY(${(1 - t) * 50}px)`, filter: `blur(${(1 - t) * 8}px)`, fontFamily: i === 2 ? FONT.displayItalic : FONT.display, color: i === 2 ? C.peach : C.text }}>
              {w}
            </span>
          );
        })}
      </div>
    </AbsoluteFill>
  );
}

function VoiceCard({ id, name, tag, n }: { id: string; name: string; tag: string; n: number }) {
  const f = useCurrentFrame();
  const v = useV();
  const c = CLIPS[id];
  const t = ease(f, 0, 7);
  const hindi = c.lang === "hi";
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", gap: v ? 40 : 30, fontFamily: FONT.sans, color: C.text }}>
      <Line id={id} />
      <div style={{ fontFamily: FONT.mono, fontSize: v ? 28 : 24, color: C.muted, letterSpacing: "0.2em" }}>VOICE 0{n + 1}/06</div>
      <div style={{ fontFamily: FONT.display, fontSize: v ? 300 : 300, lineHeight: 0.85, transform: `translateY(${(1 - t) * 40}px)`, opacity: t }}>{name}</div>
      <div style={{ padding: v ? "12px 28px" : "10px 26px", borderRadius: 999, border: `1px solid ${hindi ? C.peach : C.line}`, color: hindi ? C.peach : C.text, fontSize: v ? 34 : 30, letterSpacing: "0.12em", textTransform: "uppercase" }}>{tag}</div>
      <Bars level={levelAt(id, f)} n={v ? 22 : 34} h={v ? 130 : 110} />
      <div style={{ fontFamily: hindi ? FONT.hindi : FONT.sans, fontSize: v ? 44 : 40, color: C.text, opacity: ease(f, 3, 6) }}>“{c.text}”</div>
    </AbsoluteFill>
  );
}

function Title({ a, b }: { a: string; b: string }) {
  const f = useCurrentFrame();
  const v = useV();
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", textAlign: "center", padding: "0 60px" }}>
      <div style={{ fontFamily: FONT.display, fontSize: v ? 120 : 130, lineHeight: 1.05, color: C.text, opacity: ease(f, 0, 6), transform: `scale(${0.94 + 0.06 * ease(f, 0, 10)})` }}>
        {a} <span style={{ fontFamily: FONT.displayItalic, color: C.peach }}>{b}</span>
      </div>
    </AbsoluteFill>
  );
}

function SameVoice({ id, name }: { id: string; name: string }) {
  const f = useCurrentFrame();
  const v = useV();
  const c = CLIPS[id];
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", gap: 34, fontFamily: FONT.sans, color: C.text }}>
      <Line id={id} />
      <div style={{ display: "flex", alignItems: "center", gap: 24, fontSize: v ? 38 : 34, letterSpacing: "0.12em" }}>
        <span style={{ color: C.muted, textDecoration: "line-through" }}>HINDI</span>
        <span style={{ color: C.muted }}>→</span>
        <span style={{ color: C.sage }}>ENGLISH</span>
      </div>
      <div style={{ fontFamily: FONT.display, fontSize: v ? 260 : 260, lineHeight: 0.85, opacity: ease(f, 0, 7) }}>{name}</div>
      <Bars level={levelAt(id, f)} n={v ? 22 : 34} h={v ? 130 : 110} />
      <div style={{ fontSize: v ? 48 : 44, maxWidth: v ? 900 : 1500, textAlign: "center" }}>“{c.text}”</div>
    </AbsoluteFill>
  );
}

function UseCase({ id, title, voice, en, n }: { id: string; title: string; voice: string; en?: string; n: number }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const v = useV();
  const c = CLIPS[id];
  const hindi = c.lang === "hi";
  const check = pop(f, fps, Math.round(c.duration * fps * 0.7));
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: v ? "center" : "flex-start", padding: v ? "0 70px" : "0 170px", gap: 30, fontFamily: FONT.sans, color: C.text }}>
      <Line id={id} />
      <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
        <span style={{ fontFamily: FONT.mono, fontSize: v ? 28 : 24, color: C.muted }}>0{n + 1}</span>
        <span style={{ padding: "8px 20px", borderRadius: 999, background: hindi ? "rgba(227,147,107,0.15)" : "rgba(245,240,232,0.08)", color: hindi ? C.peach : C.text, fontSize: v ? 28 : 24 }}>{voice}</span>
      </div>
      <div style={{ fontFamily: FONT.display, fontSize: v ? 130 : 140, lineHeight: 0.95, textAlign: v ? "center" : "left", opacity: ease(f, 0, 6) }}>{title}</div>
      <div style={{ display: "flex", alignItems: "center", gap: 26, flexDirection: v ? "column" : "row" }}>
        <Orb size={v ? 90 : 80} level={levelAt(id, f)} breathe={false} />
        <div style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: v ? "center" : "flex-start" }}>
          <div style={{ fontFamily: hindi ? FONT.hindi : FONT.sans, fontSize: v ? 50 : 50, textAlign: v ? "center" : "left" }}>“{c.text}”</div>
          {en && <div style={{ fontSize: v ? 30 : 28, color: C.muted }}>{en}</div>}
        </div>
        <div style={{ width: 56, height: 56, borderRadius: 28, background: C.sage, color: C.bg, display: "grid", placeItems: "center", fontSize: 30, fontWeight: 700, transform: `scale(${check})` }}>✓</div>
      </div>
    </AbsoluteFill>
  );
}

function Stats() {
  const f = useCurrentFrame();
  const v = useV();
  const items: [string, string, string][] = [
    ["1.1 s", "replies (measured)", C.sage],
    ["24/7", "never misses a call", C.text],
    ["EN + HI", "six voices", C.peach],
  ];
  const k = Math.min(items.length - 1, Math.floor(f / 16));
  const [big, small, color] = items[k];
  const t = ease(f - k * 16, 0, 5);
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", gap: 18, fontFamily: FONT.sans }}>
      {[16, 32].map((at) => (
        <Sequence key={at} from={at} layout="none">
          <Html5Audio src={staticFile("promo2/whoosh.wav")} volume={0.4} />
        </Sequence>
      ))}
      <div style={{ fontFamily: FONT.display, fontSize: v ? 260 : 280, lineHeight: 0.9, color, transform: `scale(${1.15 - 0.15 * t})`, opacity: t }}>{big}</div>
      <div style={{ fontSize: v ? 44 : 42, color: C.muted, opacity: t }}>{small}</div>
    </AbsoluteFill>
  );
}

function CTA() {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const v = useV();
  const b = pop(f, fps, 18);
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", gap: 30, fontFamily: FONT.sans, color: C.text }}>
      <Orb size={v ? 150 : 120} glow={1.6} />
      <div style={{ fontFamily: FONT.display, fontSize: v ? 140 : 150, lineHeight: 0.9, opacity: ease(f, 2, 8) }}>earshot</div>
      <div style={{ fontFamily: FONT.displayItalic, fontSize: v ? 64 : 64, color: C.peach, opacity: ease(f, 8, 8) }}>Hear it for yourself.</div>
      <div style={{ marginTop: 10, padding: v ? "26px 60px" : "22px 56px", borderRadius: 999, background: C.text, color: C.bg, fontSize: v ? 40 : 36, fontWeight: 600, transform: `scale(${0.8 + 0.2 * b})`, opacity: Math.min(1, b) }}>Try it · Book a demo →</div>
    </AbsoluteFill>
  );
}

// Music: loud and present, dipping only a little under each voice line.
const VOICE_START = F.hook;
const VOICE_END = PROMO2_FRAMES - F.stats - F.cta;
const music = (fr: number) =>
  interpolate(fr, [0, 6, VOICE_START, VOICE_START + 4, VOICE_END - 4, VOICE_END, PROMO2_FRAMES - 25, PROMO2_FRAMES], [0, 0.75, 0.75, 0.42, 0.42, 0.8, 0.8, 0], clamp);

export function Promo2Video() {
  const v = useV();
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      <Backdrop />
      <Html5Audio src={staticFile("promo2/music.wav")} volume={music} />
      <Series>
        <Series.Sequence durationInFrames={F.hook}>
          <Cut whoosh={false}>
            <Hook />
          </Cut>
        </Series.Sequence>
        {VOICES.map(([id, name, tag], i) => (
          <Series.Sequence key={id} durationInFrames={len(id)}>
            <Cut>
              <VoiceCard id={id} name={name} tag={tag} n={i} />
            </Cut>
          </Series.Sequence>
        ))}
        <Series.Sequence durationInFrames={F.title}>
          <Cut>
            <Title a="Same voice." b="Two languages." />
          </Cut>
        </Series.Sequence>
        {SAME.map(([id, name]) => (
          <Series.Sequence key={id} durationInFrames={len(id)}>
            <Cut>
              <SameVoice id={id} name={name} />
            </Cut>
          </Series.Sequence>
        ))}
        <Series.Sequence durationInFrames={F.title}>
          <Cut>
            <Title a="One agent." b="Every call." />
          </Cut>
        </Series.Sequence>
        {CASES.map(([id, title, voice, en], i) => (
          <Series.Sequence key={id} durationInFrames={len(id)}>
            <Cut>
              <UseCase id={id} title={title} voice={voice} en={en} n={i} />
            </Cut>
          </Series.Sequence>
        ))}
        <Series.Sequence durationInFrames={F.stats}>
          <Cut>
            <Stats />
          </Cut>
        </Series.Sequence>
        <Series.Sequence durationInFrames={F.cta}>
          <Cut>
            <CTA />
          </Cut>
        </Series.Sequence>
      </Series>
      <div style={{ position: "absolute", bottom: v ? 70 : 34, left: 0, right: 0, textAlign: "center", fontFamily: FONT.sans, fontSize: v ? 22 : 18, color: "rgba(143,135,124,0.75)" }}>
        Scripted demo · every voice generated by Earshot (Kokoro-82M, Maya 2)
      </div>
    </AbsoluteFill>
  );
}
