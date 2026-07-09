export default function Home() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-2 bg-neutral-950 p-8 text-center text-white">
      <h1 className="text-lg font-medium">Intelzo embed widget</h1>
      <p className="max-w-md text-sm text-white/60">
        This app serves <code>/widget.js</code> (the floating-button loader tenant sites embed) and{" "}
        <code>/session</code> (the iframe content it opens). There&apos;s no standalone page to visit
        here directly — see <code>document/Phases/phase-3-portal-and-embed.md</code>.
      </p>
    </div>
  );
}
