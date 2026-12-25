// What to call about, shared by the live call and the text call:
//   case (4 jobs) ─► customer (that case's demo records) ─► model (who thinks) ─► optional: your instructions + tools
// The backend wraps your instructions in its fixed rules (backend/app/rescue/cases.py, with_instructions):
// text can change WHAT the agent tries, never what it is allowed to do.
import { type ReactNode, useEffect, useState } from "react";
import { api } from "../lib/api";
import { useHandoffJob } from "../lib/handoff";
import type { CaseInfo } from "../lib/useLiveCall";

export type CaseRow = CaseInfo & { tools: string[]; records: { ref: string; name: string; line: string }[] };
export type Voice = "female" | "male" | "us_female" | "us_male" | "us_female_2" | "us_male_2" | "uk_female" | "uk_male";
export type StartMsg = { awb: string; case: string; model?: string; voice?: Voice; instructions?: string; tools?: string[] };
// Who speaks. Maya 2: Hindi + English (the server writes the Hindi forms to match). Kokoro-82M: American English,
// and the whole call switches to English (backend/app/rescue/agent.py, ENGLISH_VOICES).
export const VOICES: { id: Voice; label: string; persona: string; model: string }[] = [
  { id: "female", label: "Female · Hindi + English", persona: "Meera", model: "Maya 2 · Nivedita" },
  { id: "male", label: "Male · Hindi + English", persona: "Kabir", model: "Maya 2 · Abhay" },
  { id: "us_female", label: "Female · US English", persona: "Ava", model: "Kokoro · Heart" },
  { id: "us_male", label: "Male · US English", persona: "Michael", model: "Kokoro · Michael" },
  { id: "us_female_2", label: "Female · US English", persona: "Bella", model: "Kokoro · Bella" },
  { id: "us_male_2", label: "Male · US English", persona: "Ryan", model: "Kokoro · Fenrir" },
  { id: "uk_female", label: "Female · UK English", persona: "Emma", model: "Kokoro · Emma" },
  { id: "uk_male", label: "Male · UK English", persona: "George", model: "Kokoro · George" },
];
export type ModelRow = { id: string; label: string; price: string; tested: boolean };

const MAX = 1500; // backend MAX_PROMPT
const EXAMPLE: Record<string, string> = {
  failed_delivery: "Apologise for the missed delivery first. If they pick tomorrow, promise nothing about the exact hour.",
  cod_confirm: "If they hesitate about cash, suggest the payment link and say it is safe. Keep it under 4 replies.",
  address_fix: "Ask for the floor and the colour of the gate too, and put both in the landmark.",
  clinic_reminder: "Remind them to bring their old prescription and to come 10 minutes early.",
  free_talk: "Be a big cricket fan who loves Mumbai street food, and tease me a little.",
  freight_followup: "If they push back on the amount, ask how many hours they were at the receiver before anything else.",
};
const TOOL_LABEL: Record<string, string> = {
  get_slots: "Look up slots",
  reschedule: "Rebook",
  update_address: "Fix address",
  mark_refused: "Record refusal",
  notify_driver: "Note to driver",
  confirm_cod: "Confirm cash",
  send_payment_link: "Payment link",
  get_doctor_slots: "Look up doctor hours",
  record_confirmation: "Record confirmation",
  schedule_callback: "Schedule callback",
  confirm_appointment: "Confirm",
  move_appointment: "Move",
  cancel_appointment: "Cancel",
};

export function useCaseSetup() {
  const [cases, setCases] = useState<CaseRow[]>([]);
  const [caseId, setCaseId] = useState("failed_delivery");
  const [ref, setRef] = useState("AWB1001");
  const [instructions, setInstructions] = useState("");
  const [off, setOff] = useState<string[]>([]); // tools you unticked
  const [models, setModels] = useState<ModelRow[]>([]); // the server's fixed list (backend/app/adapters.py)
  const [model, setModel] = useState("keyword");
  const [voice, setVoice] = useState<Voice>("female");
  const handoff = useHandoffJob(); // opened from Continuity (?job=<id>): that job, else null

  useEffect(() => {
    // A freight follow-up only makes sense with a job from Continuity: hide the case until one exists.
    api<CaseRow[]>("/api/rescue/cases").then((all) => setCases(all.filter((x) => x.kind !== "freight" || x.records.length > 0)), () => setCases([]));
    api<{ models: ModelRow[]; default: string }>("/api/rescue/brain").then(
      (b) => {
        setModels(b.models);
        setModel(b.default);
      },
      () => setModels([]),
    );
  }, []);
  const keywordBrain = model === "keyword";

  // From Continuity: preselect the freight case, this job and the US voice, so the user only presses Start.
  const job = handoff.job;
  useEffect(() => {
    if (!job) return;
    setCases((all) => {
      const row = { ref: job.job_id, name: job.contact.name, line: `${job.load_id} · ${job.exception_code}` };
      return all.map((x) => (x.id === "freight_followup" && !x.records.some((r) => r.ref === job.job_id) ? { ...x, records: [row, ...x.records] } : x));
    });
    setCaseId("freight_followup");
    setRef(job.job_id);
    setVoice("us_female");
  }, [job, cases.length]);

  const picked = cases.find((x) => x.id === caseId);
  const chooseCase = (id: string) => {
    setCaseId(id);
    setRef(cases.find((x) => x.id === id)?.records[0]?.ref ?? "");
    setOff([]);
  };
  const toggleTool = (t: string) => setOff((o) => (o.includes(t) ? o.filter((x) => x !== t) : [...o, t]));
  const start = (): StartMsg => {
    const text = instructions.trim();
    const base = { awb: ref, case: caseId, model, voice };
    if (!text) return base;
    return { ...base, instructions: text, tools: (picked?.tools ?? []).filter((t) => !off.includes(t)) };
  };
  return { cases, picked, caseId, ref, setRef, chooseCase, models, model, setModel, voice, setVoice, instructions, setInstructions, off, toggleTool, start, keywordBrain, handoff };
}

type Setup = ReturnType<typeof useCaseSetup>;

// The live call's setup page: the case as a list of options, then customer and brain, then
// the optional instructions, always open. The text call keeps the compact SetupBar below.
const SHORT: Record<string, string> = {
  failed_delivery: "Rebook, address, refusal",
  cod_confirm: "Cash or payment link",
  address_fix: "Address and landmark",
  clinic_reminder: "Confirm, move, cancel",
  free_talk: "Chat, news, Hindi or English",
  freight_followup: "Detention, POD, callback",
};

export function SetupForm({ setup, disabled }: { setup: Setup; disabled: boolean }) {
  const { cases, caseId, chooseCase, picked, ref, setRef, models, model, setModel, voice, setVoice } = setup;
  const m = models.find((x) => x.id === model);
  return (
    <div className="flex flex-col gap-7">
      <fieldset className="flex flex-col gap-2" disabled={disabled}>
        <legend className="mb-3 font-medium">What is the call about?</legend>
        {(cases.length ? cases : [{ id: "failed_delivery", title: "Failed delivery" }]).map((x) => (
          <label
            key={x.id}
            className="field-lg choice"
          >
            <input type="radio" name="call-case" checked={x.id === caseId} onChange={() => chooseCase(x.id)} />
            <span className="flex-1">{x.title}</span>
            <span className="text-right text-[13px] text-muted max-sm:hidden">{SHORT[x.id] ?? ""}</span>
          </label>
        ))}
      </fieldset>
      <div className="grid gap-3.5 sm:grid-cols-2">
        {picked?.kind !== "chat" && (
        <div className="flex min-w-0 flex-col gap-2">
          <label htmlFor="call-awb" className="font-medium">
            Customer
          </label>
          <select id="call-awb" className="field-lg" value={ref} onChange={(e) => setRef(e.target.value)} disabled={disabled}>
            {(picked?.records ?? [{ ref: "AWB1001", name: "Rahul Verma", line: "" }]).map((r) => (
              <option key={r.ref} value={r.ref}>
                {r.name} · {r.ref}
              </option>
            ))}
          </select>
        </div>
        )}
        <div className={`flex min-w-0 flex-col gap-2 ${picked?.kind === "chat" ? "sm:col-span-2" : ""}`}>
          <label htmlFor="call-model" className="font-medium">
            Brain
          </label>
          <select id="call-model" className="field-lg" value={model} onChange={(e) => setModel(e.target.value)} disabled={disabled}>
            {(models.length ? models : [{ id: "keyword", label: "Keyword rules (free, no AI)" }]).map((x) => (
              <option key={x.id} value={x.id}>
                {x.label}
              </option>
            ))}
          </select>
          {m && <span className="text-[13px] text-muted">{m.id === "keyword" ? "Free · fixed sentences, no AI" : `${m.price} per M tokens${m.tested ? " · tested" : " · not tested on our calls yet"}`}</span>}
        </div>
      </div>
      {picked?.kind === "chat" && model === "keyword" && (
        <p className="-mt-3 text-error">Free talk needs an AI brain: the keyword rules only know fixed sentences. Pick a model above.</p>
      )}
      <fieldset className="flex flex-col gap-2" disabled={disabled}>
        <legend className="mb-2 font-medium">Voice</legend>
        <div className="grid gap-3.5 sm:grid-cols-2">
          {VOICES.map((v) => (
            <label
              key={v.id}
              className="field-lg choice"
            >
              <input type="radio" name="call-voice" checked={v.id === voice} onChange={() => setVoice(v.id)} />
              <span className="flex-1">{v.label}</span>
              {picked?.kind === "chat" && <span className="text-[13px] text-muted">{v.persona}</span>}
            </label>
          ))}
        </div>
      </fieldset>
      <Instructions setup={setup} disabled={disabled} plain />
    </div>
  );
}

// One labelled row: case · customer · model. Then the optional instructions underneath.
export function SetupBar({ setup, disabled }: { setup: Setup; disabled: boolean }) {
  const { cases, picked, caseId, ref, setRef, chooseCase, models, model, setModel } = setup;
  const m = models.find((x) => x.id === model);
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <SetupField label="Case" htmlFor="call-case">
          <select id="call-case" className="field" value={caseId} onChange={(e) => chooseCase(e.target.value)} disabled={disabled}>
            {(cases.length ? cases : [{ id: "failed_delivery", title: "Failed delivery" }]).map((x) => (
              <option key={x.id} value={x.id}>
                {x.title}
              </option>
            ))}
          </select>
        </SetupField>
        <SetupField label="Customer" htmlFor="call-awb">
          <select id="call-awb" className="field" value={ref} onChange={(e) => setRef(e.target.value)} disabled={disabled}>
            {(picked?.records ?? [{ ref: "AWB1001", name: "Rahul Verma", line: "" }]).map((r) => (
              <option key={r.ref} value={r.ref}>
                {r.name} · {r.ref}
              </option>
            ))}
          </select>
        </SetupField>
        <SetupField label="Model" htmlFor="call-model" note={m ? (m.id === "keyword" ? "Free · fixed sentences, no AI" : `${m.price} per M tokens${m.tested ? "" : " · not tested on our calls yet"}`) : undefined}>
          <select id="call-model" className="field" value={model} onChange={(e) => setModel(e.target.value)} disabled={disabled}>
            {(models.length ? models : [{ id: "keyword", label: "Keyword rules (free, no AI)" }]).map((x) => (
              <option key={x.id} value={x.id}>
                {x.label}
              </option>
            ))}
          </select>
        </SetupField>
      </div>
      <Instructions setup={setup} disabled={disabled} />
    </div>
  );
}

function SetupField({ label, htmlFor, note, children }: { label: string; htmlFor: string; note?: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={htmlFor} className="text-[13px] text-muted">
        {label}
      </label>
      {children}
      {note && <span className="truncate text-[13px] text-muted">{note}</span>}
    </div>
  );
}

function Instructions({ setup, disabled, plain }: { setup: Setup; disabled: boolean; plain?: boolean }) {
  const { picked, caseId, instructions, setInstructions, off, toggleTool, keywordBrain } = setup;
  const on = instructions.trim().length > 0;
  const body = (
      <div className={`flex flex-col gap-3 ${plain ? "" : "mt-3"}`}>
        <label className={plain ? "font-medium" : "sr-only"} htmlFor="case-instructions">
          Your instructions {plain && <span className="font-normal text-muted">(optional: replaces the case's built-in steps)</span>}
        </label>
        <textarea
          id="case-instructions"
          className={`${plain ? "field-lg" : "field"} min-h-28 resize-y`}
          maxLength={MAX}
          value={instructions}
          disabled={disabled}
          placeholder={`For example: ${EXAMPLE[caseId] ?? EXAMPLE.failed_delivery}`}
          onChange={(e) => setInstructions(e.target.value)}
        />
        <div className="flex flex-wrap items-start justify-between gap-2 text-[13px] text-muted">
          <span>
            {picked?.kind === "chat"
              ? "Always on top: news only from a live search, never invented; no medical, legal or money advice."
              : "Always on top: check who answered, never promise before a tool says yes, never invent, hand over when unsure."}
          </span>
          <span>
            {instructions.length}/{MAX}
          </span>
        </div>
        {on && (
          <fieldset className="flex flex-wrap gap-x-4 gap-y-2" disabled={disabled}>
            <legend className="mb-1.5 text-[13px] text-muted">The agent may use (untick to take a tool away; it can always end the call or hand over):</legend>
            {(picked?.tools ?? []).map((t) => (
              <label key={t} className="flex min-h-9 items-center gap-2">
                <input type="checkbox" checked={!off.includes(t)} onChange={() => toggleTool(t)} />
                {TOOL_LABEL[t] ?? t}
              </label>
            ))}
          </fieldset>
        )}
        {on && keywordBrain && (
          <p className="text-error">The keyword rules cannot read instructions: they follow the case's own script. Pick an AI model above.</p>
        )}
      </div>
  );
  if (plain) return body;
  return (
    <details className="border-t border-rule pt-4" open={on || undefined}>
      <summary className="cursor-pointer font-medium">
        Your instructions <span className="font-normal text-muted">(optional: replaces the case's built-in steps)</span>
      </summary>
      {body}
    </details>
  );
}
