export function MezoVideo() {
  return (
    <div className="mezo-card overflow-hidden p-2 sm:p-3">
      <div className="relative aspect-video w-full overflow-hidden rounded-2xl bg-[#fafafa] ring-1 ring-[#e5e5e5]">
        <video
          className="h-full w-full object-cover"
          src="/mezo_video.mp4"
          autoPlay
          muted
          loop
          playsInline
          controls
          preload="metadata"
          aria-label="Mezo ve-economy overview"
        />
      </div>
    </div>
  );
}
