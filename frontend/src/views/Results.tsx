import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CHART, Empty, ErrorState, Figure, Panel, pct, Skeleton, Tag } from "../components/ui";
import { api } from "../lib/api";
import type { Results as R } from "../types";

const ms = (v: number | null | undefined) => (v === null || v === undefined ? "-" : `${Math.round(v)} ms`);

export default function Results() {
  const [data, setData] = useState<R | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    setError(null);
    api<R>("/api/results").then(setData, (e: Error) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  if (error) return <ErrorState error={error} onRetry={load} />;
  if (!data) return <Skeleton rows={8} />;
  const { results, splitter, load: lt } = data;
  const chart = results?.models.map((m) => ({
    model: m.model.split("/").pop(),
    "first sentence": Math.round(m.first_sentence_ms.p50 ?? 0),
    "full reply": Math.round(m.full_reply_ms.p50 ?? 0),
  }));

  return (
    <div className="space-y-5">
      {results ? (
        <>
          <p className="max-w-[72ch] text-sm text-ink-2">
            {results.prompts} prompts in Hinglish, Hindi and English, each streamed once per model; the same stream gives both answers. Total cost ${results.cost_usd.toFixed(4)}.
          </p>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {results.models.map((m) => (
              <Figure key={m.model} label={`${m.model.split("/").pop()}, time saved p50`} value={ms(m.saved_ms.p50)} hint={`first sentence ${ms(m.first_sentence_ms.p50)}`} signal />
            ))}
          </div>
          <div className="grid gap-5 lg:grid-cols-2">
            <Panel title="when the speaker could start, median">
              <div className="h-60">
                <ResponsiveContainer>
                  <BarChart data={chart} margin={{ left: 0 }} barGap={2}>
                    <CartesianGrid stroke={CHART.grid} vertical={false} />
                    <XAxis dataKey="model" tick={CHART.tick} stroke={CHART.grid} />
                    <YAxis tick={CHART.tick} stroke={CHART.grid} unit=" ms" width={64} />
                    <Tooltip {...CHART.tooltip} cursor={{ fill: "var(--color-paper-3)" }} />
                    <Legend wrapperStyle={{ fontSize: 12, color: "var(--color-ink-2)" }} />
                    <Bar dataKey="first sentence" fill={CHART.signal} radius={[3, 3, 0, 0]} isAnimationActive={false} />
                    <Bar dataKey="full reply" fill={CHART.muted} fillOpacity={0.6} radius={[3, 3, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
            <Panel title="every model">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[520px] text-sm">
                  <thead>
                    <tr className="text-left text-xs text-muted">
                      {["model", "first token p50", "first sentence p50 / p95", "full reply p50 / p95", "voice rules met"].map((h) => (
                        <th key={h} className="py-2 font-normal">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="readout">
                    {results.models.map((m) => (
                      <tr key={m.model} className="border-t border-rule">
                        <td className="py-2 text-ink">{m.model}</td>
                        <td>{ms(m.ttft_ms.p50)}</td>
                        <td>
                          {ms(m.first_sentence_ms.p50)} / {ms(m.first_sentence_ms.p95)}
                        </td>
                        <td>
                          {ms(m.full_reply_ms.p50)} / {ms(m.full_reply_ms.p95)}
                        </td>
                        <td>{pct(m.all_checks, 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-xs text-muted">Voice rules: same script as the question, at most 3 sentences and 60 words, no markdown, no emoji. p95 of 20 samples is the second slowest one: read it as rough.</p>
            </Panel>
          </div>
        </>
      ) : (
        <Empty title="the model comparison has not been run yet">
          It needs an OpenRouter key in <span className="readout">.env</span>, then <span className="readout">uv run python -m eval.run_eval</span>: 20 prompts on 3 models, 60 short calls, about $0.01.
        </Empty>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="sentence splitter" right={splitter && <Tag tone="neutral">{`${splitter.all_chunkings_correct} of ${splitter.cases} cases`}</Tag>}>
          {splitter ? (
            <>
              <p className="mb-3 text-sm text-ink-2">Each case is streamed in 20 different random chunkings, like real tokens. A case counts only if every chunking gives the right sentences.</p>
              <ul className="space-y-1.5">
                {splitter.rows.map((r) => (
                  <li key={r.text} className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-2 text-sm">
                    <span className={`readout text-xs ${r.chunkings_correct === r.of ? "text-success" : "text-error"}`}>{r.chunkings_correct === r.of ? "right" : "wrong"}</span>
                    <span className="readout break-words text-xs">{r.text.replace("\n", " / ")}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="text-sm text-ink-2">
              Run <span className="readout">uv run python -m eval.splitter_eval</span>.
            </p>
          )}
        </Panel>
        <Panel title="load test" right={lt?.simulated && <Tag tone="warn">simulated model</Tag>}>
          {lt ? (
            <>
              <p className="mb-3 text-sm text-ink-2">
                Many sessions at once, each doing {lt.levels[0]?.turns_each} turns. The simulated model’s delay is fixed, so growth here is the server’s own overhead. Client and server shared one laptop.
              </p>
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted">
                    {["sessions at once", "first sentence p50", "p95", "errors"].map((h) => (
                      <th key={h} className="py-2 font-normal">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="readout">
                  {lt.levels.map((l) => (
                    <tr key={l.sessions} className="border-t border-rule">
                      <td className="py-2 text-ink">{l.sessions}</td>
                      <td>{ms(l.first_sentence_ms.p50)}</td>
                      <td>{ms(l.first_sentence_ms.p95)}</td>
                      <td>{l.errors}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : (
            <p className="text-sm text-ink-2">
              Start the server, then run <span className="readout">uv run python -m eval.load_test</span>.
            </p>
          )}
        </Panel>
      </div>
    </div>
  );
}
