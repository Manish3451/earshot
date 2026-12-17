// Everything a live call needs, as one React hook: the WebSocket, the mic, the player, and what the server says.
// The page (views/Call.tsx) only draws it. Message types: backend/app/api/duplex_routes.py.
import { useEffect, useRef, useState } from "react";
import { Ambience, MicStreamer, Player } from "./duplexAudio";

export type Timings = { endpoint_wait_ms: number; stt_ms?: number; agent_ms: number; first_sentence_ms?: number; first_audio_ms?: number; ack_audio_ms?: number };
export type Line =
  | { who: "customer"; text: string }
  | { who: "agent"; text: string; tools: { name: string; ok: boolean }[]; timings?: Timings; heard?: string };
// The record the agent calls about: a shipment, or (clinic case) an appointment. Shared fields first.
export type Shipment = {
  awb?: string;
  id?: string;
  customer_name: string;
  language: string;
  failure_reason?: string | null;
  cod_amount?: number;
  address?: string;
  doctor?: string;
  day?: string;
  hour?: number;
};
export type Outcome = { title: string; text: string; tone: "success" | "error" | "accent" };
export type Dms = { status: string; outcome: Outcome | null; shipment: { status: string; landmark?: string | null } };
// What the server says about the case (backend/app/rescue/cases.py): drawn as the "what the agent did" panel.
export type CaseInfo = {
  id: string;
  title: string;
  blurb: string;
  kind: string;
  steps: { label: string; tools: string[] }[];
  custom?: boolean; // the call runs on your own instructions
  warning?: string;
};
export type State = "idle" | "connecting" | "listening" | "hearing" | "thinking" | "speaking" | "ended";

export function useLiveCall() {
  const [state, setState] = useState<State>("idle");
  const [youTalking, setYouTalking] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const [partial, setPartial] = useState(""); // your words so far, while you are still talking
  const [shipment, setShipment] = useState<Shipment | null>(null);
  const [dms, setDms] = useState<Dms | null>(null);
  const [caseInfo, setCaseInfo] = useState<CaseInfo | null>(null);
  const [stage, setStage] = useState("VERIFY");
  const [tools, setTools] = useState<Record<string, boolean>>({}); // every tool that succeeded in this call
  const [brain, setBrain] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ws = useRef<WebSocket | null>(null);
  const mic = useRef<MicStreamer | null>(null);
  const player = useRef<Player | null>(null);
  const ambience = useRef(new Ambience());
  const [office, setOffice] = useState(() => localStorage.getItem("office_sound") !== "off"); // on unless switched off

  useEffect(() => () => hangUp(), []);

  const lastAgent = (ls: Line[], patch: Partial<Extract<Line, { who: "agent" }>>) => {
    const i = ls.map((l) => l.who).lastIndexOf("agent");
    return i < 0 ? ls : ls.map((l, j) => (j === i && l.who === "agent" ? { ...l, ...patch } : l));
  };

  const onMessage = (m: MessageEvent) => {
    if (m.data instanceof ArrayBuffer) {
      player.current?.push(m.data); // the agent's voice
      return;
    }
    const e = JSON.parse(m.data);
    switch (e.type) {
      case "state":
        setState(e.state);
        break;
      case "call":
        setShipment(e.shipment);
        setCaseInfo(e.case ?? null);
        setBrain(e.simulated ? `${e.brain} (no AI)` : e.brain);
        break;
      case "user_speech_start":
        setYouTalking(true);
        break;
      case "user_speech_end":
        setYouTalking(false);
        if (e.ignored) setPartial("");
        break;
      case "partial":
        setPartial(e.text);
        break;
      case "transcript":
        setPartial("");
        if (e.text) setLines((ls) => [...ls, { who: "customer", text: e.text }]);
        break;
      case "turn_taken_back": // you were still talking: drop the unheard answer and your first half (it rejoins below)
        setLines((ls) => {
          const a = ls.map((l) => l.who).lastIndexOf("agent");
          const without = a < 0 ? ls : ls.filter((_, i) => i !== a);
          const c = without.map((l) => (l.who === "customer" ? l.text : null)).lastIndexOf(e.text);
          return c < 0 ? without : without.filter((_, i) => i !== c);
        });
        break;
      case "transcript_merged": // both halves, as one turn
        setLines((ls) => {
          const c = ls.map((l) => l.who).lastIndexOf("customer");
          return c < 0 ? ls : ls.map((l, i) => (i === c ? { who: "customer", text: e.text } : l));
        });
        break;
      case "barge_in":
        player.current?.stop(); // you talked over the agent: silence it now
        if (e.shown) setLines((ls) => lastAgent(ls, { heard: e.heard }));
        break;
      case "agent": {
        const used = e.turn.tools.map((t: { name: string; result: { ok: boolean } }) => ({ name: t.name, ok: !!t.result.ok }));
        setStage(e.turn.stage);
        setTools((had) => ({ ...had, ...Object.fromEntries(used.filter((t: { ok: boolean }) => t.ok).map((t: { name: string }) => [t.name, true])) }));
        setLines((ls) => [...ls, { who: "agent", text: e.turn.say, tools: used, heard: e.interrupted ? e.heard : undefined }]);
        break;
      }
      case "turn_timings":
        setLines((ls) => lastAgent(ls, { timings: e.timings }));
        break;
      case "dms":
        setDms(e);
        break;
      case "error":
        setError(e.message);
        break;
    }
  };

  const call = async (start: { awb: string; case?: string; instructions?: string; tools?: string[] }) => {
    hangUp();
    setError(null);
    setLines([]);
    setPartial("");
    setDms(null);
    setStage("VERIFY");
    setTools({});
    setState("connecting");
    try {
      player.current = new Player();
      await player.current.resume();
      const code = localStorage.getItem("token"); // a WebSocket cannot send headers: the access code rides in the URL
      const sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/duplex${code ? `?code=${encodeURIComponent(code)}` : ""}`);
      sock.binaryType = "arraybuffer";
      sock.onmessage = onMessage;
      sock.onclose = (ev) => {
        if (ev.code === 4401 || ev.code === 1006) setError((e) => e ?? (ev.code === 4401 ? "Access code needed: open the app from the launcher link." : null));
        setState((s) => (s === "ended" ? s : "idle"));
      };
      await new Promise<void>((ok, fail) => {
        sock.onopen = () => ok();
        sock.onerror = () => fail(new Error("could not connect to the server"));
      });
      ws.current = sock;
      if (office) ambience.current.start();
      mic.current = new MicStreamer();
      await mic.current.start((pcm) => sock.readyState === WebSocket.OPEN && sock.send(pcm)); // nonstop
      sock.send(JSON.stringify({ type: "start", ...start }));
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
    ambience.current.stop();
    ws.current?.close();
    ws.current = null;
    setYouTalking(false);
    setState((s) => (s === "idle" || s === "connecting" ? "idle" : "ended"));
  }

  function toggleOffice() {
    const on = !office;
    setOffice(on);
    localStorage.setItem("office_sound", on ? "on" : "off");
    if (!on) ambience.current.stop();
    else if (ws.current) ambience.current.start();
  }

  return { state, youTalking, lines, partial, shipment, dms, caseInfo, stage, tools, brain, error, call, hangUp, office, toggleOffice };
}
