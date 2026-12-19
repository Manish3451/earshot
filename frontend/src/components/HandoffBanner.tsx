// The strip on top of both call tabs when the page came from Continuity (?job=<id>): who we call, about what,
// and every confirmation the agent has recorded so far (each one is also posted back to Continuity).
import { type Confirmation, confirmationLabel, type HandoffJob } from "../lib/handoff";

export function HandoffBanner({ job, error, confirmations }: { job: HandoffJob | null; error?: string | null; confirmations?: Confirmation[] }) {
  if (error) return <p className="rounded-[12px] bg-paper-2 px-4 py-3 text-sm text-error">{error}</p>;
  if (!job) return null;
  const list = confirmations ?? job.confirmations;
  const who = [job.contact.name, job.contact.company].filter(Boolean).join(", ");
  return (
    <section aria-label="Continuity follow-up" className="flex flex-col gap-2 rounded-[14px] bg-accent-soft px-4 py-3 text-sm text-[#2f4a3b]">
      <p className="leading-snug">
        <span className="font-medium">Continuity follow-up</span> · {job.load_id} · {who} · <span className="text-ink-2">{job.ask}</span>
      </p>
      {list.length > 0 && (
        <ul aria-label="Confirmations" className="flex flex-wrap gap-2">
          {list.map((c, i) => (
            <li key={i} title={`"${c.quote}"`} className="rounded-full bg-paper px-3 py-1 text-xs text-ink shadow-[inset_0_0_0_1px_var(--color-rule-2)]">
              {confirmationLabel(c)} <span className="text-muted">· “{c.quote}”</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
