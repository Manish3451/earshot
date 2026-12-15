import { Panel } from "../components/ui";

const PATH = [
  { n: "listen", d: "the browser turns your voice into text (Web Speech API)" },
  { n: "send", d: "one WebSocket message: the text and the mode" },
  { n: "stream", d: "the model's words arrive a few at a time" },
  { n: "split", d: "a sentence is released the moment it ends (. ! ? or ।)" },
  { n: "speak", d: "the browser reads each sentence aloud as it arrives" },
];

export default function HowItWorks() {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Panel title="one turn, as a path" grid className="lg:col-span-2">
        <ol className="grid gap-3 md:grid-cols-5">
          {PATH.map((s, i) => (
            <li key={s.n} className={`rounded-[10px] border bg-paper p-3 ${i === 3 ? "border-accent" : "border-rule-2"}`}>
              <div className={`readout ${i === 3 ? "text-accent" : "text-ink"}`}>{s.n}</div>
              <p className="mt-1 text-sm text-ink-2">{s.d}</p>
            </li>
          ))}
        </ol>
      </Panel>
      <Panel title="why sentences, not words">
        <p className="text-sm text-ink-2">
          A speech engine needs a whole phrase to sound natural; reading word by word sounds broken. Waiting for the whole reply sounds natural but leaves silence. A sentence is the smallest piece that
          sounds right, so the first one is the earliest moment speech can honestly start.
        </p>
      </Panel>
      <Panel title="why a WebSocket">
        <p className="text-sm text-ink-2">
          One turn is dozens of small messages both ways. A WebSocket keeps one connection open for the whole conversation, so there is no new request per piece, and the server can keep this session's
          short memory (the last four exchanges) next to the connection.
        </p>
      </Panel>
      <Panel title="honest limits" className="lg:col-span-2">
        <ul className="list-disc space-y-2 pl-5 text-sm text-ink-2">
          <li>Speech to text and text to speech are the browser's own. Quality and Hindi voices depend on your browser and system; Firefox has no speech recognition.</li>
          <li>Without a key the server runs a simulated model with scripted replies and fixed delays. Its timings test the plumbing, never a model.</li>
          <li>Latency in the browser includes your network; the server's own timings are shown next to it in the eval.</li>
        </ul>
      </Panel>
    </div>
  );
}
