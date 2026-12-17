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

  return (
    <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
      <Panel title="past calls" right={<button className="text-xs text-muted underline" onClick={load}>refresh</button>}>
        {error && <ErrorState error={error} onRetry={load} />}
        {!calls && !error && <Skeleton rows={4} />}
        {calls?.length === 0 && <Empty title="no calls yet">Make a live call: it shows up here when it ends.</Empty>}
        <ul className="divide-y divide-rule">
          {calls?.map((c) => (
            <li key={c.id}>
              <button onClick={() => show(c.id)} className={`w-full px-1 py-2 text-left text-sm ${open?.id === c.id ? "bg-paper-3" : ""}`}>
                <span className="flex items-center justify-between gap-2">
                  <span>
                    {c.customer} <span className="text-muted">· {c.awb}</span>
                  </span>
                  <Tag tone={TONE[c.outcome] ?? "neutral"}>{c.outcome.toLowerCase().replace("_", " ")}</Tag>
                </span>
                <span className="readout block text-xs text-muted">
                  {new Date(c.started_at).toLocaleString()} · {c.turns} turns
                  {c.median_answer_ms !== null && ` · answers in ~${Math.round(c.median_answer_ms + 400)} ms`}
                  {c.interruptions > 0 && ` · cut in ${c.interruptions}×`} · ${c.cost_usd.toFixed(4)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title={open ? `call ${open.id}` : "transcript"}>
        {!open && <Empty title="pick a call">Its transcript, tools and timings show here.</Empty>}
        {open && (
          <ol className="space-y-3">
            {open.lines.map((l) => (
              <li
                key={l.n}
                className={`max-w-[90%] rounded-[10px] border px-3 py-2 text-sm ${l.who === "customer" ? "ml-auto border-rule-2 bg-paper" : "border-rule bg-paper-3"}`}
              >
                <span className="mb-1 block text-xs text-muted">
                  {l.who}
                  {l.tools.length > 0 && ` · tools: ${l.tools.map((t) => `${t.ok ? "" : "✗"}${t.name}`).join(", ")}`}
                  {l.timings?.endpoint_wait_ms ? ` · first sound ${Math.round(l.timings.endpoint_wait_ms + (l.timings.first_audio_ms ?? 0))} ms` : ""}
                </span>
                {l.heard === null ? (
                  l.text
                ) : (
                  <>
                    {l.heard}
                    <span className="mx-1 rounded bg-accent px-1 text-xs text-paper">✂ cut in</span>
                    {l.text.startsWith(l.heard) && <span className="text-muted line-through">{l.text.slice(l.heard.length)}</span>}
                  </>
                )}
              </li>
            ))}
          </ol>
        )}
      </Panel>
    </div>
  );
}
