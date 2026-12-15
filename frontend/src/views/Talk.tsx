import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Empty, ErrorState, Field, Panel, Tag } from "../components/ui";
import { Waterfall } from "../components/Waterfall";
import { api } from "../lib/api";
import { canSpeak, makeRecognition, speak, stopSpeaking } from "../lib/speech";
import type { Mode, ServerTimings, Turn } from "../types";

type Config = { model: string; simulated: boolean };
type Pending = { text: string; mode: Mode; memory: boolean };
type Live = { id: number; t0: number; spoke: boolean };

const EXAMPLES = ["Mera order kab tak aayega? Order number 4521 hai.", "क्या आपके पास बच्चों का खांसी का सिरप है?", "Can I pay with UPI on delivery?"];
const MODE_LABEL: Record<Mode, string> = { stream: "speak each sentence", full: "wait for the full reply" };

export default function Talk() {
  const [config, setConfig] = useState<Config | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("stream");
  const [lang, setLang] = useState("en-IN");
  const [sound, setSound] = useState(canSpeak());
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [micError, setMicError] = useState<string | null>(null);
  const [status, setStatus] = useState<"connecting" | "open" | "closed">("connecting");

  const ws = useRef<WebSocket | null>(null);
  const live = useRef<Live | null>(null);
  const queue = useRef<Pending[]>([]);
  const nextId = useRef(1);
  const prefs = useRef({ sound, lang });
  prefs.current = { sound, lang };

  const loadConfig = useCallback(() => {
    setConfigError(null);
    api<Config>("/api/config").then(setConfig, (e: Error) => setConfigError(e.message));
  }, []);
  useEffect(loadConfig, [loadConfig]);

  const update = (id: number, fn: (t: Turn) => Turn) => setTurns((ts) => ts.map((t) => (t.id === id ? fn(t) : t)));

  const send = useCallback((text: string, turnMode: Mode, memory = true, sttMs: number | null = null) => {
    const sock = ws.current;
    const clean = text.trim();
    if (!clean || live.current) return;
    if (!sock || sock.readyState !== WebSocket.OPEN) {
      setMicError("Not connected to the server yet; try again in a moment.");
      return;
    }
    stopSpeaking();
    const id = nextId.current++;
    live.current = { id, t0: performance.now(), spoke: false };
    setTurns((ts) => [
      { id, text: clean, mode: turnMode, reply: "", sentences: [], sttMs, firstWordMs: null, firstSentenceMs: null, speechStartMs: null, doneMs: null, server: null, error: null },
      ...ts,
    ]);
    sock.send(JSON.stringify({ type: "turn", text: clean, mode: turnMode, memory }));
  }, []);

  const handle = useCallback(
    (e: { type: string; text?: string; message?: string; timings?: ServerTimings }) => {
      const cur = live.current;
      if (!cur) return;
      const now = performance.now() - cur.t0;
      if (e.type === "delta") update(cur.id, (t) => ({ ...t, reply: t.reply + (e.text ?? ""), firstWordMs: t.firstWordMs ?? now }));
      else if (e.type === "sentence") {
        update(cur.id, (t) => ({ ...t, sentences: [...t.sentences, e.text ?? ""], firstSentenceMs: t.firstSentenceMs ?? now }));
        if (prefs.current.sound)
          speak(e.text ?? "", prefs.current.lang, () => {
            if (cur.spoke) return;
            cur.spoke = true;
            const at = performance.now() - cur.t0;
            update(cur.id, (t) => ({ ...t, speechStartMs: at }));
          });
      } else if (e.type === "done") {
        update(cur.id, (t) => ({ ...t, doneMs: now, server: e.timings ?? null }));
        live.current = null;
        const next = queue.current.shift();
        if (next) setTimeout(() => send(next.text, next.mode, next.memory), 300);
      } else if (e.type === "error") {
        update(cur.id, (t) => ({ ...t, error: e.message ?? "error" }));
        live.current = null;
        queue.current = [];
      }
    },
    [send],
  );

  useEffect(() => {
    let stopped = false;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout>;
    const connect = () => {
      const sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/talk`);
      ws.current = sock;
      setStatus("connecting");
      sock.onopen = () => {
        retry = 0;
        setStatus("open");
      };
      sock.onmessage = (m) => handle(JSON.parse(m.data));
      sock.onclose = () => {
        if (live.current) update(live.current.id, (t) => ({ ...t, error: "connection lost" }));
        live.current = null;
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
      stopSpeaking();
    };
  }, [handle]);

  const listen = () => {
    setMicError(null);
    const rec = makeRecognition();
    if (!rec) {
      setMicError("This browser has no speech recognition (Chrome and Edge do). You can type instead.");
      return;
    }
    let speechEnd: number | null = null;
    rec.lang = lang;
    rec.interimResults = true;
    rec.continuous = false;
    rec.onspeechend = () => (speechEnd = performance.now());
    rec.onresult = (ev) => {
      const results = Array.from(ev.results);
      const text = results.map((r) => r[0].transcript).join("");
      setInterim(text);
      if (results[results.length - 1].isFinal) {
        setInterim("");
        send(text, mode, true, speechEnd === null ? null : performance.now() - speechEnd);
      }
    };
    rec.onerror = (ev) => setMicError(ev.error === "not-allowed" ? "Microphone permission was refused." : `Speech recognition stopped: ${ev.error}.`);
    rec.onend = () => setListening(false);
    rec.start();
    setListening(true);
  };

  const compare = () => {
    const text = draft.trim() || turns[0]?.text;
    if (!text) return;
    queue.current = [{ text, mode: "stream", memory: false }];
    send(text, "full", false);
    setDraft("");
  };

  const busy = live.current !== null || turns.some((t) => t.doneMs === null && !t.error);
  const scaleMs = Math.max(2000, ...turns.map((t) => (t.sttMs ?? 0) + (t.doneMs ?? 0)));

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
      <Panel grid className="self-start">
        <h1 className="text-[clamp(1.75rem,3vw,2.5rem)]">talk to the shop</h1>
        <p className="mt-2 max-w-[48ch] text-sm text-ink-2">Ask about an order, a medicine or a delivery, in Hinglish, Hindi or English. Each reply is timed from the moment you stop talking.</p>
        {configError ? (
          <div className="mt-3">
            <ErrorState error={configError} onRetry={loadConfig} />
          </div>
        ) : (
          config && (
            <p className="mt-3 text-sm">
              {config.simulated ? <Tag tone="warn">simulated model: scripted replies and timings</Tag> : <Tag tone="neutral">model {config.model}</Tag>}
            </p>
          )
        )}

        <div className="mt-5 space-y-4">
          <div role="group" aria-label="when to start speaking" className="flex flex-wrap gap-1">
            {(["stream", "full"] as Mode[]).map((m) => (
              <button key={m} type="button" className="tab" aria-pressed={mode === m} onClick={() => setMode(m)}>
                {MODE_LABEL[m]}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-end gap-4">
            <Field label="language you speak" htmlFor="lang">
              <select id="lang" className="field w-44" value={lang} onChange={(e) => setLang(e.target.value)}>
                <option value="en-IN">English / Hinglish</option>
                <option value="hi-IN">Hindi</option>
              </select>
            </Field>
            <label className="flex min-h-10 items-center gap-2 text-sm text-ink-2">
              <input type="checkbox" checked={sound} disabled={!canSpeak()} onChange={(e) => setSound(e.target.checked)} />
              speak replies aloud
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={listen} disabled={listening || busy || status !== "open"}>
              {listening ? "listening" : "speak"}
            </Button>
            <span className="text-xs text-muted">{status === "open" ? "connected" : status === "connecting" ? "connecting" : "reconnecting"}</span>
          </div>
          {interim && <p className="readout text-sm">{interim}</p>}

          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              send(draft, mode);
              setDraft("");
            }}
          >
            <label htmlFor="draft" className="sr-only">
              or type a message
            </label>
            <input id="draft" className="field" placeholder="or type: Paracetamol hai kya?" value={draft} maxLength={500} onChange={(e) => setDraft(e.target.value)} />
            <Button type="submit" variant="secondary" disabled={busy || !draft.trim()}>
              send
            </Button>
          </form>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="secondary" onClick={compare} disabled={busy || !(draft.trim() || turns[0])}>
              compare both ways
            </Button>
            <span className="text-xs text-muted">Sends the same words twice, without memory: full reply first, then sentence by sentence.</span>
          </div>
          {micError && <ErrorState error={micError} />}
        </div>
      </Panel>

      <section aria-label="conversation" className="min-w-0">
        {turns.length === 0 ? (
          <Empty title="nothing said yet">
            <span className="block">Speak, type, or start with one of these:</span>
            <span className="mt-3 flex flex-wrap justify-center gap-2">
              {EXAMPLES.map((x) => (
                <button key={x} type="button" className="tab" disabled={status !== "open"} onClick={() => send(x, mode)}>
                  {x}
                </button>
              ))}
            </span>
          </Empty>
        ) : (
          <ol className="well divide-y divide-rule">
            {turns.map((t) => (
              <li key={t.id} className="space-y-3 p-4 md:p-5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="m-0 min-w-0 text-ink">{t.text}</p>
                  <Tag tone={t.mode === "stream" ? "warn" : "neutral"}>{MODE_LABEL[t.mode]}</Tag>
                </div>
                {t.error ? (
                  <ErrorState error={t.error} />
                ) : (
                  <p className="m-0 min-h-6 text-sm text-ink-2">{t.reply || <span className="text-muted">thinking</span>}</p>
                )}
                <Waterfall turn={t} scaleMs={scaleMs} />
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
