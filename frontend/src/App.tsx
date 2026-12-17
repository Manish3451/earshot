import { Shell, useHashTab } from "./components/ui";
import Calls from "./views/Calls";
import HowItWorks from "./views/HowItWorks";
import Live from "./views/Live";
import Rescue from "./views/Rescue";
import Results from "./views/Results";
import Talk from "./views/Talk";

const TABS = ["talk", "rescue call", "live call", "past calls", "results", "how it works"];

export default function App() {
  const [tab, setTab] = useHashTab(TABS);
  return (
    <Shell title="earshot" tagline="A Hinglish voice agent that starts talking sooner." tabs={TABS} tab={tab} onTab={setTab}>
      {tab === "talk" && <Talk />}
      {tab === "rescue call" && <Rescue />}
      {tab === "live call" && <Live />}
      {tab === "past calls" && <Calls />}
      {tab === "results" && <Results />}
      {tab === "how it works" && <HowItWorks />}
    </Shell>
  );
}
