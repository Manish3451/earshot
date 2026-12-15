export type Mode = "stream" | "full";

export type ServerTimings = {
  mode: Mode;
  model: string;
  simulated: boolean;
  ttft_ms: number | null;
  first_sentence_ms: number | null;
  total_ms: number;
  sentences: number;
  chars: number;
  speak_at_ms: number | null;
};

/** Everything measured in the browser is relative to the moment the turn was sent. */
export type Turn = {
  id: number;
  text: string;
  mode: Mode;
  reply: string;
  sentences: string[];
  sttMs: number | null; // you stopped speaking -> final transcript (voice input only)
  firstWordMs: number | null;
  firstSentenceMs: number | null;
  speechStartMs: number | null; // the browser actually started talking
  doneMs: number | null;
  server: ServerTimings | null;
  error: string | null;
};

export type Summary = { n: number; p50: number | null; p95: number | null; max: number | null };

export type ModelResult = {
  model: string;
  simulated: boolean;
  errors: number;
  ttft_ms: Summary;
  first_sentence_ms: Summary;
  full_reply_ms: Summary;
  saved_ms: Summary;
  checks: Record<string, number>;
  all_checks: number;
  rows: { id: string; prompt?: string; reply?: string; error?: string; checks?: Record<string, boolean> }[];
};

export type Results = {
  results: { finished_at: string; prompts: number; cost_usd: number; models: ModelResult[] } | null;
  splitter: { cases: number; all_chunkings_correct: number; rows: { text: string; expected: string[]; got: string[]; chunkings_correct: number; of: number }[] } | null;
  load: {
    model: string;
    simulated: boolean;
    levels: { sessions: number; turns_each: number; errors: number; first_sentence_ms: Summary; server_first_sentence_ms: Summary }[];
  } | null;
};
