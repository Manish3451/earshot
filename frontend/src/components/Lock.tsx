// The way in. The server says how (GET /api/auth/config), then this shows the right door:
//   "open"     local development: straight to the app
//   "code"     the passcode screen (ACCESS_CODE on the server)
//   "supabase" "Continue with Google" (M3): open sign-up (each person: DAILY_CALL_LIMIT live calls a day); the
//              login token is sent with every request
//
//   Google login: button ─► Google ─► Supabase ─► back to this page with a session ─► token saved ─► the app
//   Refused (e.g. sign-ups switched off again in Supabase): the page comes back with an error ─► shown as is
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError } from "../lib/api";
import { ThemeToggle } from "./ThemeToggle";
import { Wave } from "./Wave";

type Config = { mode: "open" | "code" | "supabase"; url?: string; key?: string };
type Account = { email: string | null; signOut: (() => void) | null };

const AccountContext = createContext<Account>({ email: null, signOut: null });
export const useAccount = () => useContext(AccountContext);

export function Lock({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<Config | null>(null);
  useEffect(() => {
    api<Config>("/api/auth/config").then(setConfig, () => setConfig({ mode: "open" }));
  }, []);
  if (!config) return null;
  if (config.mode === "supabase" && config.url && config.key) return <GoogleDoor url={config.url} anonKey={config.key}>{children}</GoogleDoor>;
  if (config.mode === "code") return <CodeDoor>{children}</CodeDoor>;
  return <>{children}</>;
}

// ---- Google (Supabase) ----------------------------------------------------------------------------------------
let client: SupabaseClient | null = null; // one per page: it keeps the session and refreshes the token

function GoogleDoor({ url, anonKey, children }: { url: string; anonKey: string; children: ReactNode }) {
  client ??= createClient(url, anonKey);
  const supabase = client;
  const [email, setEmail] = useState<string | null | undefined>(undefined); // undefined: still checking
  // Supabase puts a refusal in the address ("Signups not allowed" = this Google account was not invited).
  const [refused] = useState(() => {
    const p = new URLSearchParams(location.search + "&" + location.hash.slice(1));
    const why = p.get("error_description");
    if (why) history.replaceState(null, "", location.pathname);
    if (!why) return null;
    return /signup/i.test(why)
      ? { title: "This account isn't invited", text: "New sign-ups are closed right now, so only invited Google accounts can log in. Try another account, or ask us for an invite." }
      : { title: "That didn't work", text: why };
  });

  useEffect(() => {
    const keep = (token: string | null, mail: string | null) => {
      if (token) localStorage.setItem("token", token); // lib/api.ts and wsUrl() send it
      else localStorage.removeItem("token");
      setEmail(mail);
    };
    supabase.auth.getSession().then(({ data }) => keep(data.session?.access_token ?? null, data.session?.user.email ?? null));
    // Fires on login, logout, and every hourly token refresh: the saved token is always the current one.
    const { data } = supabase.auth.onAuthStateChange((_event, session) => keep(session?.access_token ?? null, session?.user.email ?? null));
    return () => data.subscription.unsubscribe();
  }, [supabase]);

  if (email === undefined) return null;
  if (email) return <AccountContext.Provider value={{ email, signOut: () => void supabase.auth.signOut() }}>{children}</AccountContext.Provider>;

  const google = () => void supabase.auth.signInWithOAuth({ provider: "google", options: { redirectTo: location.origin + location.pathname } });
  return (
    <Door title="Log in" text="A phone agent that speaks Hindi and English. Continue with Google to try it: free, a few live calls a day.">
      <button type="button" onClick={google} className="btn btn--secondary mt-9 min-h-12 w-full bg-paper-2">
        <GoogleMark />
        Continue with Google
      </button>
      {refused && (
        <div role="alert" className="mt-7 rounded-[var(--radius-card)] border border-rule bg-paper-2 px-5 py-4">
          <strong className="block font-medium">{refused.title}</strong>
          <p className="mt-1.5 text-muted">{refused.text}</p>
        </div>
      )}
      <p className="mt-7 text-muted">
        New here?{" "}
        <a className="link" href="https://cal.com/manish-mandal-ofbw27" target="_blank" rel="noopener">
          Book a demo
        </a>{" "}
        and hear it on your own calls.
      </p>
    </Door>
  );
}

function GoogleMark() {
  return (
    <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24">
      <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.2-2.1 3.5-5.1 3.5-8.8Z" />
      <path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.1 0-5.8-2.1-6.7-5H1.3v3.1A12 12 0 0 0 12 24Z" />
      <path fill="#FBBC05" d="M5.3 14.3a7.2 7.2 0 0 1 0-4.6V6.6h-4a12 12 0 0 0 0 10.8l4-3.1Z" />
      <path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.3 6.6l4 3.1c.9-2.8 3.6-4.9 6.7-4.9Z" />
    </svg>
  );
}

// ---- passcode ---------------------------------------------------------------------------------------------------
function CodeDoor({ children }: { children: ReactNode }) {
  const [gate, setGate] = useState<"checking" | "open" | "locked" | "wrong">("checking");
  const [code, setCode] = useState("");
  const check = (afterTry: boolean) =>
    api("/api/rescue/brain").then(
      () => setGate("open"),
      (e) => setGate(e instanceof ApiError && e.status === 401 ? (afterTry ? "wrong" : "locked") : "open"),
    );
  useEffect(() => {
    check(false);
  }, []);
  if (gate === "open") return <>{children}</>;
  if (gate === "checking") return null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    localStorage.setItem("token", code.trim());
    check(true);
  };
  return (
    <Door title="Enter the passcode" text="A private demo. Use the passcode you were given." onSubmit={submit}>
      <label htmlFor="passcode" className="sr-only">
        Passcode
      </label>
      <input id="passcode" type="password" autoComplete="current-password" autoFocus className="field-lg mt-9" placeholder="Passcode" value={code} onChange={(e) => setCode(e.target.value)} />
      {gate === "wrong" && (
        <p role="alert" className="mt-3 text-error">
          That passcode is not right.
        </p>
      )}
      <button type="submit" disabled={!code.trim()} className="btn btn--primary mt-4 min-h-12 w-full">
        Enter
      </button>
    </Door>
  );
}

// ---- the card both doors share ------------------------------------------------------------------------------------
function Door({ title, text, onSubmit, children }: { title: string; text: string; onSubmit?: (e: FormEvent) => void; children: ReactNode }) {
  return (
    <div className="min-h-screen">
      <div className="flex justify-end px-5 pt-4 md:px-10">
        <ThemeToggle />
      </div>
      <main className="grid place-items-start justify-center px-6 pt-10 pb-24 md:min-h-[calc(100vh-52px)] md:place-items-center md:pt-0">
        <form onSubmit={onSubmit ?? ((e) => e.preventDefault())} className="flex w-full max-w-[400px] flex-col">
          <span className="mb-14 flex items-center gap-2.5 font-medium tracking-[-0.022em]">
            <span aria-hidden="true" className="h-[9px] w-[9px] rounded-full bg-select" />
            Earshot
          </span>
          <Wave kind="mini" />
          <h1 className="mt-7 text-[36px] leading-[1.15]">{title}</h1>
          <p className="mt-3 text-muted">{text}</p>
          {children}
        </form>
      </main>
    </div>
  );
}
