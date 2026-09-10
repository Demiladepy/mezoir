import { ConnectButton } from "@rainbow-me/rainbowkit";
import { useEffect, useState } from "react";

import { Logo } from "@/components/logo";
import { Reveal } from "@/components/motion";
import { useSession } from "@/components/session";
import { MEZO_NETWORK } from "@/lib/network";
import { isInternalPath, navigate } from "@/lib/navigate";

const NAV = [
  { label: "App", href: "/app" },
  { label: "Pricing", href: "/pricing" },
  { label: "Docs", href: "https://mezo.org/docs/", external: true },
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

function NavLink({
  href,
  children,
  external,
}: {
  href: string;
  children: string;
  external?: boolean;
}) {
  if (external || !isInternalPath(href)) {
    return (
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="text-sm font-medium text-[#525252] transition-colors hover:text-black"
      >
        {children}
      </a>
    );
  }
  const active = window.location.pathname === href;
  return (
    <a
      href={href}
      onClick={(e) => {
        e.preventDefault();
        navigate(href);
      }}
      className={`text-sm font-medium transition-colors hover:text-black ${
        active ? "text-black" : "text-[#525252]"
      }`}
    >
      {children}
    </a>
  );
}

export function Header() {
  const [mounted, setMounted] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const { user } = useSession();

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
          <a
            href="/"
            className="group"
            aria-label="Mezoir home"
            onClick={(e) => {
              e.preventDefault();
              navigate("/");
            }}
          >
            <Logo size="md" />
          </a>
        </Reveal>

        <Reveal
          className="hidden flex-1 items-center justify-center gap-8 md:flex"
          delay={60}
        >
          <nav className="flex items-center gap-8">
            {NAV.map(({ label, href, ...rest }) => (
              <NavLink
                key={label}
                href={href}
                external={"external" in rest && rest.external}
              >
                {label}
              </NavLink>
            ))}
          </nav>
        </Reveal>

        <Reveal className="flex shrink-0 items-center gap-3" delay={120}>
          <span className="hidden rounded-full border border-[#e5e5e5] bg-white px-3 py-1 text-[11px] font-medium uppercase tracking-[0.08em] text-[#737373] sm:inline">
            {MEZO_NETWORK.name}
            {user ? " · in" : ""}
          </span>
          <a
            href="/app"
            onClick={(e) => {
              e.preventDefault();
              navigate("/app");
            }}
            className="hidden text-sm font-medium text-[#525252] transition-colors hover:text-black sm:inline"
          >
            Open app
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
