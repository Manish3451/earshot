// The live call, "B relaxed" (mockup 2026-12-18): two screens.
//
//   setup screen ── Start call ──► call screen ── End call ──► outcome, then "Call again" or "New call" ─► setup
//   (intro + voice status | case, customer, brain, instructions)   (progress · voice blob · big captions · control bar)
//
// All call logic lives in lib/useLiveCall.ts; this file only draws it.
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { SetupForm, useCaseSetup, VOICES } from "../components/CaseSetup";
import { HandoffBanner } from "../components/HandoffBanner";
import { callGuard, HOME_EVENT, leaveOk } from "../lib/leave";
import { useLiveCall, type Line, type Shipment, type State } from "../lib/useLiveCall";

// What the pill under the voice blob says, and which animation the blob plays (index.css, .blob).
const MODES: Record<State | "you", [string, string]> = {
  idle: ["Ready", "is-idle"],
  connecting: ["Ringing…", "is-thinking"],
  listening: ["Listening to {name}", "is-listening"],
  you: ["Hearing you…", "is-listening"],
  hearing: ["Got it", "is-thinking"],
  thinking: ["Thinking…", "is-thinking"],
  speaking: ["Speaking", "is-speaking"],
  ended: ["Call ended", "is-idle"],
};
const REASON: Record<string, string> = {
  customer_unavailable: "nobody home",
  address_unclear: "address unclear",
  cod_refused: "COD not paid",
  phone_unreachable: "phone unreachable",
};
const TONE: Record<string, string> = {
  success: "shadow-[inset_0_0_0_1.5px_var(--color-success)]",
  error: "shadow-[inset_0_0_0_1.5px_var(--color-error)]",
  accent: "shadow-[inset_0_0_0_1.5px_var(--color-accent-2)]",
};
const LANG: Record<string, string> = { hinglish: "Hinglish", hi: "Hindi", en: "English" };
const STAGES = ["VERIFY", "EXPLAIN", "DIAGNOSE", "RESOLVE", "CONFIRM", "UPDATE", "CLOSE"];
const hr = (h: number) => `${h % 12 || 12}${h < 12 ? " am" : " pm"}`;
const clock = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
const detail = (r: Shipment) =>
  r.load_id
    ? `Load ${r.load_id}${r.company ? ` · ${r.company}` : ""} · US English`
    : r.doctor
    ? `${r.doctor} · ${r.day}, ${hr(r.hour ?? 0)} · prefers ${LANG[r.language] ?? r.language}`
    : `${r.failure_reason ? `Reason: ${REASON[r.failure_reason] ?? r.failure_reason}` : "Out for delivery"} · prefers ${LANG[r.language] ?? r.language}${r.cod_amount ? ` · COD ₹${r.cod_amount.toLocaleString("en-IN")}` : ""}`;

export default function Call() {
  const c = useLiveCall();
  const setup = useCaseSetup();
  const [screen, setScreen] = useState<"setup" | "call">("setup");
  const [voiceUp, setVoiceUp] = useState<boolean | null>(null);
  const [timingsOn, setTimingsOn] = useState(false);
  const [gpu, setGpu] = useState<{ switch: boolean; auto_stop_minutes: number } | null>(null);
  const [gpuStopping, setGpuStopping] = useState(false);
  const [waking, setWaking] = useState<number | null>(null); // seconds since waking started
  const [sleeps, setSleeps] = useState(false); // the GPU is on Modal and sleeps when idle
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  const onPage = useRef(true); // false once you leave this tab: stop asking

  // On Modal the GPU sleeps between calls. Each wake request waits up to 50 s on the server; ask again until it is up.
  const wake = async () => {
    const t0 = Date.now();
    setWaking(0);
    const tick = setInterval(() => setWaking(Math.round((Date.now() - t0) / 1000)), 1000);
    try {
      while (onPage.current && Date.now() - t0 < 6 * 60_000) {
        const r = await api<{ ok: boolean }>("/api/rescue/speech?wake=true").catch(() => ({ ok: false }));
        if (r.ok) return setVoiceUp(true);
        await new Promise((done) => setTimeout(done, 3000)); // a fast "no" (service down): don't hammer it
      }
      setVoiceUp(false);
    } finally {
      clearInterval(tick);
      setWaking(null);
    }
  };

  useEffect(() => {
    onPage.current = true;
    // Hide the cold start: if the GPU sleeps (Modal), start waking it the moment this tab opens, so it warms up
    // while you fill in the setup. Costs GPU minutes even if you leave without calling.
    api<{ ok: boolean; sleeps?: boolean }>("/api/rescue/speech").then(
      (r) => {
        setSleeps(!!r.sleeps);
        setVoiceUp(r.ok);
        if (!r.ok && r.sleeps) void wake();
      },
      () => setVoiceUp(false),
    );
    api<{ switch: boolean; auto_stop_minutes: number }>("/api/gpu").then(setGpu, () => setGpu(null));
    return () => {
      onPage.current = false;
    };
  }, []);

  const live = c.state !== "idle" && c.state !== "ended";
  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [live]);

  const start = () => {
    c.call(setup.start());
    setStartedAt(Date.now());
    setNow(Date.now());
    setScreen("call");
    history.pushState({ screen: "call" }, "", location.hash); // so the browser's Back button returns to setup
  };

  // Back to the setup screen: from the "Live call" tab, the Back button, or "New call". Asks first if a call is live.
  const toSetup = () => {
    if (!leaveOk()) return false;
    c.hangUp();
    setScreen("setup");
    return true;
  };
  useEffect(() => {
    callGuard.live = live;
  }, [live]);
  useEffect(() => () => void (callGuard.live = false), []);
  useEffect(() => {
    if (screen !== "call") return;
    const home = () => toSetup();
    const back = () => {
      if (!toSetup()) history.pushState({ screen: "call" }, "", location.hash); // stayed: put the entry back
    };
    window.addEventListener(HOME_EVENT, home);
    window.addEventListener("popstate", back);
    return () => {
      window.removeEventListener(HOME_EVENT, home);
      window.removeEventListener("popstate", back);
    };
  });

  const turnOffGpu = async () => {
    if (!confirm("Turn the GPU off now? Calls stop working until someone presses Start GPU on the launcher.")) return;
    c.hangUp();
    try {
      await api("/api/gpu/stop", { method: "POST" });
      setGpuStopping(true);
    } catch (e) {
      alert((e as Error).message);
    }
  };

  const voice = (
    <span className="inline-flex items-center gap-2">
      <span className={`h-2 w-2 rounded-full ${voiceUp ? "bg-live" : waking !== null ? "dot-active bg-accent-2" : "bg-error"}`} />
      {voiceUp === null ? (
        "Checking the voice…"
      ) : voiceUp ? (
        "Voice ready"
      ) : waking !== null ? (
        <span role="status">Waking the voice… {waking} s (about a minute after a quiet spell)</span>
      ) : !sleeps ? (
        "Voice offline: start the speech service"
      ) : (
        <>
          {"Voice asleep · "}
          <button type="button" onClick={wake} className="underline decoration-rule-2 underline-offset-4 hover:text-ink">
            wake it
          </button>
        </>
      )}
    </span>
  );

  if (screen === "setup")
    return (
      <div className="flex flex-wrap overflow-hidden rounded-[24px] bg-paper shadow-[0_0_0_1px_var(--color-rule)]">
        <section aria-label="About" className="flex min-w-0 flex-[1_1_440px] flex-col justify-between gap-10 bg-paper-3 p-8 md:p-14">
          <div className="flex max-w-[470px] flex-col gap-5.5">
            <div aria-hidden="true" className="blob !h-[104px] !w-[104px] !animate-none" />
            <h1 className="text-[clamp(2.5rem,5vw,3.9rem)] leading-[1.02]">A voice agent that calls your customers.</h1>
            <p className="text-[17px] leading-relaxed text-ink-2">
              It speaks Hindi and Hinglish, checks who answered, and only promises what the system confirms. You play the customer: use headphones, the microphone stays on for the whole call.
            </p>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2 text-[13px] text-muted">
            {voice}
            <span>Hearing: Maya Transcribe</span>
            <span>Voice: {VOICES.find((v) => v.id === setup.voice)?.model ?? "Maya 2 · Nivedita"}</span>
          </div>
        </section>
        <section aria-label="Set up the call" className="flex min-w-0 flex-[1_1_440px] flex-col gap-7 p-8 md:p-14">
          <HandoffBanner job={setup.handoff.job} error={setup.handoff.error} />
          <SetupForm setup={setup} disabled={false} />
          {c.error && <p className="text-sm text-error">{c.error}</p>}
          <button
            type="button"
            onClick={start}
            disabled={waking !== null}
            className="flex min-h-14 items-center justify-center gap-2.5 rounded-[16px] bg-accent text-[17px] font-medium text-accent-ink transition-opacity disabled:cursor-not-allowed disabled:opacity-50"
          >
            <PhoneIcon />
            {waking !== null ? "Waiting for the voice…" : "Start call"}
          </button>
        </section>
      </div>
    );

  // ---- the call screen --------------------------------------------------------------------------------------
  const mode = c.youTalking && live ? "you" : c.state;
  const first = (c.shipment?.customer_name ?? setup.picked?.records.find((r) => r.ref === setup.ref)?.name ?? "the customer").split(" ")[0];
  const chat = (c.caseInfo ?? setup.picked)?.kind === "chat"; // free talk: Meera or Kabir, no record, no steps
  const persona = VOICES.find((v) => v.id === setup.voice)?.persona ?? "Meera";
  const [pill, blob] = MODES[mode];
  const at = STAGES.indexOf(c.stage);
  const info = c.caseInfo ?? setup.picked;
  const steps = (info?.steps ?? []).map(({ label, tools }) => ({
    label,
    done: tools.some((t) =>
      t === "verify" ? at > 0 || Object.keys(c.tools).length > 0 : t === "close" ? at === 6 || c.state === "ended" : !!c.tools[t],
    ),
  }));
  const active = live ? steps.findIndex((s) => !s.done) : -1;
  const o = c.dms?.outcome;
  const shown = c.lines.slice(-3);
  const lastTimed = [...c.lines].reverse().find((l) => l.who === "agent" && l.timings?.first_audio_ms !== undefined);
  const t = lastTimed?.who === "agent" ? lastTimed.timings : undefined;
  const firstSound = t?.endpoint_wait_ms ? `first sound ${((t.endpoint_wait_ms + (t.first_audio_ms ?? 0)) / 1000).toFixed(2)} s` : null;
  const seconds = startedAt ? Math.max(0, Math.round((now - startedAt) / 1000)) : 0;

  return (
    <div className="flex min-h-[calc(100vh-7.5rem)] flex-col gap-6 px-2 md:px-6">
      <header className="flex flex-wrap items-center justify-between gap-5 pt-2">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-[17px] font-medium">{chat ? `Talking with ${persona}` : (c.shipment?.customer_name ?? first)}</span>
          <span className="text-[13px] text-muted">
            {chat ? `${info?.title ?? "Free talk"} · Hindi or English · ${clock(seconds)}` : `${info?.title ?? "Call"} · ${c.shipment?.awb ?? c.shipment?.id ?? setup.ref} · ${clock(seconds)}`}
          </span>
          {c.shipment && !chat && <span className="text-[13px] text-muted">{detail(c.shipment)}</span>}
        </div>
        {steps.length > 0 && <ol aria-label="Progress" className="flex flex-wrap items-center gap-2.5 rounded-full bg-paper-3 px-4.5 py-2 text-[13px]">
          {steps.map((s, i) => (
            <li key={s.label} className="flex items-center gap-2.5">
              {i > 0 && <span aria-hidden="true" className={`h-0.5 w-6 rounded ${s.done || i === active ? "bg-accent/50" : "bg-rule-2"}`} />}
              <span className={`flex items-center gap-2 ${s.done ? "text-accent" : i === active ? "text-accent-2-ink" : "text-muted"}`}>
                <span
                  className={`h-2.5 w-2.5 rounded-full ${s.done ? "bg-accent" : i === active ? "dot-active bg-accent-2 shadow-[0_0_0_3px_rgb(227_147_107/0.3)]" : "border-[1.5px] border-rule-2"}`}
                />
                {s.label}
              </span>
            </li>
          ))}
        </ol>}
      </header>
      {c.caseInfo?.kind === "freight" && <HandoffBanner job={setup.handoff.job} confirmations={c.dms?.confirmations} />}

      <main className="mx-auto flex w-full max-w-[1280px] flex-1 flex-wrap items-center gap-x-20 gap-y-10 px-2 md:px-10">
        <div className="mx-auto flex flex-none flex-col items-center gap-6">
          <div aria-hidden="true" className={`blob ${blob}`} />
          <span role="status" className="inline-flex items-center gap-2.5 rounded-full bg-accent-soft px-4.5 py-2 text-sm text-[#2f4a3b]">
            <span className={`h-2 w-2 rounded-full ${live ? "bg-accent" : "bg-muted"}`} />
            {pill.replace("{name}", chat ? "you" : first)}
          </span>
        </div>

        <section aria-label="Conversation" aria-live="polite" className="flex min-w-0 flex-[1_1_420px] flex-col gap-6.5">
          {shown.length === 0 && !c.partial && <p className="text-xl text-muted">{c.state === "connecting" ? "Connecting the call…" : "The agent speaks first. Captions appear here."}</p>}
          {shown.map((l, i) => (
            <Said key={c.lines.length - shown.length + i} line={l} name={chat ? "You" : first} agent={chat ? persona : "Agent"} latest={!c.partial && i === shown.length - 1} timingsOn={timingsOn} />
          ))}
          {c.partial && (
            <div className="flex flex-col gap-1.5">
              <span className="text-xs text-accent-2-ink">{chat ? "You" : first} · speaking</span>
              <p className="hi text-[clamp(1.9rem,3vw,2.6rem)] leading-[1.35] text-ink">{c.partial}…</p>
            </div>
          )}
          {(o || (c.state === "ended" && !chat)) && (
            <div className={`flex flex-col gap-1 rounded-[16px] bg-paper-2 p-5 ${o ? TONE[o.tone] : ""}`}>
              <span className="text-xs text-muted">Outcome</span>
              <span className="font-display text-3xl">{o?.title ?? "Ended early"}</span>
              <span className="text-sm text-ink-2">{o?.text ?? "Nothing was settled. A follow-up call is needed."}</span>
            </div>
          )}
        </section>
      </main>

      {c.error && <p className="text-center text-sm text-error">{c.error}</p>}
      {gpuStopping && (
        <p role="status" className="text-center text-sm text-ink-2">
          The GPU is turning off (billing stops in a few seconds). You can close this tab.
        </p>
      )}

      <footer className="flex justify-center pb-6">
        <div className="flex flex-wrap items-center justify-center gap-2 rounded-[28px] bg-paper-2 p-2 shadow-[0_10px_34px_rgb(80_60_40/0.12)]">
          <span className="px-3.5 text-[13px] text-muted">
            {c.brain ? (setup.models.find((m) => m.id === c.brain)?.label ?? c.brain.split("/").pop()) : "…"}
            {firstSound && ` · ${firstSound}`}
          </span>
          <button type="button" onClick={c.toggleOffice} aria-pressed={c.office} title="A soft office background, only on your side" className={`min-h-12 rounded-full px-4 text-sm ${c.office ? "bg-paper-3 text-ink" : "text-ink-2 hover:bg-paper-3"}`}>
            Office sound{c.office ? " on" : ""}
          </button>
          <button type="button" onClick={() => setTimingsOn(!timingsOn)} aria-pressed={timingsOn} className={`min-h-12 rounded-full px-4 text-sm ${timingsOn ? "bg-paper-3 text-ink" : "text-ink-2 hover:bg-paper-3"}`}>
            Timings{timingsOn ? " on" : ""}
          </button>
          {gpu?.switch && !gpuStopping && (
            <button type="button" onClick={turnOffGpu} className="min-h-12 rounded-full px-4 text-sm text-ink-2 hover:bg-paper-3">
              Stop GPU
            </button>
          )}
          {live ? (
            <button type="button" onClick={c.hangUp} className="inline-flex min-h-12 items-center gap-2 rounded-full bg-error px-6 text-[15px] font-medium text-accent-ink">
              End call
            </button>
          ) : (
            <>
              <button type="button" onClick={toSetup} className="min-h-12 rounded-full px-5 text-[15px] text-ink-2 shadow-[inset_0_0_0_1px_var(--color-rule-2)] hover:bg-paper-3">
                New call
              </button>
              <button type="button" onClick={start} className="inline-flex min-h-12 items-center gap-2 rounded-full bg-accent px-6 text-[15px] font-medium text-accent-ink">
                <PhoneIcon />
                Call again
              </button>
            </>
          )}
        </div>
      </footer>
    </div>
  );
}

// One line of the conversation. Older lines are small and quiet; the newest one is large.
function Said({ line, name, agent, latest, timingsOn }: { line: Line; name: string; agent: string; latest: boolean; timingsOn: boolean }) {
  const who = line.who === "customer" ? name : agent;
  const size = latest ? "text-[clamp(1.5rem,2.4vw,2rem)] text-ink" : "text-xl text-muted";
  const t = line.who === "agent" ? line.timings : undefined;
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs text-muted">{who}</span>
      <p className={`hi leading-[1.55] ${size}`}>
        {line.who === "agent" && line.heard !== undefined ? (
          <>
            {line.heard}
            <span className="mx-1.5 rounded-full bg-accent-soft px-2 py-0.5 align-middle text-xs text-[#2f4a3b]">you cut in</span>
            {line.text.startsWith(line.heard) && <span className="text-muted line-through">{line.text.slice(line.heard.length)}</span>}
          </>
        ) : (
          line.text
        )}
      </p>
      {timingsOn && t?.first_audio_ms !== undefined && (
        <span className="font-mono text-xs text-accent">
          {t.endpoint_wait_ms
            ? `first sound ${((t.endpoint_wait_ms + t.first_audio_ms) / 1000).toFixed(2)} s after you stopped · hearing ${Math.round(t.stt_ms ?? 0)} ms · AI ${Math.round(t.first_sentence_ms ?? t.agent_ms)} ms`
            : `greeting · first sound ${Math.round(t.first_audio_ms)} ms`}
        </span>
      )}
    </div>
  );
}

function PhoneIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z" />
    </svg>
  );
}
