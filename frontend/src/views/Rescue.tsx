import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Empty, ErrorState, Field, Figure, Panel, pct } from "../components/ui";
import { SetupBar, useCaseSetup } from "../components/CaseSetup";
import { HandoffBanner } from "../components/HandoffBanner";
import { type Confirmation, confirmationLabel } from "../lib/handoff";
import { api, wsUrl } from "../lib/api";
import { recordUtterance } from "../lib/recorder";
import { canSpeak, makeRecognition, speak, stopSpeaking } from "../lib/speech";

// One rescue call: pick a failed shipment, the agent calls, you play the customer.
// Left: the conversation (with every tool the agent used). Right: the delivery system, live.
//
// Hands-free turn-taking (like a phone call, but one person at a time = half-duplex):
//   agent reply arrives ─► browser speaks it ─► speech ends ─► mic opens ─► you talk ─► sent ─► repeat
// Full duplex (talking over the agent, barge-in) needs streaming audio + VAD: sprint 2.

type Shipment = { awb: string; customer_name: string; language: string; pincode: string; cod_amount: number; failure_reason: string };
type ToolEvent = { name: string; args: Record<string, unknown>; result: { ok: boolean; error?: string; [k: string]: unknown }; ms: number };
type AgentTurn = { say: string; stage: string; done: boolean; tools: ToolEvent[]; think_ms: number[]; total_ms: number; cost_usd: number; llm_calls: number };
type Heard = { by: "maya" | "chrome"; modelMs?: number; afterSpeechMs?: number };
type Line = { who: "agent"; turn: AgentTurn } | { who: "customer"; text: string; heard?: Heard };
type Ears = "maya" | "chrome";
type Dms = {
  status: string;
  outcome: { title: string; text: string } | null;
  shipment: Partial<Shipment> & {
    status: string;
    address?: string;
    landmark?: string | null;
    refusal_reason?: string | null;
    doctor?: string;
    cancel_reason?: string | null;
    slot: { day: string; start_hr?: number; end_hr?: number; hour?: number } | null;
  };
  notes: { message: string }[];
  escalations: { reason: string; summary: string }[];
  confirmations?: Confirmation[]; // freight follow-up (a Continuity job) only
};
type Run = { brain: string; simulated: boolean; outcome_ok: number; rescued: number; escalation_ok: number; tools_ok: number; failed: string[]; think_ms: { p50: number | null; p95: number | null } };
type Saved = { file: string; customer: string; customer_model: string; script: string | null; scenarios: number; repeats: number; cost_usd: number; finished_at: string; runs: Run[] };

const STAGES = ["VERIFY", "EXPLAIN", "DIAGNOSE", "RESOLVE", "CONFIRM", "UPDATE", "CLOSE"];
const VOICE: Record<string, string> = { hi: "hi-IN", hinglish: "en-IN", en: "en-IN" };
const hr = (h: number) => `${h > 12 ? h - 12 : h}${h >= 12 ? "pm" : "am"}`;

export default function Rescue() {
  const setup = useCaseSetup();
  const [brain, setBrain] = useState<{ name: string; simulated: boolean } | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [dms, setDms] = useState<Dms | null>(null);
  const [stage, setStage] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [draft, setDraft] = useState("");
  const [listening, setListening] = useState(false);
  const [sound, setSound] = useState(canSpeak());
  const [handsFree, setHandsFree] = useState(true);
  // Who turns your voice into text: Maya Transcribe on OUR speech service, or Chrome (Google's servers).
  const [ears, setEars] = useState<Ears>("chrome");
  const [mayaUp, setMayaUp] = useState<boolean | null>(null);
  const [hearing, setHearing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<"connecting" | "open" | "closed">("connecting");
  const ws = useRef<WebSocket | null>(null);
  const prefs = useRef({ sound, lang: "en-IN", handsFree });
  prefs.current.sound = sound;
  prefs.current.handsFree = handsFree;
  const rec = useRef<ReturnType<typeof makeRecognition>>(null);
  const listenRef = useRef<() => void>(() => {});
  const micBusy = useRef(false); // true from mic start until it really ends: the re-entry guard
  const recording = useRef<AbortController | null>(null);

  useEffect(() => {
    api<{ ok: boolean }>("/api/rescue/speech").then(
      (r) => {
        setMayaUp(r.ok);
        if (r.ok) setEars("maya");
      },
      () => setMayaUp(false),
    );
  }, []);

  const handle = useCallback((e: { type: string; [k: string]: unknown }) => {
    if (e.type === "call") {
      const s = e.shipment as Shipment;
      setBrain({ name: e.brain as string, simulated: e.simulated as boolean });
      prefs.current.lang = VOICE[s.language] ?? "en-IN";
    } else if (e.type === "agent") {
      const t = e.turn as AgentTurn;
      setLines((ls) => [...ls, { who: "agent", turn: t }]);
      setStage(t.stage);
      setDone(t.done);
      setWaiting(false);
      // When the agent has finished talking, open the mic (hands-free). The ref holds the newest listen().
      const next = () => {
        if (!t.done && prefs.current.handsFree && !micBusy.current) listenRef.current();
      };
      if (prefs.current.sound) speak(t.say, prefs.current.lang, undefined, next);
      else next();
    } else if (e.type === "dms") {
      setDms(e as unknown as Dms);
    } else if (e.type === "error") {
      setError(e.message as string);
      setWaiting(false);
    }
  }, []);

  useEffect(() => {
    let stopped = false;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout>;
    const connect = () => {
      const sock = new WebSocket(wsUrl("/ws/rescue"));
      ws.current = sock;
      setStatus("connecting");
      sock.onopen = () => {
        retry = 0;
        setStatus("open");
      };
      sock.onmessage = (m) => handle(JSON.parse(m.data));
      sock.onclose = () => {
        setWaiting(false);
        if (stopped) return;
        setStatus("closed");
        timer = setTimeout(connect, Math.min(8000, 500 * 2 ** retry++));
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      ws.current?.close();
      rec.current?.stop();
      recording.current?.abort();
      stopSpeaking();
    };
  }, [handle]);

  const sendJson = (msg: object) => {
    if (ws.current?.readyState !== WebSocket.OPEN) {
      setError("Not connected to the server yet; try again in a moment.");
      return false;
    }
    ws.current.send(JSON.stringify(msg));
    return true;
  };

  const startCall = () => {
    rec.current?.stop();
    recording.current?.abort();
    stopSpeaking();
    setError(null);
    setLines([]);
    setDms(null);
    setStage("VERIFY");
    setDone(false);
    if (sendJson({ type: "start", ...setup.start() })) setWaiting(true);
  };

  const say = (text: string, heard?: Heard) => {
    const clean = text.trim();
    if (!clean || waiting || done || !stage) return;
    stopSpeaking(); // the customer talking over the agent: stop the agent's voice
    setError(null);
    if (sendJson({ type: "say", text: clean })) {
      setLines((ls) => [...ls, { who: "customer", text: clean, heard }]);
      setWaiting(true);
    }
  };

  // Chrome's error codes, in words you can act on.
  const MIC_ERRORS: Record<string, string> = {
    "not-allowed": "Microphone blocked. Click the icon left of the address bar, allow the microphone, then press speak.",
    "service-not-allowed": "This browser won't run speech recognition here. Use Chrome on http://localhost:8000, or type.",
    "audio-capture": "No microphone found. Plug one in (or check System Settings → Privacy → Microphone), or type.",
    network: "Speech recognition needs the internet: Chrome sends audio to Google to turn it into text. Brave and some Chromium browsers block this; use Chrome, or type.",
    "language-not-supported": "This browser can't recognise this language. Type instead.",
  };

  // Maya Transcribe path: record here, send the WAV to our server, get text back.
  const listenWithMaya = async () => {
    if (micBusy.current) return;
    micBusy.current = true;
    setError(null);
    stopSpeaking();
    const ctrl = new AbortController();
    recording.current = ctrl;
    setListening(true);
    try {
      const u = await recordUtterance({ signal: ctrl.signal });
      setListening(false);
      if (!u) return; // nobody spoke, or the call was restarted
      setHearing(true);
      const res = await fetch("/api/rescue/stt", { method: "POST", body: u.wav, headers: { "content-type": "audio/wav" } });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail ?? `HTTP ${res.status}`);
      const afterSpeechMs = performance.now() - u.endedAt; // you stopped talking → text is back
      if (body.text) say(body.text, { by: "maya", modelMs: body.ms, afterSpeechMs });
      else setError("Maya Transcribe heard nothing. Press speak and try again, a little louder.");
    } catch (e) {
      setError((e as Error).name === "NotAllowedError" ? MIC_ERRORS["not-allowed"] : `Hearing failed: ${(e as Error).message}`);
    } finally {
      micBusy.current = false;
      setListening(false);
      setHearing(false);
    }
  };

  const listen = () => {
    if (ears === "maya") {
      void listenWithMaya();
      return;
    }
    // One recognizer at a time. Without this guard, stopping the agent's voice (below) fires its "ended"
    // event, which opens the mic AGAIN, and two recognizers fight over the microphone.
    if (micBusy.current) return;
    setError(null);
    const r = makeRecognition();
    if (!r) {
      setError("This browser has no speech recognition (Chrome and Edge do). You can type instead.");
      return;
    }
    micBusy.current = true;
    rec.current = r;
    stopSpeaking(); // safe now: the "ended" event it triggers finds micBusy set and does nothing
    r.lang = prefs.current.lang;
    r.interimResults = false;
    r.continuous = false;
    r.onresult = (ev) => {
      const results = Array.from(ev.results);
      if (results[results.length - 1].isFinal) say(results.map((x) => x[0].transcript).join(""), { by: "chrome" });
    };
    r.onerror = (ev) => {
      // "no-speech": you were quiet for a few seconds. "aborted": we stopped it ourselves. Neither is a problem.
      if (ev.error === "no-speech" || ev.error === "aborted") return;
      setError(MIC_ERRORS[ev.error] ?? `Speech recognition stopped (${ev.error}). Press speak to try again, or type.`);
    };
    r.onend = () => {
      if (rec.current !== r) return; // an older recognizer finishing late must not touch the new one's state
      micBusy.current = false;
      setListening(false);
    };
    try {
      r.start();
      setListening(true);
    } catch (e) {
      micBusy.current = false;
      setError(`Could not start the microphone: ${(e as Error).message}. Press speak again, or type.`);
    }
  };
  listenRef.current = listen;

  const inCall = stage !== null && !done;
  const lastAgent = [...lines].reverse().find((l) => l.who === "agent") as { turn: AgentTurn } | undefined;

  const cap = (x: string) => x.charAt(0) + x.slice(1).toLowerCase().replace(/_/g, " "); // "FAILED_ATTEMPT" ─► "Failed attempt"
  const dash = <span className="text-muted">-</span>;

  return (
    <div className="flex flex-col gap-10">
      <header className="max-w-[62ch]">
        <h1>Text call</h1>
        <p className="mt-1 text-muted">
          Pick a case and a record. The agent calls; you play the customer by typing (or talking). Every tool it uses, and every change to the records, shows up as it happens.
        </p>
      </header>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <section aria-label="Text call" className="well flex min-w-0 flex-col gap-6 p-5 md:p-7">
          <HandoffBanner job={setup.handoff.job} error={setup.handoff.error} confirmations={setup.caseId === "freight_followup" ? dms?.confirmations : undefined} />
          <SetupBar setup={setup} disabled={inCall} />
          <div className="flex flex-wrap items-end gap-x-6 gap-y-4">
            <Button onClick={startCall} disabled={status !== "open" || waiting}>
              {stage ? "Call again" : "Call customer"}
            </Button>
            <Field label="Hearing (speech to text)" htmlFor="ears">
              <select id="ears" className="field w-64 max-w-full" value={ears} onChange={(e) => setEars(e.target.value as Ears)}>
                <option value="maya" disabled={!mayaUp}>
                  Maya Transcribe (our server){mayaUp === false ? ": not running" : ""}
                </option>
                <option value="chrome">Chrome (Google's servers)</option>
              </select>
            </Field>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            <label className="flex min-h-9 items-center gap-2.5">
              <input type="checkbox" checked={sound} disabled={!canSpeak()} onChange={(e) => setSound(e.target.checked)} />
              Speak aloud
            </label>
            <label className="flex min-h-9 items-center gap-2.5">
              <input type="checkbox" checked={handsFree} onChange={(e) => setHandsFree(e.target.checked)} />
              Hands-free <span className="text-muted">(the mic opens when the agent stops)</span>
            </label>
          </div>
          {brain && <p className="text-[13px] text-muted">{brain.simulated ? `${brain.name.charAt(0).toUpperCase() + brain.name.slice(1)}: fixed rules, no AI` : `Agent model: ${brain.name}`}</p>}

          <div className="border-t border-rule pt-5">
            <ol className="flex flex-col gap-4" aria-label="Conversation" aria-live="polite">
              {lines.length === 0 && (
                <li>
                  <Empty title="No call yet">
                    Try AWB1001 and say “Haan, main Rahul”, then “Kal shaam ko bhej do”.
                  </Empty>
                </li>
              )}
              {lines.map((l, i) =>
                l.who === "customer" ? (
                  <li key={i} className="grid grid-cols-[72px_minmax(0,1fr)] gap-4 max-sm:grid-cols-[60px_minmax(0,1fr)] max-sm:gap-3">
                    <span className="text-muted">Customer</span>
                    <span className="hi min-w-0">
                      {l.text}
                      {l.heard && (
                        <span className="readout block">
                          Heard by {l.heard.by === "maya" ? "Maya Transcribe" : "Chrome"}
                          {l.heard.afterSpeechMs !== undefined && ` · text ${Math.round(l.heard.afterSpeechMs)} ms after you stopped (model ${Math.round(l.heard.modelMs ?? 0)} ms)`}
                        </span>
                      )}
                    </span>
                  </li>
                ) : (
                  <li key={i} className="grid grid-cols-[72px_minmax(0,1fr)] gap-4 max-sm:grid-cols-[60px_minmax(0,1fr)] max-sm:gap-3">
                    <span className="text-muted">Agent</span>
                    <span className="hi min-w-0">
                      {l.turn.say}
                      <span className="readout block">
                        {cap(l.turn.stage)} · {Math.round(l.turn.total_ms)} ms · {l.turn.llm_calls} {l.turn.llm_calls === 1 ? "step" : "steps"}
                      </span>
                      {l.turn.tools.length > 0 && (
                        <ul className="mt-1 flex flex-col gap-0.5">
                          {l.turn.tools.map((t, j) => (
                            <li key={j} className="readout break-words">
                              <span className={t.result.ok ? "text-ink" : "text-error"}>{t.result.ok ? "Ok" : "No"}</span> {t.name}({Object.values(t.args).map(String).join(", ").slice(0, 60)})
                              {!t.result.ok && <span> · {t.result.error}</span>}
                            </li>
                          ))}
                        </ul>
                      )}
                    </span>
                  </li>
                ),
              )}
              {waiting && <li className="text-muted">The agent is thinking…</li>}
            </ol>
          </div>

          {inCall && (
            <div className="flex flex-col gap-3 border-t border-rule pt-5">
              <div className="flex flex-wrap items-center gap-4">
                <Button onClick={listen} disabled={listening || hearing || waiting || status !== "open"}>
                  {listening ? "Listening" : "Speak"}
                </Button>
                <span className="text-[13px] text-muted">
                  {listening ? "Your turn: speak now" : hearing ? "Maya is transcribing" : waiting ? "The agent is thinking" : status === "open" ? "Connected" : "Reconnecting"}
                </span>
              </div>
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  say(draft);
                  setDraft("");
                }}
              >
                <label htmlFor="reply" className="sr-only">
                  Reply as the customer
                </label>
                <input id="reply" className="field" placeholder="Or type as the customer" value={draft} maxLength={500} onChange={(e) => setDraft(e.target.value)} />
                <Button type="submit" variant="secondary" disabled={waiting || !draft.trim()}>
                  Send
                </Button>
              </form>
            </div>
          )}
          {done && (
            <p className="text-ink-2">
              {stage === "ESCALATE" ? "Call handed to a person (see the escalation on the right)." : "Call finished: the records are updated."} Pick a record and press Call again for a new call.
            </p>
          )}
          {error && <ErrorState error={error} />}
        </section>

        <div className="flex min-w-0 flex-col gap-6">
          <Panel title="Call stage">
            <ol aria-label="Stages">
              {[...STAGES, "ESCALATE"].map((s) => {
                const here = stage === s;
                const passed = stage !== null && stage !== "ESCALATE" && s !== "ESCALATE" && STAGES.indexOf(s) < STAGES.indexOf(stage);
                return (
                  <li key={s} className={`flex items-start gap-3 border-b border-rule py-2 last:border-b-0 ${here || passed ? "text-ink" : "text-muted"}`}>
                    <span aria-hidden="true" className={`mt-[9px] h-[7px] w-[7px] flex-none rounded-full border ${passed ? "border-ink bg-ink" : here ? "border-accent bg-accent" : "border-muted"}`} />
                    {cap(s)}
                    {here && <span className="sr-only"> (now)</span>}
                  </li>
                );
              })}
            </ol>
            {lastAgent && (
              <p className="readout mt-3">
                Last turn: thinking {lastAgent.turn.think_ms.map((m) => Math.round(m)).join(" + ")} ms{lastAgent.turn.cost_usd ? ` · $${lastAgent.turn.cost_usd.toFixed(5)}` : ""}
              </p>
            )}
          </Panel>

          <Panel title="Records, live">
            {!dms ? (
              <p className="text-muted">Starts when the call connects.</p>
            ) : (
              <dl className="grid grid-cols-[8rem_minmax(0,1fr)] gap-x-4 gap-y-2.5">
                <dt className="text-muted">Status</dt>
                <dd>{cap(dms.shipment.status)}</dd>
                {dms.outcome && (
                  <>
                    <dt className="text-muted">Outcome</dt>
                    <dd>
                      <span className="font-medium">{dms.outcome.title}</span>: {dms.outcome.text}
                    </dd>
                  </>
                )}
                <dt className="text-muted">{dms.shipment.doctor ? "Appointment" : "Slot"}</dt>
                <dd>
                  {!dms.shipment.slot
                    ? dash
                    : dms.shipment.slot.hour !== undefined
                      ? `${dms.shipment.doctor}, ${dms.shipment.slot.day}, ${hr(dms.shipment.slot.hour)}`
                      : `${dms.shipment.slot.day}, ${hr(dms.shipment.slot.start_hr ?? 0)}–${hr(dms.shipment.slot.end_hr ?? 0)}`}
                </dd>
                {dms.shipment.address !== undefined && (
                  <>
                    <dt className="text-muted">Address</dt>
                    <dd className="break-words">{dms.shipment.address}</dd>
                    <dt className="text-muted">Landmark</dt>
                    <dd>{dms.shipment.landmark ?? dash}</dd>
                  </>
                )}
                {dms.shipment.cancel_reason && (
                  <>
                    <dt className="text-muted">Cancelled because</dt>
                    <dd>{dms.shipment.cancel_reason}</dd>
                  </>
                )}
                {dms.shipment.refusal_reason && (
                  <>
                    <dt className="text-muted">Refused because</dt>
                    <dd>{dms.shipment.refusal_reason}</dd>
                  </>
                )}
                {dms.confirmations && (
                  <>
                    <dt className="text-muted">Confirmations</dt>
                    <dd>
                      {dms.confirmations.length
                        ? dms.confirmations.map((c, i) => (
                            <span key={i} className="block">
                              {confirmationLabel(c)} <span className="text-muted">“{c.quote}”</span>
                            </span>
                          ))
                        : dash}
                    </dd>
                  </>
                )}
                <dt className="text-muted">Driver notes</dt>
                <dd>{dms.notes.length ? dms.notes.map((n, i) => <span key={i} className="block">{n.message}</span>) : dash}</dd>
                <dt className="text-muted">Escalation</dt>
                <dd>{dms.escalations.length ? dms.escalations.map((e, i) => <span key={i} className="block">{e.reason}: {e.summary}</span>) : dash}</dd>
              </dl>
            )}
          </Panel>
        </div>
      </div>
      <Scorecard />
    </div>
  );
}

function Scorecard() {
  const [saved, setSaved] = useState<Saved[] | null>(null);
  useEffect(() => {
    api<Saved[]>("/api/rescue/results").then(setSaved, () => setSaved([]));
  }, []);
  if (!saved?.length) return null;
  const name = (b: string) => (b.includes("/") ? b.split("/").pop()! : b.charAt(0).toUpperCase() + b.slice(1)); // a model id stays as is
  const label = (s: Saved) => (s.customer === "llm" ? `LLM customers (${s.customer_model})` : s.script === "alt" ? "Scripted, unseen wording" : "Scripted, wording the rules were built on");
  return (
    <Panel title="Scorecard: 10 failed deliveries, scored on the final state of the delivery system">
      <div className="mb-6 grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-4">
        {saved.flatMap((s) => s.runs.map((r) => <Figure key={s.file + r.brain} label={`${name(r.brain)} · ${label(s)}`} value={pct(r.outcome_ok, 0)} hint={`Escalations right ${pct(r.escalation_ok, 0)}`} />))}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] border-collapse">
          <thead>
            <tr className="text-left">
              {["Agent", "Customers", "Outcome right", "Rescued", "Escalation right", "No forbidden writes", "Think p50 / p95", "Failed", "Cost"].map((h) => (
                <th key={h} className="border-b border-rule py-3 pr-4 font-normal whitespace-nowrap text-muted">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {saved.flatMap((s) =>
              s.runs.map((r) => (
                <tr key={s.file + r.brain} className="border-b border-rule align-top last:border-b-0">
                  <td className="py-3 pr-4">{r.brain.includes("/") ? r.brain : name(r.brain)}</td>
                  <td className="py-3 pr-4">{label(s)}</td>
                  <td className="py-3 pr-4">{pct(r.outcome_ok, 0)}</td>
                  <td className="py-3 pr-4">{pct(r.rescued, 0)}</td>
                  <td className="py-3 pr-4">{pct(r.escalation_ok, 0)}</td>
                  <td className="py-3 pr-4">{pct(r.tools_ok, 0)}</td>
                  <td className="py-3 pr-4 whitespace-nowrap">{r.simulated ? "n/a (no model)" : `${Math.round(r.think_ms.p50 ?? 0)} / ${Math.round(r.think_ms.p95 ?? 0)} ms`}</td>
                  <td className="py-3 pr-4 text-muted">{r.failed.map((f) => f.split("_")[0]).join(" ") || "-"}</td>
                  <td className="py-3 pr-4">${s.cost_usd.toFixed(4)}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
      <p className="mt-4 max-w-[80ch] text-[13px] text-muted">
        The keyword baseline uses no AI. Its 100% on the wording its rules were written for is a pipeline check, not evidence; the unseen-wording row is the honest number. LLM rows appear after the paid run.
      </p>
    </Panel>
  );
}
