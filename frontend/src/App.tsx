import { Shell, useHashTab } from "./components/ui";
import HowItWorks from "./views/HowItWorks";
import Results from "./views/Results";
import Talk from "./views/Talk";

const TABS = ["talk", "results", "how it works"];

export default function App() {
  const [tab, setTab] = useHashTab(TABS);
  return (
    <Shell title="earshot" tagline="A Hinglish voice agent that starts talking sooner." tabs={TABS} tab={tab} onTab={setTab}>
      {tab === "talk" && <Talk />}
      {tab === "results" && <Results />}
      {tab === "how it works" && <HowItWorks />}
    </Shell>
  );
}
