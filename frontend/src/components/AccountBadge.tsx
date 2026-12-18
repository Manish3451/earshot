// Who is signed in, and how many live calls are left today (Supabase login only; hidden otherwise).
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useAccount } from "./Lock";

type Me = { email: string | null; calls_today: number; daily_limit: number | null };

export function AccountBadge() {
  const { email, signOut } = useAccount();
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => {
    if (email) api<Me>("/api/me").then(setMe, () => setMe(null));
  }, [email]);
  if (!email || !signOut) return null;
  const left = me?.daily_limit != null ? Math.max(0, me.daily_limit - me.calls_today) : null;
  return (
    <div className="flex items-center gap-3 text-[13px] text-muted">
      <span className="max-w-[220px] truncate" title={email}>
        {email}
        {left !== null && <span className="text-ink-2"> · {left} calls left today</span>}
      </span>
      <button type="button" onClick={signOut} className="rounded-full px-3 py-1.5 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-rule-2)] hover:bg-paper-3">
        Sign out
      </button>
    </div>
  );
}
