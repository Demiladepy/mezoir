import { Reveal } from "@/components/motion";

const FEATURES = [
  {
    title: "Read chain state",
    body: "Live veBTC and veMEZO positions, gauge votes, and block context before any action.",
  },
  {
    title: "Compare & decide",
    body: "Scored lock options with pros, cons, and visible rationale. Keyword or LLM-classified intent.",
  },
  {
    title: "Execute & explain",
    body: "User-owned locks and delegation, then a delegated vote and poke with explorer links.",
  },
] as const;

export function FeatureGrid() {
  return (
    <section className="border-b border-[#e5e5e5]/80 py-16 lg:py-20">
      <div className="mx-auto max-w-7xl px-6 lg:px-12">
        <Reveal>
          <h2 className="text-center text-2xl font-semibold tracking-tight text-black lg:text-3xl">
            Everything you need to act on intent
          </h2>
          <p className="mx-auto mt-3 max-w-lg text-center text-sm text-[#525252]">
            One end-to-end flow from goal to on-chain execution. You keep the veNFT.
          </p>
        </Reveal>

        <div className="mt-12 grid gap-6 md:grid-cols-3">
          {FEATURES.map((f, i) => (
            <Reveal key={f.title} delay={80 + i * 60}>
              <article className="mezo-card h-full p-8">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-[#e91e63]/10 text-sm font-semibold text-[#e91e63]">
                  {i + 1}
                </span>
                <h3 className="mt-5 text-lg font-semibold text-black">{f.title}</h3>
                <p className="mt-3 text-sm leading-relaxed text-[#525252]">{f.body}</p>
              </article>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}
