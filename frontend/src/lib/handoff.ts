// Continuity handoff: the page was opened as /?job=<id> from Continuity's "Call with Earshot" button.
//   ?job=<id> ─► GET /api/handoff/jobs/<id> ─► banner + case "freight_followup" preselected (CaseSetup.tsx)
// Backend: backend/app/handoff/ (routes.py, store.py). Confirmations then arrive in the call's "dms" messages.
import { useEffect, useState } from "react";
import { api } from "./api";

export type Confirmation = { type: string; value: Record<string, unknown>; quote: string };
export type HandoffJob = {
  job_id: string;
  load_id: string;
  exception_code: string;
  broker: string;
  contact: { name: string; company?: string; phone?: string };
  ask: string;
  allowed: string[];
  status: "waiting" | "in_call" | "ended";
  confirmations: Confirmation[];
};

export const jobIdFromUrl = () => new URLSearchParams(location.search).get("job");

export function useHandoffJob() {
  const [job, setJob] = useState<HandoffJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const id = jobIdFromUrl();
    if (!id) return;
    api<HandoffJob>(`/api/handoff/jobs/${encodeURIComponent(id)}`).then(setJob, (e: Error) => setError(`Follow-up ${id}: ${e.message}`));
  }, []);
  return { job, error };
}

// "DETENTION_ACCEPTED" + {amount: 300} ─► "Detention accepted · $300"
export function confirmationLabel(c: Confirmation): string {
  const name = c.type.charAt(0) + c.type.slice(1).toLowerCase().replace(/_/g, " ");
  const v = c.value ?? {};
  const detail = v.amount !== undefined ? `$${v.amount}` : (v.by ?? v.when ?? v.reason ?? "");
  return detail ? `${name} · ${String(detail)}` : name;
}
