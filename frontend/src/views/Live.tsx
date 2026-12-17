import { useEffect, useRef, useState } from "react";
import { Button, Empty, ErrorState, Field, Panel, Tag } from "../components/ui";
import { api } from "../lib/api";
import { MicStreamer, Player } from "../lib/duplexAudio";

// The live call: audio streams both ways over one WebSocket, the SERVER decides when you finished talking,
// and the agent answers in a voice made on our speech service (Mac stand-in now, Maya 2 on RunPod later).
// Talk over the agent and it stops (barge-in): the server sends "barge_in", we drop the queued audio.

type Shipment = { awb: string; customer_name: string; failure_reason: string; cod_amount: number };
type Timings = { endpoint_wait_ms: number; stt_ms?: number; agent_ms: number; first_sentence_ms?: number; first_audio_ms?: number };
type Line =
  | { who: "customer"; text: string; modelMs?: number }
  | { who: "agent"; text: string; tools: { name: string; ok: boolean }[]; timings?: Timings; heard?: string };
type Dms = { shipment: { status: string; landmark: string | null; slot: { day: string; start_hr: number; end_hr: number } | null } };

const STATE_LABEL: Record<string, string> = {
  idle: "not in a call",
  listening: "listening: speak any time",
  hearing: "Maya is transcribing",
  thinking: "agent is thinking",
  speaking: "agent is speaking",
  ended: "call ended",
};

export default function Live() {
  const [shipments, setShipments] = useState<Shipment[]>([]);
  const [awb, setAwb] = useState("AWB1001");
  const [state, setState] = useState("idle");
  const [youTalking, setYouTalking] = useState(false);
  const [partial, setPartial] = useState(""); // your words so far, while you are still talking
  const [lines, setLines] = useState<Line[]>([]);
  const [dms, setDms] = useState<Dms | null>(null);
  const [brain, setBrain] = useState<string | null>(null);
  const [speechOk, setSpeechOk] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ws = useRef<WebSocket | null>(null);
  const mic = useRef<MicStreamer | null>(null);
  const player = useRef<Player | null>(null);

  useEffect(() => {
    api<Shipment[]>("/api/rescue/shipments").then(setShipments, (e: Error) => setError(e.message));
    api<{ ok: boolean }>("/api/rescue/speech").then((r) => setSpeechOk(r.ok), () => setSpeechOk(false));
    return () => hangUp();
  }, []);

  const onMessage = (m: MessageEvent) => {
    if (m.data instanceof ArrayBuffer) {
      player.current?.push(m.data); // the agent's voice
      return;
    }
    const e = JSON.parse(m.data);
    if (e.type === "state") setState(e.state);
    else if (e.type === "call") setBrain(`${e.simulated ? `${e.brain} (no AI)` : e.brain} · turn ends after ${e.silence_ms} ms of silence (${e.endpointer})`);
    else if (e.type === "user_speech_start") setYouTalking(true);
    else if (e.type === "user_speech_end") {
      setYouTalking(false);
      if (e.ignored) setPartial(""); // too short or not acted on: no final transcript will replace it
    }
    else if (e.type === "partial") setPartial(e.text);
    else if (e.type === "transcript") {
      setPartial("");
      if (e.text) setLines((ls) => [...ls, { who: "customer", text: e.text, modelMs: e.model_ms }]);
    }
    else if (e.type === "barge_in") {
      player.current?.stop(); // you talked over the agent: silence it now
      if (e.shown) // its line is already on screen: mark how far you heard it
        setLines((ls) => {
          const i = ls.map((l) => l.who).lastIndexOf("agent");
          return i < 0 ? ls : ls.map((l, j) => (j === i && l.who === "agent" ? { ...l, heard: e.heard } : l));
        });
    } else if (e.type === "agent")
      setLines((ls) => [
        ...ls,
        {
          who: "agent",
          text: e.turn.say,
          tools: e.turn.tools.map((t: { name: string; result: { ok: boolean } }) => ({ name: t.name, ok: t.result.ok })),
          heard: e.interrupted ? e.heard : undefined,
        },
      ]);
    else if (e.type === "turn_timings")
      setLines((ls) => {
        const i = ls.map((l) => l.who).lastIndexOf("agent");
        return i < 0 ? ls : ls.map((l, j) => (j === i && l.who === "agent" ? { ...l, timings: e.timings } : l));
      });
    else if (e.type === "dms") setDms(e);
    else if (e.type === "error") setError(e.message);
  };

  const call = async () => {
    hangUp();
    setError(null);
    setLines([]);
    setPartial("");
    setDms(null);
    try {
      player.current = new Player();
      await player.current.resume();
      const sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/duplex`);
      sock.binaryType = "arraybuffer";
      sock.onmessage = onMessage;
      sock.onclose = () => setState((s) => (s === "ended" ? s : "idle"));
      await new Promise<void>((ok, fail) => {
        sock.onopen = () => ok();
        sock.onerror = () => fail(new Error("could not connect to the server"));
      });
      ws.current = sock;
      mic.current = new MicStreamer();
      await mic.current.start((pcm) => sock.readyState === WebSocket.OPEN && sock.send(pcm)); // nonstop
      sock.send(JSON.stringify({ type: "start", awb }));
    } catch (e) {
      const err = e as Error;
      setError(err.name === "NotAllowedError" ? "Microphone blocked: allow it from the icon left of the address bar." : err.message);
      hangUp();
    }
  };

  function hangUp() {
    mic.current?.stop();
    mic.current = null;
    player.current?.stop();
    ws.current?.close();
    ws.current = null;
    setYouTalking(false);
    setState("idle");
  }

  const inCall = state !== "idle" && state !== "ended";

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
      <Panel grid className="self-start">
        <h1 className="text-[clamp(1.75rem,3vw,2.5rem)]">live call</h1>
        <p className="mt-2 max-w-[60ch] text-sm text-ink-2">
          No buttons per turn: the microphone streams the whole time, the server notices when you stop talking, and the agent answers with a voice from our speech service. Use headphones.
        </p>
        <p className="mt-3 flex flex-wrap gap-2 text-sm">
          {speechOk === false && <Tag tone="bad">speech service not running (cd speech && uv run uvicorn speech.server:app --port 8100)</Tag>}
          {speechOk && <Tag tone="neutral">hearing: Maya Transcribe · voice: speech service</Tag>}
          {brain && <Tag tone="neutral">agent: {brain}</Tag>}
        </p>
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <Field label="failed shipment" htmlFor="live-awb">
            <select id="live-awb" className="field w-72" value={awb} onChange={(e) => setAwb(e.target.value)} disabled={inCall}>
              {shipments.map((s) => (
                <option key={s.awb} value={s.awb}>
                  {s.awb} · {s.customer_name} · {s.failure_reason.replace("_", " ")}
                </option>
              ))}
            </select>
          </Field>
          {inCall ? (
            <Button variant="secondary" onClick={hangUp}>
              hang up
            </Button>
          ) : (
            <Button onClick={call} disabled={!speechOk}>
              start call
            </Button>
          )}
        </div>

        <div className="mt-4 flex items-center gap-3 text-sm" aria-live="polite">
          <span className={`inline-block h-3 w-3 rounded-full ${youTalking ? "bg-accent" : state === "speaking" ? "bg-success" : "bg-rule-2"}`} />
          <span className="readout">{youTalking ? "you are talking" : (STATE_LABEL[state] ?? state)}</span>
        </div>

        <ol className="mt-4 space-y-3" aria-label="conversation">
          {lines.length === 0 && <Empty title="no call yet">Start a call, wait for the greeting, then just talk, like a phone call.</Empty>}
          {lines.map((l, i) =>
            l.who === "customer" ? (
              <li key={i} className="ml-auto max-w-[85%] rounded-[10px] border border-rule-2 bg-paper px-3 py-2 text-sm">
                <span className="mb-1 block text-xs text-muted">you (heard by Maya Transcribe{l.modelMs ? `, ${Math.round(l.modelMs)} ms` : ""})</span>
                {l.text}
              </li>
            ) : (
              <li key={i} className="max-w-[92%] rounded-[10px] border border-rule bg-paper-3 px-3 py-2 text-sm">
                <span className="mb-1 block text-xs text-muted">
                  agent{l.tools.length ? ` · tools: ${l.tools.map((t) => `${t.ok ? "" : "✗"}${t.name}`).join(", ")}` : ""}
                </span>
                {l.heard === undefined ? (
                  l.text
                ) : (
                  <>
                    {l.heard}
                    <span className="mx-1 rounded bg-accent px-1 text-xs text-paper">✂ you cut in</span>
                    {l.text.startsWith(l.heard) && <span className="text-muted line-through">{l.text.slice(l.heard.length)}</span>}
                  </>
                )}
                {l.timings?.first_audio_ms !== undefined && (
                  <span className="readout mt-2 block text-xs text-muted">
                    silence wait {l.timings.endpoint_wait_ms} ms + hearing {Math.round(l.timings.stt_ms ?? 0)} ms → first sentence ready {Math.round(l.timings.first_sentence_ms ?? l.timings.agent_ms)} ms (whole answer {Math.round(l.timings.agent_ms)}) → first sound at{" "}
                    <span className="text-ink">{Math.round(l.timings.endpoint_wait_ms + l.timings.first_audio_ms)} ms</span> after you stopped
                  </span>
                )}
              </li>
            ),
          )}
          {partial && (
            <li className="ml-auto max-w-[85%] rounded-[10px] border border-dashed border-rule-2 px-3 py-2 text-sm text-muted" aria-live="polite">
              <span className="mb-1 block text-xs">you (live, still listening…)</span>
              {partial}
            </li>
          )}
        </ol>
        {error && (
          <div className="mt-3">
            <ErrorState error={error} />
          </div>
        )}
      </Panel>

      <Panel title="delivery system, live" className="self-start">
        {!dms ? (
          <p className="text-sm text-muted">Starts when the call connects.</p>
        ) : (
          <dl className="grid grid-cols-[7rem_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">
            <dt className="text-muted">status</dt>
            <dd>
              <Tag tone={dms.shipment.status === "RESCHEDULED" ? "good" : "neutral"}>{dms.shipment.status.toLowerCase()}</Tag>
            </dd>
            <dt className="text-muted">new slot</dt>
            <dd className="readout">{dms.shipment.slot ? `${dms.shipment.slot.day}, ${dms.shipment.slot.start_hr}:00–${dms.shipment.slot.end_hr}:00` : "-"}</dd>
            <dt className="text-muted">landmark</dt>
            <dd>{dms.shipment.landmark ?? "-"}</dd>
          </dl>
        )}
      </Panel>
    </div>
  );
}
