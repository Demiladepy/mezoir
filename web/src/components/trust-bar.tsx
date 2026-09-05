const SPONSORS = [
  { label: "Mezo", href: "https://mezo.org/docs/" },
  { label: "Validation Cloud", href: "https://www.validationcloud.io/mezo" },
  { label: "Goldsky", href: "https://goldsky.com/" },
  { label: "Supernormal", href: "https://www.supernormal.foundation/" },
] as const;

export function TrustBar() {
  return (
    <section className="border-b border-[#e5e5e5]/80 bg-[#F9F6F0] py-10">
      <div className="mx-auto max-w-7xl px-6 lg:px-12">
        <p className="text-center text-xs font-medium uppercase tracking-[0.12em] text-[#737373]">
          Built for the Mezo Bitcoin Hackathon · Infrastructure partners
        </p>
        <ul className="mt-6 flex flex-wrap items-center justify-center gap-x-10 gap-y-4">
          {SPONSORS.map(({ label, href }) => (
            <li key={label}>
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="text-sm font-semibold tracking-tight text-[#a3a3a3] transition-colors hover:text-[#525252]"
              >
                {label}
              </a>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
