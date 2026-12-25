// Past calls, from the call log (backend/app/calllog.py): a list on the left, one call's transcript on the right.
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Empty, ErrorState, Panel, Skeleton, Tag } from "../components/ui";

type Call = {
  id: string;
  started_at: string;
  ended_at: string | null;
  awb: string;
  customer: string;
  brain: string;
  outcome: string;
  turns: number;
  cost_usd: number;
  interruptions: number;
  median_answer_ms: number | null;
};
type Line = { n: number; who: "customer" | "agent"; text: string; heard: string | null; tools: { name: string; ok: boolean }[]; timings: Record<string, number> | null };

const TONE: Record<string, "good" | "bad" | "warn" | "neutral"> = {
  RESCHEDULED: "good",
  REFUSED: "bad",
  ESCALATED: "warn",
  NO_RESULT: "neutral",
  IN_PROGRESS: "neutral",
};

export default function Calls() {
  const [calls, setCalls] = useState<Call[] | null>(null);
  const [open, setOpen] = useState<(Call & { lines: Line[] }) | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => api<Call[]>("/api/calls").then(setCalls, (e: Error) => setError(e.message));
  useEffect(() => void load(), []);
  const show = (id: string) => api<Call & { lines: Line[] }>(`/api/calls/${id}`).then(setOpen, (e: Error) => setError(e.message));

  const word = (o: string) => o.charAt(0) + o.slice(1).toLowerCase().replace(/_/g, " "); // "NO_RESULT" ─► "No result"

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-wrap items-end justify-between gap-6">
        <div>
          <h1>Past calls</h1>
          <p className="mt-1 text-muted">Every live call, with its words, tools and timings, once it ends.</p>
        </div>
        <button type="button" className="btn btn--secondary" onClick={load}>
          Refresh
        </button>
      </header>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <Panel title="Calls" right={calls?.length ? <span className="text-[13px] text-muted">{calls.length}</span> : undefined}>
          {error && <ErrorState error={error} onRetry={load} />}
          {!calls && !error && <Skeleton rows={4} />}
          {calls?.length === 0 && <Empty title="No calls yet">Make a live call: it shows up here when it ends.</Empty>}
          <ul className="-mx-2 divide-y divide-rule">
            {calls?.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => show(c.id)}
                  aria-current={open?.id === c.id || undefined}
                  className={`w-full cursor-pointer rounded-[var(--radius-btn)] px-2 py-3 text-left hover:bg-paper-3 ${open?.id === c.id ? "bg-paper-3" : ""}`}
                >
                  <span className="flex items-baseline justify-between gap-3">
                    <span className="min-w-0 truncate">
                      {c.customer} <span className="text-muted">· {c.awb}</span>
                    </span>
                    <Tag tone={TONE[c.outcome] ?? "neutral"}>{word(c.outcome)}</Tag>
                  </span>
                  <span className="readout mt-0.5 block">
                    {new Date(c.started_at).toLocaleString()} · {c.turns} turns
                    {c.median_answer_ms !== null && ` · answers in ~${Math.round(c.median_answer_ms + 400)} ms`}
                    {c.interruptions > 0 && ` · cut in ${c.interruptions}×`} · ${c.cost_usd.toFixed(4)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title={open ? `Call ${open.id}` : "Transcript"}>
          {!open && <Empty title="Pick a call">Its transcript, tools and timings show here.</Empty>}
          {open && (
            <ol className="flex flex-col gap-4">
              {open.lines.map((l) => (
                <li key={l.n} className="grid grid-cols-[72px_minmax(0,1fr)] gap-4 max-sm:grid-cols-[60px_minmax(0,1fr)] max-sm:gap-3">
                  <span className="text-muted">{l.who === "customer" ? "Customer" : "Agent"}</span>
                  <span className="hi min-w-0">
                    {l.heard === null ? (
                      l.text
                    ) : (
                      <>
                        {l.heard}
                        {l.text.startsWith(l.heard) && <span className="text-muted line-through decoration-rule-2">{l.text.slice(l.heard.length)}</span>}
                        <span className="readout block">Cut in: the agent stopped and kept only what was heard.</span>
                      </>
                    )}
                    {(l.tools.length > 0 || l.timings?.endpoint_wait_ms) && (
                      <span className="readout block">
                        {l.tools.length > 0 && `Tools: ${l.tools.map((t) => `${t.ok ? "" : "✗ "}${t.name}`).join(", ")}`}
                        {l.tools.length > 0 && l.timings?.endpoint_wait_ms ? " · " : ""}
                        {l.timings?.endpoint_wait_ms ? `First sound ${Math.round(l.timings.endpoint_wait_ms + (l.timings.first_audio_ms ?? 0))} ms` : ""}
                      </span>
                    )}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </Panel>
      </div>
    </div>
  );
}
