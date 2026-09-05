import { IntentPicker } from "@/components/intent-picker";
import { LiveActivity } from "@/components/live-activity";
import { Reveal } from "@/components/motion";

export function WalletHome() {
  return (
    <div id="run-agent" className="scroll-mt-24 space-y-10 lg:space-y-14">
      <Reveal delay={100}>
        <IntentPicker />
      </Reveal>

      <Reveal delay={160}>
        <LiveActivity />
      </Reveal>
    </div>
  );
}
