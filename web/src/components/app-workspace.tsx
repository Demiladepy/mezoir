import { StatusStrip } from "@/components/status-strip";
import { Dashboard } from "@/components/dashboard";
import { SignInPanel } from "@/components/sign-in";
import { WalletHome } from "@/components/wallet-home";

export function AppWorkspace() {
  return (
    <main className="mx-auto w-full max-w-7xl px-6 pb-20 pt-10 lg:px-12 lg:pt-12">
      <div className="mb-8 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.14em] text-[#737373]">
            Workspace
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-black">
            Positions and agent
          </h1>
          <p className="mt-2 max-w-xl text-sm text-[#525252]">
            Sign in, review your ve positions, then run a plan your wallet signs.
            The agent votes and pokes as an authorised manager.
          </p>
        </div>
        <StatusStrip />
      </div>

      <div className="mezo-card mb-8 px-6 py-5 lg:px-8">
        <p className="mb-3 text-xs font-medium uppercase tracking-[0.12em] text-[#737373]">
          Account
        </p>
        <SignInPanel />
      </div>

      <Dashboard requireSession />

      <div className="mt-12">
        <WalletHome />
      </div>
    </main>
  );
}
