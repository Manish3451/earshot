// The live call (2026-12 redesign, light/dark): two screens.
//
//   setup screen ── Start call ──► call screen ── End call ──► outcome, then "Call again" or "New call" ─► setup
//   (case, customer, brain, voice, instructions | this call + Start)   (live words with the waveform | steps, this call)
//
// All call logic lives in lib/useLiveCall.ts; this file only draws it.
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { SetupForm, useCaseSetup, VOICES } from "../components/CaseSetup";
import { HandoffBanner } from "../components/HandoffBanner";
import { callGuard, HOME_EVENT, leaveOk } from "../lib/leave";
import { useLiveCall, type Line, type Shipment, type State } from "../lib/useLiveCall";
import { LiveMark, Wave } from "../components/Wave";

// What the status line above the live words says while the call runs.
const MODES: Record<State | "you", string> = {
  idle: "Ready",
  connecting: "Ringing…",
  listening: "Listening to {name}",
  you: "Hearing you…",
  hearing: "Got it",
  thinking: "Thinking…",
  speaking: "Speaking",
  ended: "Call ended",
};
const REASON: Record<string, string> = {
  customer_unavailable: "nobody home",
  address_unclear: "address unclear",
  cod_refused: "COD not paid",
  phone_unreachable: "phone unreachable",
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

  const bottom = useRefBottom(c.lines.length, c.partial); // a hook: must run on both screens, before the early return

  const voice =
    voiceUp === null ? (
      <LiveMark state="off">Checking the voice…</LiveMark>
    ) : voiceUp ? (
      <LiveMark state="still">Voice ready</LiveMark>
    ) : waking !== null ? (
      <LiveMark state="live">
        <span role="status">Waking the voice… {waking} s</span>
      </LiveMark>
    ) : !sleeps ? (
      <LiveMark state="error">Voice offline: start the speech service</LiveMark>
    ) : (
      <LiveMark state="off">
        Voice asleep ·{" "}
        <button type="button" onClick={wake} className="link">
          Wake it
        </button>
      </LiveMark>
    );

  if (screen === "setup")
    return (
      <div className="flex flex-col gap-10">
        <header className="flex flex-wrap items-end justify-between gap-6">
          <div className="max-w-[62ch]">
            <h1>Start a call</h1>
            <p className="mt-1 text-muted">
              The agent checks who answered and only promises what the system confirms. You play the customer: use headphones, the microphone stays on for the whole call.
            </p>
          </div>
          {voice}
        </header>
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
          <section aria-label="Set up the call" className="well flex min-w-0 flex-col gap-8 p-5 md:p-7">
            <HandoffBanner job={setup.handoff.job} error={setup.handoff.error} />
            <SetupForm setup={setup} disabled={false} />
          </section>
          <aside className="well flex min-w-0 flex-col gap-5 p-5 md:p-6 lg:sticky lg:top-[84px]">
            <h2>This call</h2>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2.5">
              <dt className="text-muted">Hearing</dt>
              <dd className="text-right">Maya Transcribe</dd>
              <dt className="text-muted">Voice</dt>
              <dd className="text-right">{VOICES.find((v) => v.id === setup.voice)?.model ?? "Maya 2 · Nivedita"}</dd>
              <dt className="text-muted">Brain</dt>
              <dd className="truncate text-right">{setup.models.find((m) => m.id === setup.model)?.label ?? setup.model}</dd>
            </dl>
            {c.error && <p className="text-error">{c.error}</p>}
            <button type="button" onClick={start} disabled={waking !== null} className="btn btn--primary min-h-12 w-full">
              <PhoneIcon />
              {waking !== null ? "Waiting for the voice…" : "Start call"}
            </button>
            {waking !== null && <p className="text-[13px] text-muted">About a minute after a quiet spell.</p>}
          </aside>
        </div>
      </div>
    );

  // ---- the call screen --------------------------------------------------------------------------------------
  const mode = c.youTalking && live ? "you" : c.state;
  const first = (c.shipment?.customer_name ?? setup.picked?.records.find((r) => r.ref === setup.ref)?.name ?? "the customer").split(" ")[0];
  const chat = (c.caseInfo ?? setup.picked)?.kind === "chat"; // free talk: Meera or Kabir, no record, no steps
  const persona = VOICES.find((v) => v.id === setup.voice)?.persona ?? "Meera";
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
  const lastTimed = [...c.lines].reverse().find((l) => l.who === "agent" && l.timings?.first_audio_ms !== undefined);
  const t = lastTimed?.who === "agent" ? lastTimed.timings : undefined;
  const firstSound = t?.endpoint_wait_ms ? `${((t.endpoint_wait_ms + (t.first_audio_ms ?? 0)) / 1000).toFixed(2)} s` : null;
  const seconds = startedAt ? Math.max(0, Math.round((now - startedAt) / 1000)) : 0;
  const rawBrain = c.brain ? (setup.models.find((m) => m.id === c.brain)?.label ?? c.brain.split("/").pop() ?? c.brain) : "…";
  const brainLabel = rawBrain.charAt(0).toUpperCase() + rawBrain.slice(1); // "keyword (no AI)" ─► "Keyword (no AI)"

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-wrap items-end justify-between gap-6">
        <div className="min-w-0">
          <h1>{chat ? `Talking with ${persona}` : (c.shipment?.customer_name ?? first)}</h1>
          <p className="mt-1 text-muted">
            {chat ? `${info?.title ?? "Free talk"} · Hindi or English` : `${info?.title ?? "Call"} · ${c.shipment?.awb ?? c.shipment?.id ?? setup.ref}`}
            {c.shipment && !chat && <span className="block">{detail(c.shipment)}</span>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {live ? (
            <button type="button" onClick={c.hangUp} className="btn btn--secondary">
              End call
            </button>
          ) : (
            <>
              <button type="button" onClick={toSetup} className="btn btn--secondary">
                New call
              </button>
              <button type="button" onClick={start} className="btn btn--primary">
                <PhoneIcon />
                Call again
              </button>
            </>
          )}
        </div>
      </header>
      {c.caseInfo?.kind === "freight" && <HandoffBanner job={setup.handoff.job} confirmations={c.dms?.confirmations} />}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <section aria-label="Conversation" className="well min-w-0 p-5 md:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2>Live words</h2>
            <LiveMark state={live ? "live" : "off"}>
              <span role="status">
                {MODES[mode].replace("{name}", chat ? "you" : first)} · {clock(seconds)}
              </span>
            </LiveMark>
          </div>
          <Wave kind="long" quiet={!live} className="mt-4 mb-2 max-sm:hidden" />
          <Wave kind="short" quiet={!live} className="mt-4 mb-2 w-full sm:hidden" />
          <ol aria-live="polite" className="flex flex-col gap-4 py-4">
            {c.lines.length === 0 && !c.partial && (
              <li className="text-muted">{c.state === "connecting" ? "Connecting the call…" : "The agent speaks first. Its words appear here."}</li>
            )}
            {c.lines.map((l, i) => (
              <Said key={i} line={l} name={chat ? "You" : first} agent={chat ? persona : "Agent"} timingsOn={timingsOn} />
            ))}
            {c.partial && (
              <li className="grid grid-cols-[72px_minmax(0,1fr)] gap-4 max-sm:grid-cols-[56px_minmax(0,1fr)] max-sm:gap-3">
                <span className="text-muted">{chat ? "You" : first}</span>
                <span className="hi caret text-ink-2">{c.partial}</span>
              </li>
            )}
            <li ref={bottom} aria-hidden="true" />
          </ol>
          {(o || (c.state === "ended" && !chat)) && (
            <div className="border-t border-rule pt-5">
              <span className="text-[13px] text-muted">Outcome</span>
              <p className={`mt-1 text-xl font-medium tracking-[-0.022em] ${o?.tone === "error" ? "text-error" : ""}`}>{o?.title ?? "Ended early"}</p>
              <p className="mt-1 text-muted">{o?.text ?? "Nothing was settled. A follow-up call is needed."}</p>
            </div>
          )}
          {c.error && <p className="mt-4 text-error">{c.error}</p>}
        </section>

        <div className="flex min-w-0 flex-col gap-6">
          {steps.length > 0 && (
            <section className="well p-5 md:p-6">
              <h2 className="mb-2">Steps</h2>
              <ol aria-label="Progress">
                {steps.map((s, i) => (
                  <li key={s.label} className={`flex items-start gap-3 border-b border-rule py-2.5 last:border-b-0 ${s.done || i === active ? "text-ink" : "text-muted"}`}>
                    <span
                      aria-hidden="true"
                      className={`mt-[9px] h-[7px] w-[7px] flex-none rounded-full border ${s.done ? "border-ink bg-ink" : i === active ? "border-accent bg-accent" : "border-muted"}`}
                    />
                    {s.label}
                    {i === active && <span className="sr-only"> (now)</span>}
                  </li>
                ))}
              </ol>
            </section>
          )}
          <section className="well p-5 md:p-6">
            <h2 className="mb-3">This call</h2>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2.5">
              <dt className="text-muted">Brain</dt>
              <dd className="truncate text-right">{brainLabel}</dd>
              <dt className="text-muted">First sound</dt>
              <dd className="text-right">{firstSound ?? "-"}</dd>
              <dt className="text-muted">Length</dt>
              <dd className="text-right">{clock(seconds)}</dd>
            </dl>
            <div className="mt-5 flex flex-wrap gap-2 border-t border-rule pt-5">
              <button type="button" onClick={c.toggleOffice} aria-pressed={c.office} title="A soft office background, only on your side" className="btn btn--quiet">
                Office sound {c.office ? "on" : "off"}
              </button>
              <button type="button" onClick={() => setTimingsOn(!timingsOn)} aria-pressed={timingsOn} className="btn btn--quiet">
                Timings {timingsOn ? "on" : "off"}
              </button>
              {gpu?.switch && !gpuStopping && (
                <button type="button" onClick={turnOffGpu} className="btn btn--quiet">
                  Stop GPU
                </button>
              )}
            </div>
            {gpuStopping && (
              <p role="status" className="mt-4 text-muted">
                The GPU is turning off (billing stops in a few seconds). You can close this tab.
              </p>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

// Keeps the newest words in view as the conversation grows (only if you were already near the bottom).
function useRefBottom(n: number, partial: string) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || n === 0) return;
    const r = el.getBoundingClientRect();
    if (r.top < window.innerHeight + 240) el.scrollIntoView({ block: "nearest" });
  }, [n, partial]);
  return ref;
}

// One line of the conversation: who on the left, what they said on the right.
function Said({ line, name, agent, timingsOn }: { line: Line; name: string; agent: string; timingsOn: boolean }) {
  const who = line.who === "customer" ? name : agent;
  const t = line.who === "agent" ? line.timings : undefined;
  return (
    <li className="flex flex-col gap-2">
      <div className="grid grid-cols-[72px_minmax(0,1fr)] gap-4 max-sm:grid-cols-[56px_minmax(0,1fr)] max-sm:gap-3">
        <span className="text-muted">{who}</span>
        <span className="hi">
          {line.who === "agent" && line.heard !== undefined ? (
            <>
              {line.heard}
              {line.text.startsWith(line.heard) && <span className="text-muted line-through decoration-rule-2">{line.text.slice(line.heard.length)}</span>}
            </>
          ) : (
            line.text
          )}
          {timingsOn && t?.first_audio_ms !== undefined && (
            <span className="readout block">
              {t.endpoint_wait_ms
                ? `First sound ${((t.endpoint_wait_ms + t.first_audio_ms) / 1000).toFixed(2)} s after you stopped · hearing ${Math.round(t.stt_ms ?? 0)} ms · AI ${Math.round(t.first_sentence_ms ?? t.agent_ms)} ms`
                : `Greeting · first sound ${Math.round(t.first_audio_ms)} ms`}
            </span>
          )}
        </span>
      </div>
      {line.who === "agent" && line.heard !== undefined && (
        <p className="pl-[88px] text-muted max-sm:pl-[68px]">You cut in. The agent stopped and kept only what was heard.</p>
      )}
    </li>
  );
}

function PhoneIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z" />
    </svg>
  );
}
