import { AccountBadge } from "./components/AccountBadge";
import { Lock } from "./components/Lock";
import { Shell, useHashTab } from "./components/ui";
import { HOME_EVENT, leaveOk } from "./lib/leave";
import Call from "./views/Call";
import Calls from "./views/Calls";
import Rescue from "./views/Rescue";

// Three tabs: talk to the agent (live voice), type to it (works without the GPU), and look back at past calls.
// The Earshot v1 tabs (push-to-talk, latency results, how it works) were removed on 2026-12-17: see git history.
const TABS = ["live call", "text call", "past calls"];

export default function App() {
  const [tab, setTab] = useHashTab(TABS);
  return (
    <Lock>
      <Shell
        title="Earshot Rescue"
        tagline="Phone calls handled by voice: deliveries, payments, appointments"
        tabs={TABS}
        tab={tab}
        account={<AccountBadge />}
        onTab={(t) => {
          if (t === tab) return window.dispatchEvent(new Event(HOME_EVENT)); // same tab again: back to its start
          if (leaveOk()) setTab(t);
        }}
      >
        {tab === "live call" && <Call />}
        {tab === "text call" && <Rescue />}
        {tab === "past calls" && <Calls />}
      </Shell>
    </Lock>
  );
}
