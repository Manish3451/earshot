import type { Turn } from "../types";

type Row = { label: string; from: number; to: number | null; kind: "stt" | "wait" | "reply" };

/**
 * The signature: one turn as a waterfall, from the moment you stopped talking.
 * The brass mark is when speech started (or could start, with sound off). Streaming moves it left.
 */
export function Waterfall({ turn, scaleMs }: { turn: Turn; scaleMs: number }) {
  const o = turn.sttMs ?? 0;
  const at = (ms: number | null) => (ms === null ? null : o + ms);
  const couldSpeak = turn.mode === "stream" ? turn.firstSentenceMs : turn.doneMs;
  const speakAt = at(turn.speechStartMs ?? couldSpeak);
  const rows: Row[] = [
    ...(turn.sttMs !== null ? [{ label: "speech to text", from: 0, to: turn.sttMs, kind: "stt" as const }] : []),
    { label: "first word arrives", from: o, to: at(turn.firstWordMs), kind: "wait" },
    { label: "first sentence ready", from: o, to: at(turn.firstSentenceMs), kind: "wait" },
    { label: "whole reply", from: o, to: at(turn.doneMs), kind: "reply" },
  ];
  const x = (ms: number) => `${Math.min(100, (ms / scaleMs) * 100)}%`;
  return (
    <figure className="m-0">
      <div className="space-y-1">
        {rows.map((r) => (
          <div key={r.label} className="grid grid-cols-[9.5rem_minmax(0,1fr)_4.5rem] items-center gap-3">
            <span className="truncate text-xs text-muted">{r.label}</span>
            <div className="relative h-4 rounded-[4px] bg-paper">
              {r.to !== null && (
                <div
                  className={`absolute inset-y-0 rounded-[4px] ${r.kind === "stt" ? "bg-rule-2" : r.kind === "reply" ? "bg-ink-2/50" : "bg-ink-2"}`}
                  style={{ left: x(r.from), width: `calc(${x(r.to)} - ${x(r.from)})` }}
                />
              )}
              {speakAt !== null && <div className="absolute -inset-y-1 w-0.5 rounded-full bg-accent" style={{ left: x(speakAt) }} />}
            </div>
            <span className="readout text-right text-xs">{r.to === null ? "-" : `${Math.round(r.to)} ms`}</span>
          </div>
        ))}
      </div>
      <figcaption className="mt-2 text-xs text-ink-2">
        {speakAt === null ? (
          "waiting for the reply"
        ) : (
          <>
            <span className="text-accent">{turn.speechStartMs !== null ? "speaking started" : "could start speaking"}</span> at{" "}
            <span className="readout">{Math.round(speakAt)} ms</span>
            {turn.mode === "stream" && turn.doneMs !== null && turn.firstSentenceMs !== null && (
              <>, {Math.round(turn.doneMs - turn.firstSentenceMs)} ms before the reply was finished</>
            )}
          </>
        )}
      </figcaption>
    </figure>
  );
}
