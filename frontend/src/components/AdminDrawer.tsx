import { useState } from 'react';
import { Pause, Play, RotateCcw, Shield, X, Zap } from 'lucide-react';
import { api } from '../lib/api';

interface AdminDrawerProps {
  open: boolean;
  matchId: string;
  paused: boolean;
  onClose: () => void;
}

export function AdminDrawer({ open, matchId, paused, onClose }: AdminDrawerProps) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  if (!open) return null;

  async function run(label: string, payload: Parameters<typeof api.simulate>[1]) {
    setBusy(true);
    setNotice(null);
    try {
      await api.simulate(matchId, payload);
      setNotice(`${label} done.`);
    } catch {
      setNotice(`${label} failed.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 sm:items-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Admin simulator controls"
    >
      <div className="w-full max-w-md rounded-t-2xl border border-amber-500/40 bg-pitch-900 p-5 sm:rounded-2xl">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-amber-300">
            <Shield className="h-4 w-4" />
            <h2 className="font-display text-sm font-bold">Admin Simulator Controls</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg p-1 text-slate-400 hover:bg-pitch-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => run('Simulator toggle', { action: paused ? 'resume' : 'pause' })}
            className="flex items-center justify-center gap-2 rounded-lg border border-pitch-700 bg-pitch-800 py-2.5 text-xs font-semibold text-white hover:border-amber-400"
          >
            {paused ? <Play className="h-3.5 w-3.5 text-emerald-400" /> : <Pause className="h-3.5 w-3.5 text-amber-400" />}
            {paused ? 'Resume Auto' : 'Pause Auto'}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => run('Reset cycle', { action: 'reset' })}
            className="flex items-center justify-center gap-2 rounded-lg border border-pitch-700 bg-pitch-800 py-2.5 text-xs font-semibold text-white hover:border-amber-400"
          >
            <RotateCcw className="h-3.5 w-3.5" /> New Cycle
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              run('Inject SIX', {
                action: 'ball',
                ball: { runsBatter: 6, extrasRuns: 0, extraType: null, isWicket: false, wicketType: null },
              })
            }
            className="flex items-center justify-center gap-1.5 rounded-lg bg-amber-500/20 py-2.5 text-xs font-semibold text-amber-300 ring-1 ring-amber-500/40 hover:bg-amber-500/30"
          >
            <Zap className="h-3.5 w-3.5" /> Inject 6
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              run('Inject WICKET', {
                action: 'ball',
                ball: { runsBatter: 0, extrasRuns: 0, extraType: null, isWicket: true, wicketType: 'bowled' },
              })
            }
            className="flex items-center justify-center gap-1.5 rounded-lg bg-red-500/20 py-2.5 text-xs font-semibold text-red-300 ring-1 ring-red-500/40 hover:bg-red-500/30"
          >
            <Zap className="h-3.5 w-3.5" /> Inject Wicket
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              run('Inject Wide', {
                action: 'ball',
                ball: { runsBatter: 0, extrasRuns: 1, extraType: 'wide', isWicket: false, wicketType: null },
              })
            }
            className="rounded-lg border border-purple-500/40 bg-purple-500/15 py-2.5 text-xs font-semibold text-purple-200 hover:bg-purple-500/25"
          >
            Inject Wide
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => run('Random ball', { action: 'ball' })}
            className="rounded-lg bg-emerald-500 py-2.5 text-xs font-semibold text-pitch-950 hover:bg-emerald-400"
          >
            Bowl Next Ball
          </button>
        </div>
        {notice && <p className="mt-3 text-center text-xs text-emerald-300">{notice}</p>}
      </div>
    </div>
  );
}
