import { AGENT_URL } from "@/lib/agent-url";
import { EXPLORER_BASE, MEZO_NETWORK } from "@/lib/network";
import { navigate } from "@/lib/navigate";
import type { MouseEvent } from "react";

const GITHUB = "https://github.com/Demiladepy/mezoir";
const DOCS = `${GITHUB}/tree/main/docs`;
const LIVE_APP = "https://mezoir.vercel.app";

function SocialX() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
    </svg>
  );
}

function FooterLink({
  href,
  children,
  external = true,
}: {
  href: string;
  children: string;
  external?: boolean;
}) {
  const isExternal = external || href.startsWith("http");
  return (
    <a
      href={href}
      {...(isExternal
        ? { target: "_blank", rel: "noopener noreferrer" }
        : {
            onClick: (e: MouseEvent<HTMLAnchorElement>) => {
              e.preventDefault();
              navigate(href);
            },
          })}
      className="text-sm text-[#a3a3a3] transition-colors duration-200 hover:text-white"
    >
      {children}
    </a>
  );
}

function FooterColumn({
  title,
  links,
}: {
  title: string;
  links: Array<{ href: string; label: string; external?: boolean }>;
}) {
  return (
    <div>
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-white">
        {title}
      </p>
      <nav className="mt-4 flex flex-col gap-2.5">
        {links.map((link) => (
          <FooterLink key={link.label} href={link.href} external={link.external}>
            {link.label}
          </FooterLink>
        ))}
      </nav>
    </div>
  );
}

function InfraLink({
  href,
  label,
  subtitle,
}: {
  href: string;
  label: string;
  subtitle: string;
}) {
  return (
    <li>
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="group block transition-colors duration-200"
      >
        <span className="text-sm text-[#a3a3a3] group-hover:text-white">
          {label}
        </span>
        <span className="mt-0.5 block text-xs text-[#737373] group-hover:text-[#a3a3a3]">
          {subtitle}
        </span>
      </a>
    </li>
  );
}

const networkLabel =
  MEZO_NETWORK.name === "mainnet" ? "Mezo Mainnet" : "Mezo Testnet (Matsnet)";

export function Footer() {
  return (
    <footer className="mt-16 bg-[#0a0a0a] text-white">
      <div className="mx-auto max-w-7xl px-6 py-16 lg:px-12 lg:py-20">
        {/* Brand + mission */}
        <div className="grid grid-cols-1 gap-12 border-b border-white/10 pb-14 lg:grid-cols-12 lg:gap-10">
          <div className="lg:col-span-5">
            <p className="text-lg font-semibold tracking-tight text-white">
              Mezoir
            </p>
            <p className="mt-4 max-w-md text-sm leading-relaxed text-[#a3a3a3]">
              Intent-based agent for Mezo&apos;s ve-economy. State a goal in plain
              language, review the plan, sign with your wallet, and let the agent
              lock, delegate, and vote on boost gauges while you keep custody of
              your veNFTs.
            </p>
            <p className="mt-4 max-w-md text-sm leading-relaxed text-[#737373]">
              Two execution paths: a shared demo wallet for streaming UX, and a
              user-owned path where your wallet signs every lock and the agent
              acts only as an authorised manager.
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-4">
              <a
                href="https://x.com/AgenttDefi"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 rounded-full border border-white/15 px-4 py-2 text-xs text-[#a3a3a3] transition-colors hover:border-white/30 hover:text-white"
                aria-label="Mezoir on X"
              >
                <SocialX />
                Follow updates
              </a>
              <span className="rounded-full bg-white/5 px-3 py-1.5 text-xs text-[#737373]">
                {networkLabel} · chain {MEZO_NETWORK.chainId}
              </span>
            </div>
          </div>

          <div className="lg:col-span-7">
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-white">
              Infrastructure
            </p>
            <ul className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              <InfraLink
                href="https://mezo.org/"
                label="Mezo"
                subtitle="BitcoinFi L2 · veBTC · veMEZO"
              />
              <InfraLink
                href="https://www.validationcloud.io/mezo"
                label="Validation Cloud"
                subtitle="Dedicated Mezo RPC"
              />
              <InfraLink
                href="https://goldsky.com/"
                label="Goldsky"
                subtitle="Subgraph · mezoir/0.0.3"
              />
              <InfraLink
                href="https://www.supernormal.foundation/"
                label="Supernormal Foundation"
                subtitle="Mezo ecosystem"
              />
              <InfraLink
                href="https://cloud.reown.com"
                label="Reown (WalletConnect)"
                subtitle="Wallet connection"
              />
              <InfraLink
                href="https://vercel.com"
                label="Vercel"
                subtitle="Web hosting"
              />
            </ul>
          </div>
        </div>

        {/* Link grid */}
        <div className="grid grid-cols-2 gap-10 pt-14 sm:grid-cols-3 lg:grid-cols-6">
          <FooterColumn
            title="Product"
            links={[
              { href: "/app", label: "Open app", external: false },
              { href: "/app#run-agent", label: "Run the agent", external: false },
              { href: "/pricing", label: "Pricing", external: false },
              { href: "/app#run-agent", label: "My wallet path", external: false },
            ]}
          />
          <FooterColumn
            title="ve-Economy"
            links={[
              {
                href: "https://mezo.org/docs/learn/vebtc/overview/",
                label: "veBTC",
              },
              {
                href: "https://mezo.org/docs/learn/vemezo/overview/",
                label: "veMEZO",
              },
              {
                href: "https://mezo.org/docs/learn/voting/overview/",
                label: "Voting",
              },
              {
                href: "https://mezo.org/docs/learn/boost/overview/",
                label: "Boost gauges",
              },
              {
                href: "https://mezo.org/docs/learn/pools/overview/",
                label: "Liquidity pools",
              },
            ]}
          />
          <FooterColumn
            title="Developers"
            links={[
              { href: GITHUB, label: "GitHub" },
              { href: DOCS, label: "Operator docs" },
              {
                href: `${DOCS}/USER-GUIDE.md`,
                label: "User guide",
              },
              {
                href: `${DOCS}/RUNBOOK.md`,
                label: "Deployment runbook",
              },
              {
                href: `${GITHUB}/blob/main/mezoir-subgraph`,
                label: "Subgraph source",
              },
            ]}
          />
          <FooterColumn
            title="API & status"
            links={[
              { href: `${AGENT_URL}/health`, label: "Agent health" },
              { href: `${AGENT_URL}/agent/ready`, label: "Full audit" },
              {
                href: `${AGENT_URL}/agent/ready/delegated?vote=true`,
                label: "Delegated readiness",
              },
              {
                href: `${AGENT_URL}/agent/ready/subgraph`,
                label: "Subgraph health",
              },
              {
                href: "https://api.goldsky.com/api/public/project_cmp2yui5905ct01we90crcu19/subgraphs/mezoir/0.0.3/gn",
                label: "Goldsky endpoint",
              },
            ]}
          />
          <FooterColumn
            title="Mezo"
            links={[
              { href: "https://mezo.org/", label: "Mezo home" },
              { href: "https://mezo.org/docs/", label: "Documentation" },
              { href: EXPLORER_BASE, label: "Block explorer" },
              { href: "https://discord.mezo.org", label: "Discord" },
              {
                href: "https://mezo.org/docs/developers/getting-started/configure-environment/",
                label: "Network config",
              },
            ]}
          />
          <FooterColumn
            title="Legal"
            links={[
              {
                href: `${DOCS}/USER-GUIDE.md`,
                label: "Risk disclosure",
              },
              { href: GITHUB, label: "Open source (MIT)" },
              {
                href: "https://mezo.org/",
                label: "Mezo terms",
              },
            ]}
          />
        </div>

        {/* Bottom bar */}
        <div className="mt-14 flex flex-col gap-6 border-t border-white/10 pt-8 lg:flex-row lg:items-end lg:justify-between">
          <div className="space-y-2">
            <p className="text-xs text-[#737373]">© 2026 Mezoir. All rights reserved.</p>
            <p className="max-w-2xl text-xs leading-relaxed text-[#525252]">
              Mezoir is experimental software for Mezo testnet. It is not financial,
              tax, or investment advice. On-chain actions are irreversible. Review
              every transaction in your wallet before signing.
            </p>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-[#737373]">
            <FooterLink href={LIVE_APP}>mezoir.vercel.app</FooterLink>
            <FooterLink href={`${AGENT_URL}/health`}>Agent API</FooterLink>
            <FooterLink href={EXPLORER_BASE}>Explorer</FooterLink>
          </div>
        </div>
      </div>
    </footer>
  );
}
