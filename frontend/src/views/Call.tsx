// The live call, laid out like the mockup: the orb + captions on the left, the shipment and what the agent did
// on the right. All call logic lives in lib/useLiveCall.ts; this file only draws it.
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { SetupBar, useCaseSetup } from "../components/CaseSetup";
import { useLiveCall, type Line, type Shipment, type State } from "../lib/useLiveCall";

const MODES: Record<State | "you", [string, string, string]> = {
  idle: ["Agent", "Ready to call", "Pick a case and a record, then start. Use headphones: the microphone stays on for the whole call."],
  connecting: ["Calling", "Ringing…", "Opening the line and the microphone"],
  listening: ["Your turn", "Listening…", "Talk like on a phone call. The agent answers when you pause."],
  you: ["Your turn", "Hearing you…", "Keep going: the agent waits until you finish."],
  hearing: ["Agent", "Got it", "Turning your words into text"],
  thinking: ["Agent", "Thinking…", "Checking the order and the booking tools"],
  speaking: ["Agent", "Speaking", "Interrupt any time: the agent stops and listens."],
  ended: ["Call", "Call ended", "The result is saved: see Past calls."],
};
const ORB: Record<string, string> = { you: "is-listening", listening: "is-listening", thinking: "is-thinking", hearing: "is-thinking", speaking: "is-speaking", connecting: "is-connecting" };
const REASON: Record<string, string> = {
  customer_unavailable: "nobody home",
  address_unclear: "address unclear",
  cod_refused: "COD not paid",
  phone_unreachable: "phone unreachable",
};
const TONE: Record<string, string> = { success: "border-success/55 bg-success/10", error: "border-error/55 bg-error/10", accent: "border-accent/55 bg-accent/10" };
const LANG: Record<string, string> = { hinglish: "Hinglish", hi: "Hindi", en: "English" };
const STAGES = ["VERIFY", "EXPLAIN", "DIAGNOSE", "RESOLVE", "CONFIRM", "UPDATE", "CLOSE"];
const hr = (h: number) => `${h % 12 || 12}${h < 12 ? " am" : " pm"}`;
const detail = (r: Shipment) =>
  r.doctor
    ? `${r.doctor} · ${r.day}, ${hr(r.hour ?? 0)} · Prefers ${LANG[r.language] ?? r.language}`
    : `${r.failure_reason ? `Reason: ${REASON[r.failure_reason] ?? r.failure_reason}` : "Out for delivery"} · Prefers ${LANG[r.language] ?? r.language}${r.cod_amount ? ` · COD ₹${r.cod_amount.toLocaleString("en-IN")}` : ""}`;

export default function Call() {
  const c = useLiveCall();
  const setup = useCaseSetup();
  const { picked, ref: awb } = setup;
  const [voiceUp, setVoiceUp] = useState<boolean | null>(null);
  const [timingsOn, setTimingsOn] = useState(false);
  const [gpu, setGpu] = useState<{ switch: boolean; auto_stop_minutes: number } | null>(null);
  const [gpuStopping, setGpuStopping] = useState(false);
  const [waking, setWaking] = useState<number | null>(null); // seconds since waking started
  const [sleeps, setSleeps] = useState(false); // the GPU is on Modal and sleeps when idle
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
    // while you pick a case and read the record. Costs GPU minutes even if you leave without calling.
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

  const live = c.state !== "idle" && c.state !== "ended";
  const mode = c.youTalking && live ? "you" : c.state;
  const [kicker, label, hint] = MODES[mode];
  const at = STAGES.indexOf(c.stage);
  const info = c.caseInfo ?? picked;
  const steps = (info?.steps ?? []).map(({ label, tools }) => ({
    label,
    tool: tools[0],
    done: tools.some((t) =>
      t === "verify" ? at > 0 || Object.keys(c.tools).length > 0 : t === "close" ? at === 6 || c.state === "ended" : !!c.tools[t],
    ),
  }));
  const active = live && (c.state === "thinking" || c.state === "speaking") ? steps.findIndex((s) => !s.done) : -1;
  const o = c.dms?.outcome;
  const outcome = o
    ? [o.title, o.text, TONE[o.tone]]
    : c.state === "ended"
      ? ["Ended early", "Nothing was settled. A follow-up call is needed.", "border-rule-2 bg-paper-2"]
      : ["In progress", "The outcome appears here when the call has one.", "border-rule bg-paper-2"];
  const shown = c.lines.slice(-6);

  return (
    <div className="flex flex-col gap-6">
      <section aria-label="Set up the call" className="rounded-[14px] border border-rule bg-paper-2 p-5.5">
        <SetupBar setup={setup} disabled={live} />
      </section>
    <div className="flex flex-wrap items-start gap-6">
      <section aria-label="Call" className="flex min-w-0 flex-[999_1_560px] flex-col gap-5 rounded-[14px] border border-rule bg-paper-2 p-7">
        <div className="flex flex-wrap items-center gap-7">
          <div className={`orb ${ORB[mode] ?? ""}`} aria-hidden="true">
            <div className="ring" />
            <div className="ring2" />
            <div className="core" />
          </div>
          <div className="flex min-w-[220px] flex-[1_1_220px] flex-col gap-2.5">
            <div className="text-[13px] uppercase tracking-[0.08em] text-muted">{kicker}</div>
            <div role="status" className="font-display text-[44px] leading-[1.05]">
              {label}
            </div>
            <div className="text-[15px] leading-normal text-ink-2">{hint}</div>
          </div>
        </div>

        <div aria-live="polite" className="flex min-h-[300px] flex-col justify-end gap-3 rounded-[10px] border border-rule bg-paper p-4">
          {shown.length === 0 && !c.partial && (
            <p className="m-auto max-w-[380px] text-center text-[15px] leading-relaxed text-muted">
              Press <strong className="text-ink">Start call</strong>: the agent calls about the missed delivery and you play the customer. Live captions appear here.
            </p>
          )}
          {shown.map((l, i) => (
            <Bubble key={c.lines.length - shown.length + i} line={l} name={c.shipment?.customer_name.split(" ")[0] ?? "You"} timingsOn={timingsOn} />
          ))}
          {c.partial && (
            <div className="max-w-[82%] self-end text-right">
              <div className="mb-1 text-xs text-muted">{c.shipment?.customer_name.split(" ")[0] ?? "You"} · live</div>
              <div className="hi inline-block rounded-[12px_12px_4px_12px] border border-dashed border-accent/40 px-3.5 py-2.5 text-left text-[17px] leading-[1.55] text-ink-2">{c.partial}</div>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3.5">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => (live ? c.hangUp() : c.call(setup.start()))}
              className={`inline-flex min-h-12 items-center gap-2.5 rounded-full px-5.5 text-base font-semibold text-accent-ink ${live ? "bg-error" : "bg-accent"}`}
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z" />
              </svg>
              {live ? "Hang up" : c.state === "ended" ? "Call again" : "Start call"}
            </button>
            <span className="inline-flex items-center gap-1.5 text-[13px] text-muted">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                <rect x="9" y="2" width="6" height="12" rx="3" />
                <path d="M5 10a7 7 0 0 0 14 0M12 19v3" />
              </svg>
              Speak any time to interrupt
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={c.toggleOffice} aria-pressed={c.office} title="A soft office background, only on your side" className="min-h-11 rounded-lg border border-rule-2 px-3.5 text-sm text-ink-2">
              {c.office ? "Office sound on" : "Office sound"}
            </button>
            <button type="button" onClick={() => setTimingsOn(!timingsOn)} aria-pressed={timingsOn} className="min-h-11 rounded-lg border border-rule-2 px-3.5 text-sm text-ink-2">
              {timingsOn ? "Timings on" : "Timings"}
            </button>
          </div>
        </div>
        {c.error && <p className="text-sm text-error">{c.error}</p>}
        <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
          <span className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-rule px-3">
            <span className={`inline-block h-2 w-2 rounded-full ${voiceUp ? "bg-live" : "bg-error"}`} />
            {voiceUp === null ? "checking the voice…" : voiceUp ? "voice ready" : waking !== null ? (
              <span role="status">waking the voice… {waking} s</span>
            ) : !sleeps ? (
              "voice offline"
            ) : (
              <>
                {"voice asleep · "}
                <button type="button" onClick={wake} className="underline decoration-rule-2 underline-offset-4 hover:text-ink">
                  wake it
                </button>
              </>
            )}
          </span>
          {c.brain && <span className="inline-flex min-h-8 items-center rounded-full border border-rule px-3">model: {c.brain.split("/").pop()}</span>}
          {waking !== null && <span>after a quiet spell the GPU takes a minute or two</span>}
          {gpu?.switch && !gpuStopping && (
            <span className="inline-flex min-h-8 items-center gap-1 rounded-full border border-rule px-3">
              {`GPU stops after ${gpu.auto_stop_minutes} idle min · `}
              <button type="button" onClick={turnOffGpu} className="underline decoration-rule-2 underline-offset-4 hover:text-ink">
                stop now
              </button>
            </span>
          )}
        </div>
        {gpuStopping && (
          <p role="status" className="rounded-lg border border-rule-2 bg-paper p-3 text-sm text-ink-2">
            The GPU is turning off (billing stops in a few seconds). You can close this tab; start it again from the launcher.
          </p>
        )}
      </section>

      <aside aria-label="Record" className="flex min-w-0 flex-[1_1_340px] flex-col gap-4">
        <div className="flex flex-col gap-3.5 rounded-[14px] border border-rule bg-paper-2 p-5.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-[13px] text-muted">{c.shipment?.awb ?? c.shipment?.id ?? awb}</span>
            <span className="rounded-full bg-accent/15 px-2.5 py-1 text-xs text-accent">{info?.title ?? "Failed delivery"}</span>
          </div>
          <div>
            <div className="text-[22px] font-medium">{c.shipment?.customer_name ?? picked?.records.find((r) => r.ref === awb)?.name ?? "—"}</div>
            <div className="mt-1 text-sm leading-normal text-ink-2">
              {c.shipment ? detail(c.shipment) : (picked?.blurb ?? "Start the call to load the record.")}
            </div>
          </div>
        </div>

        <div className="flex flex-col gap-1 rounded-[14px] border border-rule bg-paper-2 p-5.5">
          <h2 className="mb-2.5 text-[13px] font-medium uppercase tracking-[0.08em] text-muted">What the agent did</h2>
          <ol className="flex flex-col">
            {steps.map((s, i) => (
              <li key={s.label} className="flex min-h-11 items-center gap-3 border-b border-rule last:border-0">
                {s.done ? (
                  <span className="inline-flex h-6 w-6 flex-none items-center justify-center rounded-full bg-success text-accent-ink">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M5 12.5l4.5 4.5L19 7.5" />
                    </svg>
                  </span>
                ) : (
                  <span className={`h-6 w-6 flex-none rounded-full ${i === active ? "dot-active border-2 border-accent" : "border-[1.5px] border-rule-2"}`} />
                )}
                <span className={`text-[15px] ${s.done ? "text-ink" : i === active ? "text-accent" : "text-muted"}`}>{s.label}</span>
                <span className="ml-auto font-mono text-xs text-muted">{s.tool}</span>
              </li>
            ))}
          </ol>
        </div>

        <div className={`rounded-[14px] border p-5.5 ${outcome[2]}`}>
          <div className="text-[13px] uppercase tracking-[0.08em] text-muted">Outcome</div>
          <div className="mt-1.5 font-display text-[34px]">{outcome[0]}</div>
          <div className="mt-1 text-sm leading-normal text-ink-2">{outcome[1]}</div>
        </div>
      </aside>
    </div>
    </div>
  );
}

function Bubble({ line, name, timingsOn }: { line: Line; name: string; timingsOn: boolean }) {
  if (line.who === "customer")
    return (
      <div className="max-w-[82%] self-end text-right">
        <div className="mb-1 text-xs text-muted">{name}</div>
        <div className="hi inline-block rounded-[12px_12px_4px_12px] border border-accent/35 bg-accent/15 px-3.5 py-2.5 text-left text-[17px] leading-[1.55]">{line.text}</div>
      </div>
    );
  const t = line.timings;
  return (
    <div className="max-w-[82%] self-start">
      <div className="mb-1 text-xs text-muted">Agent</div>
      <div className="hi inline-block rounded-[12px_12px_12px_4px] bg-paper-3 px-3.5 py-2.5 text-[17px] leading-[1.55]">
        {line.heard === undefined ? (
          line.text
        ) : (
          <>
            {line.heard}
            <span className="mx-1 rounded bg-accent px-1 text-xs text-accent-ink">✂ you cut in</span>
            {line.text.startsWith(line.heard) && <span className="text-muted line-through">{line.text.slice(line.heard.length)}</span>}
          </>
        )}
      </div>
      {timingsOn && t?.first_audio_ms !== undefined && (
        <div className="mt-1.5 font-mono text-xs text-accent">
          {t.endpoint_wait_ms
            ? `first sound ${((t.endpoint_wait_ms + t.first_audio_ms) / 1000).toFixed(2)} s after you stopped · hearing ${Math.round(t.stt_ms ?? 0)} ms · AI ${Math.round(t.first_sentence_ms ?? t.agent_ms)} ms`
            : `greeting · first sound ${Math.round(t.first_audio_ms)} ms`}
        </div>
      )}
    </div>
  );
}
