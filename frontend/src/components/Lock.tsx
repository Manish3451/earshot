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
    return why ? (/signup/i.test(why) ? "New sign-ups are closed right now. Try again later." : why) : null;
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
    <Door text="A voice agent that speaks Hindi and English. Sign in with Google to try it: free, a few calls a day.">
      {refused && <p className="text-sm text-error">{refused}</p>}
      <button type="button" onClick={google} className="inline-flex min-h-[52px] items-center justify-center gap-3 rounded-[14px] bg-accent text-accent-ink">
        <GoogleMark />
        Continue with Google
      </button>
    </Door>
  );
}

function GoogleMark() {
  return (
    <svg aria-hidden="true" width="18" height="18" viewBox="0 0 48 48">
      <path fill="#fff" d="M44.5 20H24v8.5h11.8C34.7 33.9 30.1 37 24 37c-7.2 0-13-5.8-13-13s5.8-13 13-13c3.1 0 5.9 1.1 8.1 2.9l6.4-6.4C34.6 4.1 29.6 2 24 2 11.8 2 2 11.8 2 24s9.8 22 22 22c11 0 21-8 21-22 0-1.3-.2-2.7-.5-4z" />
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
    <Door text="A private demo. Enter the passcode you were given." onSubmit={submit}>
      <label htmlFor="passcode" className="sr-only">
        Passcode
      </label>
      <input id="passcode" type="password" autoComplete="current-password" autoFocus className="field-lg" placeholder="Passcode" value={code} onChange={(e) => setCode(e.target.value)} />
      {gate === "wrong" && <p className="-mt-2 text-sm text-error">That passcode is not right.</p>}
      <button type="submit" disabled={!code.trim()} className="min-h-[52px] rounded-[14px] bg-accent text-accent-ink disabled:opacity-50">
        Enter
      </button>
    </Door>
  );
}

// ---- the card both doors share ------------------------------------------------------------------------------------
function Door({ text, onSubmit, children }: { text: string; onSubmit?: (e: FormEvent) => void; children: ReactNode }) {
  return (
    <main className="flex min-h-screen items-center justify-center p-6">
      <form onSubmit={onSubmit ?? ((e) => e.preventDefault())} className="flex w-full max-w-[400px] flex-col gap-5 rounded-[24px] bg-paper p-10 text-center shadow-[0_0_0_1px_var(--color-rule)]">
        <div aria-hidden="true" className="blob mx-auto !h-[72px] !w-[72px] !animate-none" />
        <div className="flex flex-col items-center gap-1.5">
          <h1 className="text-[2rem] leading-tight">earshot</h1>
          <p className="text-sm text-ink-2">{text}</p>
        </div>
        {children}
      </form>
    </main>
  );
}
