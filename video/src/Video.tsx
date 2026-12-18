// The whole film: scenes one after another (a Series), with the real call in the middle.
//   Hook 3 s → Reveal 3.5 s → Delivery call ~31 s → Free talk ~8.7 s → Use cases 5 s → Numbers 7.5 s → Outro 3.5 s
import { AbsoluteFill, Series } from "remotion";
import timeline from "./timeline.json";
import { callFrames, CallScene, type Clip } from "./scenes/CallScene";
import { Hook, HOOK_FRAMES } from "./scenes/Hook";
import { Numbers, NUMBERS_FRAMES } from "./scenes/Numbers";
import { Outro, OUTRO_FRAMES } from "./scenes/Outro";
import { Reveal, REVEAL_FRAMES } from "./scenes/Reveal";
import { UseCases, USECASES_FRAMES } from "./scenes/UseCases";
import { C, FPS } from "./theme";

const delivery = timeline.delivery as Clip;
const talk = timeline.talk as Clip;
const gaps = [...delivery.gaps, ...talk.gaps].map((g) => g.seconds);

export const SCENES = [
  HOOK_FRAMES,
  REVEAL_FRAMES,
  callFrames(delivery, FPS),
  callFrames(talk, FPS),
  USECASES_FRAMES,
  NUMBERS_FRAMES,
  OUTRO_FRAMES,
];
export const TOTAL_FRAMES = SCENES.reduce((a, b) => a + b, 0);

export function EarshotVideo() {
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      <Series>
        <Series.Sequence durationInFrames={SCENES[0]}>
          <Hook />
        </Series.Sequence>
        <Series.Sequence durationInFrames={SCENES[1]}>
          <Reveal />
        </Series.Sequence>
        <Series.Sequence durationInFrames={SCENES[2]}>
          <CallScene clip={delivery} audio="edit/delivery.wav" chip="Failed delivery · AWB1001" sub="Voice: Nivedita · Brain: DeepSeek V4.1 Flash" agentName="Earshot" customerName="Rahul" />
        </Series.Sequence>
        <Series.Sequence durationInFrames={SCENES[3]}>
          <CallScene clip={talk} audio="edit/talk.wav" chip="Free talk · Kabir, the male voice" sub="Live news via Google News" agentName="Kabir" customerName="You" />
        </Series.Sequence>
        <Series.Sequence durationInFrames={SCENES[4]}>
          <UseCases />
        </Series.Sequence>
        <Series.Sequence durationInFrames={SCENES[5]}>
          <Numbers aiCost={timeline.measured.ai_cost_usd.delivery} gpuPerMin={timeline.measured.gpu_usd_per_min} gapLow={Math.min(...gaps)} gapHigh={Math.max(...gaps)} />
        </Series.Sequence>
        <Series.Sequence durationInFrames={SCENES[6]}>
          <Outro />
        </Series.Sequence>
      </Series>
    </AbsoluteFill>
  );
}
