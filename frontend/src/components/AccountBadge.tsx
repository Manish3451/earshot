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
    <div className="flex items-center gap-4 text-[13px] text-muted">
      <span className="hidden max-w-[260px] truncate md:inline" title={email}>
        {email}
        {left !== null && <span> · {left} calls left today</span>}
      </span>
      {left !== null && <span className="md:hidden">{left} calls left</span>}
      <button type="button" onClick={signOut} className="cursor-pointer text-muted hover:text-ink">
        Sign out
      </button>
    </div>
  );
}
