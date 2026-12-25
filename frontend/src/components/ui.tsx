import { type ReactNode, useEffect, useReducer } from "react";
import { ThemeToggle } from "./ThemeToggle";

/** App shell: a hairline top bar with the wordmark, the tabs (plain words), the account and the theme toggle.
 *  The tab lives in the URL hash. On a phone the tabs drop to their own row under the wordmark. */
export function Shell(props: { title: string; tabs: string[]; tab: string; onTab: (t: string) => void; account?: ReactNode; children: ReactNode }) {
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-rule bg-paper">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-10 px-5 md:h-[60px] md:flex-nowrap md:px-10">
          <a href="#" aria-label={`${props.title} home`} className="flex h-[56px] items-center gap-2.5 font-medium tracking-[-0.022em] no-underline md:h-auto">
            <span aria-hidden="true" className="h-[9px] w-[9px] rounded-full bg-select" />
            {props.title}
          </a>
          <nav role="tablist" aria-label="Sections" className="order-last -mx-1 flex h-11 w-full gap-6 overflow-x-auto px-1 md:order-none md:h-full md:w-auto">
            {props.tabs.map((t) => (
              <button key={t} type="button" role="tab" aria-selected={props.tab === t} onClick={() => props.onTab(t)} className="tab">
                {t.charAt(0).toUpperCase() + t.slice(1)}
              </button>
            ))}
          </nav>
          <span className="flex-1" />
          <div className="flex items-center gap-4">
            {props.account}
            <ThemeToggle />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1240px] px-5 pt-8 pb-24 md:px-10 md:pt-12">{props.children}</main>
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

/** A titled block: a surface with a hairline border. Title is small and medium weight; "right" sits opposite it. */
export function Panel(props: { title?: string; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`well p-5 md:p-6 ${props.className ?? ""}`}>
      {(props.title || props.right) && (
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
          {props.title && <h2>{props.title}</h2>}
          {props.right}
        </div>
      )}
      {props.children}
    </section>
  );
}

/** A figure and its label. No icon, no trend arrow: only measured values. */
export function Figure(props: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0 border-t border-rule pt-4">
      <div className="truncate text-[13px] text-muted">{props.label}</div>
      <div className="mt-1 text-2xl font-medium tracking-[-0.022em]">{props.value}</div>
      {props.hint && <div className="readout mt-1 truncate">{props.hint}</div>}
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

const TONES = { good: "text-ink", bad: "text-error", warn: "text-ink", neutral: "text-muted" } as const;

/** A state word. Plain text, no pill: the word says it, colour only marks a refusal or error. */
export function Tag(props: { tone: keyof typeof TONES; children: ReactNode }) {
  return <span className={`text-[13px] whitespace-nowrap ${TONES[props.tone]}`}>{props.children}</span>;
}

export function Field(props: { label: string; children: ReactNode; htmlFor?: string }) {
  return (
    <label className="block" htmlFor={props.htmlFor}>
      <span className="mb-1.5 block text-[13px] text-muted">{props.label}</span>
      {props.children}
    </label>
  );
}

export function ErrorState({ error, onRetry }: { error: string | null; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 border-l border-error py-1 pl-4">
      <span className="text-ink-2">
        <span className="text-error">Something went wrong.</span> {error}
      </span>
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Empty(props: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 py-10">
      <h3>{props.title}</h3>
      <div className="max-w-[48ch] text-muted">{props.children}</div>
    </div>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading" className="space-y-3 py-2">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton h-4" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </div>
  );
}

export const pct = (x: number, digits = 1) => `${(x * 100).toFixed(digits)}%`;
