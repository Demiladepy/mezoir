import { MezoVideo } from "@/components/mezo-video";
import { Reveal } from "@/components/motion";
import { navigate } from "@/lib/navigate";
import { MEZO_NETWORK } from "@/lib/network";

function scrollToAgent() {
  navigate("/app#run-agent");
}

export function HeroSection() {
  return (
    <section className="relative overflow-hidden border-b border-[#e5e5e5]/80 pb-16 pt-10 lg:pb-24 lg:pt-16">
      {/* Light decorative layers — Graphite-style depth, cream palette only */}
      <div
        className="pointer-events-none absolute -right-24 top-8 h-72 w-72 rounded-full bg-[#e91e63]/[0.06] blur-3xl"
        aria-hidden
      />
      <div
        className="pointer-events-none absolute right-1/4 top-1/2 h-96 w-96 -translate-y-1/2 rounded-full bg-[#f97316]/[0.05] blur-3xl"
        aria-hidden
      />

      <div className="relative mx-auto grid max-w-7xl gap-12 px-6 lg:grid-cols-2 lg:items-center lg:gap-16 lg:px-12">
        <Reveal delay={0}>
          <div className="max-w-xl">
            <p className="text-xs font-medium uppercase tracking-[0.14em] text-[#737373]">
              Intent-based agent for Mezo&apos;s ve-economy
            </p>
            <h1 className="mt-5 text-[2.5rem] font-semibold leading-[1.08] tracking-tight text-black sm:text-5xl lg:text-[3.25rem]">
              The next generation
              <br />
              of ve strategy.
            </h1>
            <p className="mt-6 text-lg leading-relaxed text-[#525252]">
              Mezoir reads chain state, compares lock paths, and executes on{" "}
              {MEZO_NETWORK.name}, with a plain-English audit trail your team can
              trust.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={scrollToAgent}
                className="mezo-cta-primary inline-flex items-center gap-2 px-7 py-3.5 text-sm font-medium"
              >
                Get started
                <span aria-hidden>→</span>
              </button>
              <a
                href="/pricing"
                onClick={(e) => {
                  e.preventDefault();
                  navigate("/pricing");
                }}
                className="mezo-cta-secondary inline-flex items-center px-7 py-3.5 text-sm font-medium"
              >
                View pricing
              </a>
            </div>

            <p className="mt-5 text-xs text-[#737373]">
              Free on testnet. Connect wallet, pick an intent, watch the agent
              reason in real time.
            </p>
          </div>
        </Reveal>

        <Reveal delay={120} className="relative lg:justify-self-end">
          <div className="relative">
            <div
              className="pointer-events-none absolute -inset-4 rounded-[2rem] border border-[#e91e63]/10"
              aria-hidden
            />
            <div
              className="pointer-events-none absolute -inset-8 rounded-[2.5rem] border border-[#e5e5e5]/60"
              aria-hidden
            />
            <MezoVideo />
          </div>
        </Reveal>
      </div>
    </section>
  );
}
