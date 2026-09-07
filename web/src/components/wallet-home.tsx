import { IntentPicker } from "@/components/intent-picker";
import { Reveal } from "@/components/motion";

export function WalletHome() {
  return (
    <div id="run-agent" className="scroll-mt-24 space-y-10 lg:space-y-14">
      <Reveal delay={100}>
        <IntentPicker />
      </Reveal>
    </div>
  );
}
