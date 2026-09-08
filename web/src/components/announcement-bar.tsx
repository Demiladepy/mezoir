import { MEZO_NETWORK } from "@/lib/network";

export function AnnouncementBar() {
  return (
    <div className="border-b border-[#e5e5e5] bg-white/80 text-center">
      <p className="px-4 py-2.5 text-xs text-[#525252] sm:text-sm">
        Mezoir is live on Mezo {MEZO_NETWORK.name} · User-owned ve positions ·{" "}
        <a
          href="https://github.com/Demiladepy/mezoir"
          target="_blank"
          rel="noopener noreferrer"
          className="font-medium text-[#e91e63] underline-offset-2 hover:underline"
        >
          View on GitHub
        </a>
      </p>
    </div>
  );
}
