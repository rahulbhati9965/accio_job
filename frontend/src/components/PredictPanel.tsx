import { useState } from 'react';
import { Award, CheckCircle2, Lock, Target } from 'lucide-react';
import { ApiError, api } from '../lib/api';
import type {
  LeaderboardEntry,
  NextPredictableOver,
  PredictionBucket,
  PredictionRecord,
  PublicUser,
} from '../types';

interface PredictPanelProps {
  matchId: string;
  user: PublicUser | null;
  nextOver: NextPredictableOver;
  leaderboard: LeaderboardEntry[];
  myPredictions: PredictionRecord[];
  onRefreshLeaderboard: () => Promise<void>;
  onRequireAuth: () => void;
}

const BUCKETS: Array<{ value: PredictionBucket; label: string; desc: string }> = [
  { value: '0-5', label: '0–5 Runs', desc: 'Tight over' },
  { value: '6-10', label: '6–10 Runs', desc: 'Balanced over' },
  { value: '11+', label: '11+ Runs', desc: 'Big over' },
];

export function PredictPanel({
  matchId,
  user,
  nextOver,
  leaderboard,
  myPredictions,
  onRefreshLeaderboard,
  onRequireAuth,
}: PredictPanelProps) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const alreadyPicked = myPredictions.find(
    (p) => p.innings === nextOver.innings && p.over === nextOver.over && p.scoredAt === null
  );

  async function handlePredict(bucket: PredictionBucket) {
    if (!user) {
      onRequireAuth();
      return;
    }
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      await api.submitPrediction(matchId, nextOver.innings, nextOver.over, bucket);
      setSuccess(`Locked in ${bucket} runs for Innings ${nextOver.innings}, Over ${nextOver.over}!`);
      await onRefreshLeaderboard();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not submit prediction.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-4">
      {/* Prediction Card */}
      <section className="rounded-xl border border-pitch-700 bg-pitch-900 p-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Target className="h-4 w-4 text-emerald-400" />
            <h2 className="font-display text-sm font-bold text-white">
              Predict Innings {nextOver.innings} · Over {nextOver.over}
            </h2>
          </div>
          {nextOver.isOpen ? (
            <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase text-emerald-300">
              Open
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase text-amber-300">
              <Lock className="h-3 w-3" /> Locked
            </span>
          )}
        </div>

        <p className="mt-1 text-xs text-slate-400">
          Exact bucket: <strong className="text-emerald-300">+10 pts</strong> · Adjacent bucket:{' '}
          <strong className="text-blue-300">+3 pts</strong> · Locks on first ball of the over.
        </p>

        {!nextOver.isOpen && nextOver.reason && (
          <p className="mt-2 rounded-lg bg-pitch-950/70 px-3 py-2 text-xs text-amber-300">
            {nextOver.reason}
          </p>
        )}

        <div className="mt-3 grid grid-cols-3 gap-2">
          {BUCKETS.map((b) => {
            const isPicked = alreadyPicked?.bucket === b.value;
            return (
              <button
                key={b.value}
                type="button"
                disabled={submitting || !nextOver.isOpen || Boolean(alreadyPicked)}
                onClick={() => handlePredict(b.value)}
                className={`rounded-xl border px-2 py-3 text-center transition focus:outline-none focus:ring-2 focus:ring-emerald-400 disabled:cursor-not-allowed ${
                  isPicked
                    ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                    : 'border-pitch-700 bg-pitch-800/80 text-white hover:border-emerald-400/70 hover:bg-pitch-800 disabled:opacity-50'
                }`}
              >
                <span className="block font-display text-sm font-bold">{b.label}</span>
                <span className="mt-0.5 block text-[10px] text-slate-400">{b.desc}</span>
              </button>
            );
          })}
        </div>

        {alreadyPicked && (
          <div className="mt-2.5 flex items-center gap-1.5 text-xs text-emerald-300">
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span>
              Your pick for Over {nextOver.over}: <strong>{alreadyPicked.bucket}</strong> (awaiting result)
            </span>
          </div>
        )}
        {success && <p className="mt-2 text-xs font-medium text-emerald-300">{success}</p>}
        {error && <p className="mt-2 text-xs font-medium text-red-300">{error}</p>}
      </section>

      {/* Live Leaderboard */}
      <section className="rounded-xl border border-pitch-700 bg-pitch-900 p-4">
        <div className="flex items-center gap-2">
          <Award className="h-4 w-4 text-amber-400" />
          <h2 className="font-display text-sm font-bold text-white">Live Leaderboard</h2>
        </div>

        {leaderboard.length === 0 ? (
          <p className="mt-3 text-xs text-slate-400">
            No predictions scored yet. Make a pick above to claim the #1 spot!
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-pitch-700 text-[10px] uppercase text-slate-400">
                <tr>
                  <th className="py-1.5 pr-2">#</th>
                  <th className="py-1.5 pr-2">Fan</th>
                  <th className="py-1.5 px-2 text-right">Exact</th>
                  <th className="py-1.5 px-2 text-right">Adj</th>
                  <th className="py-1.5 pl-2 text-right">Pts</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-pitch-800">
                {leaderboard.map((entry) => (
                  <tr
                    key={entry.userId}
                    className={user?.id === entry.userId ? 'bg-emerald-500/10 text-emerald-200' : 'text-slate-200'}
                  >
                    <td className="py-2 pr-2 font-bold tabular-nums">{entry.rank}</td>
                    <td className="py-2 pr-2 font-medium">{entry.name}</td>
                    <td className="py-2 px-2 text-right text-slate-400 tabular-nums">{entry.exactHits}</td>
                    <td className="py-2 px-2 text-right text-slate-400 tabular-nums">{entry.adjacentHits}</td>
                    <td className="py-2 pl-2 text-right font-bold text-amber-300 tabular-nums">{entry.points}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Personal History */}
      {user && myPredictions.length > 0 && (
        <section className="rounded-xl border border-pitch-700 bg-pitch-900 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Your Recent Picks</h3>
          <div className="mt-2 space-y-1.5">
            {myPredictions.slice(0, 6).map((p) => (
              <div
                key={p.id}
                className="flex items-center justify-between rounded-lg bg-pitch-950/60 px-3 py-2 text-xs tabular-nums"
              >
                <span className="text-slate-300">
                  Inns {p.innings} · Over {p.over} · <strong>{p.bucket}</strong>
                </span>
                {p.pointsAwarded === null ? (
                  <span className="text-slate-500">Pending</span>
                ) : (
                  <span
                    className={
                      p.pointsAwarded === 10
                        ? 'font-bold text-emerald-400'
                        : p.pointsAwarded === 3
                        ? 'font-semibold text-blue-300'
                        : 'text-slate-500'
                    }
                  >
                    {p.actualRuns} runs ({p.actualBucket}) · +{p.pointsAwarded} pts
                  </span>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
