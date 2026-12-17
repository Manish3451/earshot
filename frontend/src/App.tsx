import { Shell, useHashTab } from "./components/ui";
import Call from "./views/Call";
import Calls from "./views/Calls";
import HowItWorks from "./views/HowItWorks";
import Rescue from "./views/Rescue";
import Results from "./views/Results";
import Talk from "./views/Talk";

// The rescue agent first; the earlier experiments (text call, push-to-talk) stay at the end.
const TABS = ["live call", "past calls", "results", "how it works", "text call", "talk"];

export default function App() {
  const [tab, setTab] = useHashTab(TABS);
  return (
    <Shell title="Earshot Rescue" tagline="Failed-delivery calls, handled by voice" tabs={TABS} tab={tab} onTab={setTab}>
      {tab === "talk" && <Talk />}
      {tab === "live call" && <Call />}
      {tab === "past calls" && <Calls />}
      {tab === "results" && <Results />}
      {tab === "how it works" && <HowItWorks />}
      {tab === "text call" && <Rescue />}
    </Shell>
  );
}
