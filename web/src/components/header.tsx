import { ConnectButton } from "@rainbow-me/rainbowkit";
import { useEffect, useState } from "react";

import { Logo } from "@/components/logo";
import { Reveal } from "@/components/motion";

const NAV = [
  { label: "Pricing", href: "/pricing" },
  { label: "Docs", href: "https://mezo.org/docs/", external: true },
  { label: "GitHub", href: "https://github.com/Demiladepy/mezoir", external: true },
] as const;

const pillButtonClass = "mezo-cta-primary whitespace-nowrap";

function WalletButton() {
  return (
    <ConnectButton.Custom>
      {({
        account,
        chain,
        openAccountModal,
        openChainModal,
        openConnectModal,
        mounted,
      }) => {
        const ready = mounted;
        const connected = ready && account && chain;

        return (
          <div
            {...(!ready && {
              "aria-hidden": true,
              style: {
                opacity: 0,
                pointerEvents: "none",
                userSelect: "none",
              },
            })}
          >
            {!connected ? (
              <button
                type="button"
                onClick={openConnectModal}
                className={pillButtonClass}
              >
                Connect wallet
              </button>
            ) : chain.unsupported ? (
              <button
                type="button"
                onClick={openChainModal}
                className={pillButtonClass}
              >
                Wrong network
              </button>
            ) : (
              <button
                type="button"
                onClick={openAccountModal}
                className={pillButtonClass}
              >
                {account.displayName}
              </button>
            )}
          </div>
        );
      }}
    </ConnectButton.Custom>
  );
}

export function Header() {
  const [mounted, setMounted] = useState(false);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={`sticky top-0 z-50 border-b border-transparent bg-[#F9F6F0]/95 backdrop-blur-md transition-all duration-200 ${
        scrolled ? "border-[#e5e5e5] shadow-sm" : ""
      }`}
    >
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-6 py-4 lg:px-12 lg:py-5">
        <Reveal className="shrink-0" delay={0}>
          <a href="/" className="group" aria-label="Mezoir home">
            <Logo size="md" />
          </a>
        </Reveal>

        <Reveal
          className="hidden flex-1 items-center justify-center gap-8 md:flex"
          delay={60}
        >
          <nav className="flex items-center gap-8">
            {NAV.map(({ label, href, ...rest }) => (
              <a
                key={label}
                href={href}
                {...("external" in rest && rest.external
                  ? { target: "_blank", rel: "noopener noreferrer" }
                  : {})}
                className="text-sm font-medium text-[#525252] transition-colors hover:text-black"
              >
                {label}
              </a>
            ))}
          </nav>
        </Reveal>

        <Reveal className="flex shrink-0 items-center gap-3" delay={120}>
          <a
            href="/#run-agent"
            className="hidden text-sm font-medium text-[#525252] transition-colors hover:text-black sm:inline"
          >
            Run agent
          </a>
          {mounted ? (
            <WalletButton />
          ) : (
            <button type="button" className={pillButtonClass}>
              Connect wallet
            </button>
          )}
        </Reveal>
      </div>
    </header>
  );
}
