export default function Home() {
  return (
    <main className="min-h-screen flex flex-col items-center justify-center bg-slate-950 text-slate-100">
      <div className="max-w-md text-center space-y-4">
        <h1 className="text-3xl font-bold tracking-tight">SOC Intel Platform</h1>
        <p className="text-slate-400 text-sm">
          Enterprise-grade Security Operations Center Intelligence Platform
        </p>
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-900/40 border border-emerald-700/50 text-emerald-400 text-xs font-medium">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
          Backend Connected
        </div>
      </div>
    </main>
  );
}
