import { useEffect, useState } from "react";

import { AnnouncementBar } from "@/components/announcement-bar";
import { AppWorkspace } from "@/components/app-workspace";
import { RecentActivityPanel } from "@/components/dashboard";
import { FeatureGrid } from "@/components/feature-grid";
import { Footer } from "@/components/footer";
import { Header } from "@/components/header";
import { HeroSection } from "@/components/hero-section";
import { Reveal } from "@/components/motion";
import { Pricing } from "@/components/pricing";
import { SessionProvider } from "@/components/session";
import { TrustBar } from "@/components/trust-bar";
import { Web3Provider } from "@/components/providers/web3-provider";
import { navigate } from "@/lib/navigate";

function usePathname() {
  const [pathname, setPathname] = useState(() => window.location.pathname);

  useEffect(() => {
    const onNavigate = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", onNavigate);
    return () => window.removeEventListener("popstate", onNavigate);
  }, []);

  useEffect(() => {
    if (pathname === "/app" && window.location.hash === "#run-agent") {
      requestAnimationFrame(() => {
        document.getElementById("run-agent")?.scrollIntoView({ behavior: "smooth" });
      });
    }
  }, [pathname]);

  return pathname;
}

function HomePage() {
  return (
    <>
      <HeroSection />
      <TrustBar />
      <FeatureGrid />

      <section className="mx-auto w-full max-w-7xl px-6 py-16 lg:px-12 lg:py-20">
        <Reveal>
          <div className="mezo-card flex flex-col items-start justify-between gap-6 p-8 lg:flex-row lg:items-center lg:p-10">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-black">
                Open the workspace
              </h2>
              <p className="mt-2 max-w-xl text-sm leading-relaxed text-[#525252]">
                Connect, sign in, and run the user-owned path: you sign locks and
                delegation; the agent votes and pokes.
              </p>
            </div>
            <button
              type="button"
              onClick={() => navigate("/app")}
              className="mezo-cta-primary"
            >
              Launch app
            </button>
          </div>
        </Reveal>

        <div className="mt-10">
          <RecentActivityPanel />
        </div>
      </section>
    </>
  );
}

export default function App() {
  const pathname = usePathname();
  const isPricing = pathname === "/pricing";
  const isApp = pathname === "/app";

  return (
    <Web3Provider>
      <SessionProvider>
        <div className="relative min-h-screen overflow-x-hidden bg-[#F9F6F0] font-sans text-black">
          <AnnouncementBar />
          <Header />

          {isPricing ? (
            <main>
              <Pricing />
            </main>
          ) : isApp ? (
            <AppWorkspace />
          ) : (
            <HomePage />
          )}

          <Footer />
        </div>
      </SessionProvider>
    </Web3Provider>
  );
}
