import { navigate } from "@/lib/navigate";
import type { MouseEvent } from "react";

const FREE_FEATURES = [
  "All preset intents (btc_heavy, mezo_heavy, balanced, etc.)",
  "Streaming agent reasoning",
  "Live position dashboard",
  "Visible decision-making",
  "Goldsky-indexed activity feed",
  "Manual vote execution",
] as const;

const PRO_FEATURES = [
  "Everything in Free",
  "Custom intent input (natural language → LLM-classified strategy)",
  "Auto-revote across epochs (your votes never expire by accident)",
  "Cross-gauge bribe optimization (find highest-yielding gauges automatically)",
  "Multi-wallet aggregation",
  "SMS/email alerts on position decay",
  "Priority RPC + sub-second response",
] as const;

const FAQ = [
  {
    q: "Why is Mezoir free right now?",
    a: "Mezoir is in active development on Mezo testnet. The Pro tier launches after mainnet, when MEZO and BTC yield strategies are live and the agent has a track record of cost-effective execution.",
  },
  {
    q: "Is my wallet safe?",
    a: "On testnet, Mezoir uses setAllowedManager so the agent can vote without holding your NFT. On mainnet that setter is governor-only; you approve the agent on the veMEZO NFT instead. Approval also allows transfer of that NFT — revoke it after the vote if you want the agent limited to this run. The agent never holds your locked tokens.",
  },
  {
    q: "What about gas costs?",
    a: "Pro tier subscribers get gas-optimized batching. Free tier users pay standard testnet/mainnet gas like any direct interaction.",
  },
] as const;

function FeatureList({ items }: { items: readonly string[] }) {
  return (
    <ul className="mt-8 space-y-3">
      {items.map((item) => (
        <li key={item} className="flex gap-3 text-sm leading-relaxed text-[#525252]">
          <span className="mt-0.5 shrink-0 text-[#e91e63]" aria-hidden>
            ✓
          </span>
          <span>{item}</span>
        </li>
      ))}
    </ul>
  );
}

function CapsuleLink({
  href,
  children,
  variant = "primary",
  external = false,
}: {
  href: string;
  children: string;
  variant?: "primary" | "secondary";
  external?: boolean;
}) {
  const base =
    "inline-flex w-full items-center justify-center rounded-full px-8 py-3 text-sm font-medium transition-all duration-200 hover:scale-[1.02]";
  const styles =
    variant === "primary"
      ? "bg-black text-white hover:bg-[#171717] hover:ring-2 hover:ring-[#e91e63]/30"
      : "border border-[#e5e5e5] bg-white text-black hover:border-[#e91e63]/40 hover:ring-2 hover:ring-[#e91e63]/20";

  return (
    <a
      href={href}
      className={`${base} ${styles}`}
      {...(external
        ? { target: "_blank", rel: "noopener noreferrer" }
        : {
            onClick: (e: MouseEvent<HTMLAnchorElement>) => {
              e.preventDefault();
              navigate(href);
            },
          })}
    >
      {children}
    </a>
  );
}

export function Pricing() {
  return (
    <div className="mx-auto max-w-5xl px-6 py-16 lg:px-8">
      <header className="text-center">
        <h1 className="text-4xl font-semibold tracking-tight text-black">
          Choose your tier
        </h1>
        <p className="mt-4 text-lg text-slate-600">
          Free for everyone. Pro for power users.
        </p>
      </header>

      <div className="mt-12 grid grid-cols-1 gap-8 lg:grid-cols-2">
        <article className="flex flex-col rounded-3xl border border-slate-200 bg-white p-8 shadow-sm">
          <span className="inline-flex w-fit rounded-full bg-slate-100 px-3 py-1 text-xs font-medium uppercase tracking-wide text-slate-600">
            Free
          </span>
          <div className="mt-6">
            <p className="text-5xl font-semibold tracking-tight text-black">$0</p>
            <p className="mt-1 text-sm text-[#737373]">forever</p>
          </div>
          <FeatureList items={FREE_FEATURES} />
          <div className="mt-auto pt-8">
            <CapsuleLink href="/app">Open the app</CapsuleLink>
          </div>
        </article>

        <article className="relative flex flex-col rounded-3xl border border-orange-500/40 bg-white p-8 shadow-sm">
          <span className="absolute right-6 top-6 rounded-full bg-orange-500/10 px-3 py-1 text-xs font-medium text-orange-600">
            Coming soon
          </span>
          <span className="inline-flex w-fit rounded-full bg-slate-100 px-3 py-1 text-xs font-medium uppercase tracking-wide text-slate-600">
            Pro
          </span>
          <div className="mt-6">
            <p className="text-5xl font-semibold tracking-tight text-black">TBD</p>
            <p className="mt-1 text-sm text-[#737373]">Beta: free for early users</p>
          </div>
          <FeatureList items={PRO_FEATURES} />
          <div className="mt-auto pt-8">
            <CapsuleLink href="https://x.com/AgenttDefi" variant="secondary" external>
              Join the waitlist
            </CapsuleLink>
          </div>
        </article>
      </div>

      <section className="mt-20">
        <h2 className="text-2xl font-semibold tracking-tight text-black">FAQ</h2>
        <dl className="mt-8 space-y-8">
          {FAQ.map(({ q, a }) => (
            <div
              key={q}
              className="rounded-3xl border border-[#e5e5e5] bg-white p-6 shadow-sm"
            >
              <dt className="text-base font-medium text-black">{q}</dt>
              <dd className="mt-3 text-sm leading-relaxed text-[#525252]">{a}</dd>
            </div>
          ))}
        </dl>
      </section>

      <footer className="mt-16 border-t border-[#e5e5e5] pt-8 text-center text-sm text-[#737373]">
        <a
          href="/"
          onClick={(e) => {
            e.preventDefault();
            navigate("/");
          }}
          className="text-[#e91e63] transition-colors hover:text-black"
        >
          Back to Mezoir
        </a>
        <span className="mx-2">·</span>
        <a
          href="https://github.com/Demiladepy/mezoir"
          target="_blank"
          rel="noopener noreferrer"
          className="text-[#e91e63] transition-colors hover:text-black"
        >
          GitHub
        </a>
      </footer>
    </div>
  );
}
