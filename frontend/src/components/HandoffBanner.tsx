// The strip on top of both call tabs when the page came from Continuity (?job=<id>): who we call, about what,
// and every confirmation the agent has recorded so far (each one is also posted back to Continuity).
import { type Confirmation, confirmationLabel, type HandoffJob } from "../lib/handoff";

export function HandoffBanner({ job, error, confirmations }: { job: HandoffJob | null; error?: string | null; confirmations?: Confirmation[] }) {
  if (error) return <p className="border-l border-error py-1 pl-4 text-error">{error}</p>;
  if (!job) return null;
  const list = confirmations ?? job.confirmations;
  const who = [job.contact.name, job.contact.company].filter(Boolean).join(", ");
  return (
    <section aria-label="Continuity follow-up" className="flex flex-col gap-3 border-l border-select py-1 pl-4">
      <p className="leading-snug">
        <span className="font-medium">Continuity follow-up</span> <span className="text-muted">· {job.load_id} · {who}</span>
        <span className="block text-muted">{job.ask}</span>
      </p>
      {list.length > 0 && (
        <ul aria-label="Confirmations" className="flex flex-col gap-1">
          {list.map((c, i) => (
            <li key={i} title={`"${c.quote}"`}>
              {confirmationLabel(c)} <span className="text-muted">· “{c.quote}”</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
