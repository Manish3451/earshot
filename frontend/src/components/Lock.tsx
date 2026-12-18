// The passcode screen: shown when the server's gate (backend/app/core/gate.py) answers 401.
//   page opens ─► GET /api/rescue/brain ─┬─ 200 ─► the app
//                                        └─ 401 ─► this screen ─► passcode saved in localStorage ─► try again
// Locally ACCESS_CODE is empty, so the gate is open and this screen never shows.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError } from "../lib/api";

type Gate = "checking" | "open" | "locked" | "wrong";

export function Lock({ children }: { children: ReactNode }) {
  const [gate, setGate] = useState<Gate>("checking");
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
    <main className="flex min-h-screen items-center justify-center p-6">
      <form onSubmit={submit} className="flex w-full max-w-[400px] flex-col gap-5 rounded-[24px] bg-paper p-10 shadow-[0_0_0_1px_var(--color-rule)]">
        <div aria-hidden="true" className="blob !h-[72px] !w-[72px] !animate-none" />
        <div className="flex flex-col gap-1.5">
          <h1 className="text-[2rem] leading-tight">earshot</h1>
          <p className="text-sm text-ink-2">A private demo. Enter the passcode you were given.</p>
        </div>
        <label htmlFor="passcode" className="sr-only">
          Passcode
        </label>
        <input id="passcode" type="password" autoComplete="current-password" autoFocus className="field-lg" placeholder="Passcode" value={code} onChange={(e) => setCode(e.target.value)} />
        {gate === "wrong" && <p className="-mt-2 text-sm text-error">That passcode is not right.</p>}
        <button type="submit" disabled={!code.trim()} className="min-h-[52px] rounded-[14px] bg-accent text-accent-ink disabled:opacity-50">
          Enter
        </button>
      </form>
    </main>
  );
}
