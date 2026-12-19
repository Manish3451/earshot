import { type ReactNode, useEffect, useReducer } from "react";

/** App shell: a top bar with the wordmark and lowercase tab pills. The tab lives in the URL hash. */
export function Shell(props: { title: string; tagline: string; tabs: string[]; tab: string; onTab: (t: string) => void; account?: ReactNode; children: ReactNode }) {
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 bg-paper/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3 md:px-10">
          <div className="min-w-0">
            <a href="#" aria-label={`${props.title} home`} className="flex items-baseline gap-2.5 no-underline">
              <span className="font-display text-[28px] leading-none">earshot</span>
              <span className="text-xs tracking-[0.12em] text-muted uppercase">{props.title.replace(/^earshot\s*/i, "")}</span>
            </a>
            <p className="mt-1 text-[13px] text-muted">{props.tagline}</p>
          </div>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
            <nav role="tablist" aria-label="sections" className="flex gap-1 overflow-x-auto">
              {props.tabs.map((t) => (
                <button key={t} type="button" role="tab" aria-selected={props.tab === t} onClick={() => props.onTab(t)} className="tab">
                  {t.charAt(0).toUpperCase() + t.slice(1)}
                </button>
              ))}
            </nav>
            {props.account}
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1440px] px-4 py-6 md:px-10">{props.children}</main>
    </div>
  );
}

/** Keeps the selected tab in location.hash so a link or refresh lands on the same view. */
export function useHashTab(tabs: string[]): [string, (t: string) => void] {
  const slug = (t: string) => t.toLowerCase().replace(/\s+/g, "-");
  // "#live-call", or "#live%20call" (the link Continuity opens: backend/app/handoff/routes.py)
  const read = () => tabs.find((t) => `#${slug(t)}` === window.location.hash || `#${t}` === decodeURIComponent(window.location.hash)) ?? tabs[0];
  const [, rerender] = useReducer((x: number) => x + 1, 0);
  useEffect(() => {
    window.addEventListener("hashchange", rerender);
    return () => window.removeEventListener("hashchange", rerender);
  }, []);
  const set = (t: string) => {
    window.history.replaceState(null, "", `#${slug(t)}`);
    rerender();
  };
  return [read(), set];
}

export function Panel(props: { title?: string; right?: ReactNode; children: ReactNode; className?: string; grid?: boolean }) {
  return (
    <section className={`well p-4 md:p-5 ${props.grid ? "blueprint" : ""} ${props.className ?? ""}`}>
      {(props.title || props.right) && (
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-3">
          {props.title && <h2>{props.title}</h2>}
          {props.right}
        </div>
      )}
      {props.children}
    </section>
  );
}

/** A figure and its label. No icon, no trend arrow: only measured values. */
export function Figure(props: { label: string; value: string; hint?: string; signal?: boolean }) {
  return (
    <div className="min-w-0 rounded-[10px] border border-rule bg-paper p-3">
      <div className="truncate text-xs lowercase text-muted">{props.label}</div>
      <div className={`mt-1 font-display text-3xl leading-none ${props.signal ? "text-accent" : "text-ink"}`}>{props.value}</div>
      {props.hint && <div className="readout mt-1 truncate text-xs">{props.hint}</div>}
    </div>
  );
}

export function Button(props: { onClick?: () => void; children: ReactNode; disabled?: boolean; variant?: "primary" | "secondary"; type?: "button" | "submit" }) {
  return (
    <button type={props.type ?? "button"} onClick={props.onClick} disabled={props.disabled} className={`btn ${props.variant === "secondary" ? "btn--secondary" : "btn--primary"}`}>
      {props.children}
    </button>
  );
}

const TONES = { good: "text-success", bad: "text-error", warn: "text-accent", neutral: "text-muted" } as const;

/** A hairline pill: state is the word, the colour only repeats it. */
export function Tag(props: { tone: keyof typeof TONES; children: ReactNode }) {
  return <span className={`readout inline-block rounded-full border border-rule-2 px-2 py-0.5 text-xs ${TONES[props.tone]}`}>{props.children}</span>;
}

export function Field(props: { label: string; children: ReactNode; htmlFor?: string }) {
  return (
    <label className="block" htmlFor={props.htmlFor}>
      <span className="mb-1 block text-xs text-muted">{props.label}</span>
      {props.children}
    </label>
  );
}

export function ErrorState({ error, onRetry }: { error: string | null; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-rule-2 px-3 py-2 text-sm">
      <span>
        <span className="text-error">error</span> <span className="text-ink-2">{error}</span>
      </span>
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          try again
        </Button>
      )}
    </div>
  );
}

export function Empty(props: { title: string; children: ReactNode }) {
  return (
    <div className="grid place-items-center gap-2 rounded-[10px] border border-dashed border-rule-2 px-6 py-10 text-center">
      <h3>{props.title}</h3>
      <div className="max-w-[48ch] text-sm text-muted">{props.children}</div>
    </div>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div aria-busy="true" aria-label="loading" className="space-y-2">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton h-5" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </div>
  );
}

export const pct = (x: number, digits = 1) => `${(x * 100).toFixed(digits)}%`;

/** Chart colours as tokens. Series also differ by dash, so identity never rests on colour alone. */
export const CHART = {
  grid: "var(--color-rule)",
  axis: "var(--color-muted)",
  signal: "var(--color-accent)",
  ink: "var(--color-ink-2)",
  muted: "var(--color-muted)",
  rose: "var(--color-accent-2)",
  live: "var(--color-live)",
  tick: { fontSize: 11, fill: "var(--color-muted)", fontFamily: "var(--font-mono)" },
  tooltip: {
    contentStyle: { background: "var(--color-paper-3)", border: "1px solid var(--color-rule-2)", borderRadius: 10, fontSize: 12 },
    labelStyle: { color: "var(--color-ink)" },
    itemStyle: { color: "var(--color-ink-2)" },
  },
};
