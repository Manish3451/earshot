import { Lock } from "./components/Lock";
import { Shell, useHashTab } from "./components/ui";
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
        onTab={setTab}
      >
        {tab === "live call" && <Call />}
        {tab === "text call" && <Rescue />}
        {tab === "past calls" && <Calls />}
      </Shell>
    </Lock>
  );
}
