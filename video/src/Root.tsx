// The videos this project can render: the same film in two shapes. Scenes read the size and lay themselves out.
import { Composition } from "remotion";
import { PROMO_FRAMES, PromoVideo } from "./promo/Promo";
import { PROMO2_FRAMES, Promo2Video } from "./promo2/Promo2";
import { PROMO3_FRAMES, Promo3Video } from "./promo3/Promo3";
import { EarshotVideo, TOTAL_FRAMES } from "./Video";
import { FPS } from "./theme";

export function Root() {
  return (
    <>
      <Composition id="Earshot16x9" component={EarshotVideo} durationInFrames={TOTAL_FRAMES} fps={FPS} width={1920} height={1080} />
      <Composition id="Earshot9x16" component={EarshotVideo} durationInFrames={TOTAL_FRAMES} fps={FPS} width={1080} height={1920} />
      {/* the 45 s ad: English + Hindi, four calls */}
      <Composition id="Promo16x9" component={PromoVideo} durationInFrames={PROMO_FRAMES} fps={FPS} width={1920} height={1080} />
      <Composition id="Promo9x16" component={PromoVideo} durationInFrames={PROMO_FRAMES} fps={FPS} width={1080} height={1920} />
      {/* the fast cut: six voices, quick use cases */}
      <Composition id="Fast16x9" component={Promo2Video} durationInFrames={PROMO2_FRAMES} fps={FPS} width={1920} height={1080} />
      <Composition id="Fast9x16" component={Promo2Video} durationInFrames={PROMO2_FRAMES} fps={FPS} width={1080} height={1920} />
      {/* beat-synced, light theme, the "wall" of live calls */}
      <Composition id="Beat16x9" component={Promo3Video} durationInFrames={PROMO3_FRAMES} fps={FPS} width={1920} height={1080} />
      <Composition id="Beat9x16" component={Promo3Video} durationInFrames={PROMO3_FRAMES} fps={FPS} width={1080} height={1920} />
    </>
  );
}
