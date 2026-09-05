import { lazy, Suspense, useEffect, useState } from "react";

import { AnnouncementBar } from "@/components/announcement-bar";
import { Dashboard } from "@/components/dashboard";
import { FeatureGrid } from "@/components/feature-grid";
import { Footer } from "@/components/footer";
import { Header } from "@/components/header";
import { HeroSection } from "@/components/hero-section";
import { Reveal } from "@/components/motion";
import { Pricing } from "@/components/pricing";
import { SignInPanel } from "@/components/sign-in";
import { TrustBar } from "@/components/trust-bar";
import { Web3Provider } from "@/components/providers/web3-provider";

const WalletHome = lazy(() =>
  import("@/components/wallet-home").then((m) => ({ default: m.WalletHome })),
);

function usePathname() {
  const [pathname, setPathname] = useState(() => window.location.pathname);

  useEffect(() => {
    const onNavigate = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", onNavigate);
    return () => window.removeEventListener("popstate", onNavigate);
  }, []);

  return pathname;
}

function HomePage() {
  return (
    <>
      <HeroSection />
      <TrustBar />
      <FeatureGrid />

      <main className="mx-auto w-full max-w-7xl px-6 pb-20 pt-16 lg:px-12 lg:pt-20">
        <Reveal delay={40}>
          <div className="mb-3">
            <h2 className="text-2xl font-semibold tracking-tight text-black">
              Your workspace
            </h2>
            <p className="mt-2 text-sm text-[#525252]">
              Sign in to see your positions, or run the agent on testnet.
            </p>
          </div>
        </Reveal>

        <Reveal delay={60}>
          <div className="mezo-card mb-8 px-6 py-5 lg:px-8">
            <SignInPanel />
          </div>
        </Reveal>

        <Reveal delay={80}>
          <Dashboard />
        </Reveal>

        <div className="mt-16 space-y-10 lg:mt-20 lg:space-y-14">
          <Suspense
            fallback={
              <div className="mezo-card py-16 text-center text-sm text-[#737373]">
                Loading…
              </div>
            }
          >
            <WalletHome />
          </Suspense>
        </div>
      </main>
    </>
  );
}

export default function App() {
  const pathname = usePathname();
  const isPricing = pathname === "/pricing";

  return (
    <Web3Provider>
      <div className="relative min-h-screen overflow-x-hidden bg-[#F9F6F0] font-sans text-black">
        <AnnouncementBar />
        <Header />

        {isPricing ? (
          <main>
            <Pricing />
          </main>
        ) : (
          <HomePage />
        )}

        <Footer />
      </div>
    </Web3Provider>
  );
}
