const PARTNERS = [
  {
    name: "Mezo",
    href: "https://mezo.org/docs/",
    src: "/partners/mezo.svg",
    height: 22,
  },
  {
    name: "Validation Cloud",
    href: "https://www.validationcloud.io/mezo",
    src: "/partners/validation-cloud.png",
    height: 26,
  },
  {
    name: "Goldsky",
    href: "https://goldsky.com/",
    src: "/partners/goldsky.svg",
    height: 24,
  },
  {
    name: "Supernormal Foundation",
    href: "https://www.supernormal.foundation/",
    src: "/partners/supernormal.png",
    height: 32,
  },
] as const;

function PartnerLogo({
  name,
  href,
  src,
  height,
}: (typeof PARTNERS)[number]) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="partner-logo group flex shrink-0 items-center px-2"
      aria-label={name}
    >
      <img
        src={src}
        alt={name}
        height={height}
        className="h-auto w-auto max-w-none object-contain transition-all duration-300 group-hover:scale-[1.02]"
        style={{ height: `${height}px` }}
        loading="lazy"
        decoding="async"
      />
    </a>
  );
}

function MarqueeRow({ ariaHidden }: { ariaHidden?: boolean }) {
  return (
    <div
      className="mezo-marquee-row flex shrink-0 items-center"
      aria-hidden={ariaHidden || undefined}
    >
      {PARTNERS.map((partner) => (
        <PartnerLogo key={partner.name} {...partner} />
      ))}
    </div>
  );
}

export function TrustBar() {
  return (
    <section className="border-b border-[#e5e5e5]/80 bg-[#F9F6F0] py-10">
      <div className="mx-auto max-w-7xl px-6 lg:px-12">
        <p className="text-center text-xs font-medium uppercase tracking-[0.12em] text-[#737373]">
          Built for the Mezo Bitcoin Hackathon · Infrastructure partners
        </p>

        <div className="mezo-marquee relative mt-8">
          <div
            className="pointer-events-none absolute inset-y-0 left-0 z-10 w-16 bg-gradient-to-r from-[#F9F6F0] to-transparent sm:w-24"
            aria-hidden
          />
          <div
            className="pointer-events-none absolute inset-y-0 right-0 z-10 w-16 bg-gradient-to-l from-[#F9F6F0] to-transparent sm:w-24"
            aria-hidden
          />

          <div className="mezo-marquee-track flex w-max items-center">
            <MarqueeRow />
            <MarqueeRow ariaHidden />
          </div>
        </div>
      </div>
    </section>
  );
}
