// The one decorative thing in Earshot: a thin line that looks like speech (bursts of wiggle, quiet gaps).
// Used under the login heading, in the live call indicator and above the live words. Same maths as the site's hero line.

import type { ReactNode } from "react";

type Seg = [share: number, loudness: number];
const SPEECH: Seg[] = [[0.18, 0.9], [0.05, 0.05], [0.24, 0.6], [0.06, 0.05], [0.2, 1.0], [0.05, 0.05], [0.22, 0.7]];
const LONG: Seg[] = [[0.1, 0.8], [0.03, 0.04], [0.12, 0.6], [0.04, 0.04], [0.14, 0.9], [0.03, 0.04], [0.1, 0.7], [0.05, 0.04], [0.12, 1.0], [0.03, 0.04], [0.14, 0.7], [0.1, 0.5]];

function wavePath(w: number, h: number, phase: number, segs: Seg[], step = 1.5) {
  const total = segs.reduce((a, [s]) => a + s, 0);
  let acc = 0;
  const bounds = segs.map(([share, loud]) => {
    const b = [(acc / total) * w, ((acc + share) / total) * w, loud] as const;
    acc += share;
    return b;
  });
  const pts: string[] = [];
  for (let x = 0; x <= w; x += step) {
    let amp = 0;
    for (const [a, b, loud] of bounds) if (a <= x && x <= b) amp = loud * Math.sin((Math.PI * (x - a)) / Math.max(1, b - a)) ** 0.8;
    const jitter = 0.65 + 0.35 * Math.sin(x * 0.11 + phase) * Math.sin(x * 0.037 + 1.3);
    pts.push(`${x.toFixed(1)},${(h / 2 + amp * jitter * (h / 2 - 1.5) * Math.sin(x * 0.55 + phase)).toFixed(1)}`);
  }
  return "M" + pts.join(" L");
}

const KINDS = {
  short: [360, 28, wavePath(360, 28, 2.3, SPEECH)], // the site's hero line
  mini: [120, 24, wavePath(120, 24, 1.1, SPEECH)], // login
  long: [1200, 40, wavePath(1200, 40, 4.1, LONG)], // above the live words: stretches to its container
} as const;

/** The signature line. */
export function Wave({ kind = "short", quiet = false, className = "" }: { kind?: keyof typeof KINDS; quiet?: boolean; className?: string }) {
  const [w, h, d] = KINDS[kind];
  return (
    <svg className={`wave ${quiet ? "wave--quiet" : ""} ${className}`} viewBox={`0 0 ${w} ${h}`} width={kind === "long" ? "100%" : w} height={kind === "long" ? 32 : h} preserveAspectRatio="none" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

// The live indicator: 88 px of periodic wiggle seen through a 44 px window, sliding (index.css, .pulse).
const PULSE_D = (() => {
  const pts: string[] = [];
  for (let i = 0; i <= 176; i++) {
    const x = i * 0.5;
    const amp = 0.25 + 0.75 * Math.abs(Math.sin(((Math.PI * x) / 44) * 2));
    pts.push(`${x.toFixed(1)},${(8 + amp * 6 * Math.sin((x * 2 * Math.PI) / 5.5)).toFixed(1)}`);
  }
  return "M" + pts.join(" L");
})();

/** Dot + moving line + words. state: "live" moves, "still" is gold but still, "off" is grey. */
export function LiveMark({ state, children }: { state: "live" | "still" | "off" | "error"; children?: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2.5 whitespace-nowrap text-muted">
      <span className={`live-dot ${state === "off" ? "is-off" : state === "error" ? "is-error" : ""}`} />
      {state !== "error" && (
        <svg className={`pulse ${state === "live" ? "" : state === "still" ? "is-still" : "is-off is-still"}`} viewBox="0 0 44 16" aria-hidden="true">
          <g>
            <path d={PULSE_D} />
          </g>
        </svg>
      )}
      {children}
    </span>
  );
}
