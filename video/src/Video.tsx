// The whole film: scenes one after another (a Series), with the real call in the middle.
//   Hook 2.3 s → Reveal 2.6 s → Delivery call ~27.7 s → Free talk ~7.5 s → Use cases 4 s → Numbers 6 s → Outro 2.8 s
import { AbsoluteFill, Html5Audio, interpolate, Series, staticFile } from "remotion";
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

// Music volume: fuller between scenes, low under the real calls so every word stays clear, faded at both ends.
const CALL_START = SCENES[0] + SCENES[1];
const CALL_END = CALL_START + SCENES[2] + SCENES[3];
const musicVolume = (f: number) =>
  interpolate(
    f,
    [0, 20, CALL_START - 15, CALL_START + 5, CALL_END - 5, CALL_END + 15, TOTAL_FRAMES - 45, TOTAL_FRAMES],
    [0, 0.38, 0.38, 0.08, 0.08, 0.36, 0.36, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );

export function EarshotVideo() {
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      <Html5Audio src={staticFile("edit/music.wav")} volume={musicVolume} />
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
