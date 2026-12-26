import { Sparkles, Trophy } from 'lucide-react';
import type { BallRecord, InningsSummaryRecord } from '../types';

interface CommentaryFeedProps {
  balls: BallRecord[];
  summaries: InningsSummaryRecord[];
  loading: boolean;
}

function outcomeBadge(ball: BallRecord): { label: string; cls: string } {
  if (ball.isWicket) return { label: 'W', cls: 'bg-red-500 text-white shadow-red-500/30 shadow-sm' };
  if (ball.runsBatter === 6) return { label: '6', cls: 'bg-amber-500 text-pitch-950 font-extrabold' };
  if (ball.runsBatter === 4) return { label: '4', cls: 'bg-blue-500 text-white' };
  if (ball.extraType === 'wide') return { label: `${ball.totalRuns}Wd`, cls: 'bg-purple-500/30 text-purple-200 border border-purple-500/40' };
  if (ball.extraType === 'no_ball') return { label: `${ball.totalRuns}Nb`, cls: 'bg-purple-500/30 text-purple-200 border border-purple-500/40' };
  if (ball.runsBatter === 0 && ball.extrasRuns === 0) return { label: '•', cls: 'bg-pitch-800 text-slate-400 border border-pitch-700' };
  return { label: String(ball.totalRuns), cls: 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' };
}

export function CommentaryFeed({ balls, summaries, loading }: CommentaryFeedProps) {
  if (loading && balls.length === 0) {
    return (
      <div className="space-y-3" aria-busy="true">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="h-20 animate-pulse rounded-xl border border-pitch-700/50 bg-pitch-900" />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* G2 Innings Summary Cards */}
      {summaries.map((sum) => (
        <div
          key={`${sum.cycle}-${sum.innings}`}
          className="rounded-xl border border-emerald-500/35 bg-gradient-to-br from-emerald-950/50 to-pitch-900 p-4"
        >
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-emerald-300">
            <Trophy className="h-4 w-4" />
            <span>Innings {sum.innings} AI Summary</span>
          </div>
          <p className="mt-1.5 text-sm font-medium text-white">{sum.summary}</p>
          <ul className="mt-2.5 space-y-1 text-xs text-slate-300">
            {sum.highlights.map((h, idx) => (
              <li key={idx} className="flex gap-2">
                <span className="font-bold text-emerald-400">{idx + 1}.</span>
                <span>{h}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}

      {balls.length === 0 ? (
        <div className="rounded-xl border border-pitch-700/70 bg-pitch-900 p-8 text-center text-sm text-slate-400">
          Waiting for the next delivery from the live simulator...
        </div>
      ) : (
        balls.map((ball) => {
          const badge = outcomeBadge(ball);
          return (
            <article
              key={ball.seq}
              className="animate-slide-in rounded-xl border border-pitch-700/70 bg-pitch-900/90 p-3.5 transition hover:border-pitch-600"
            >
              <div className="flex items-start gap-3">
                <div className="flex flex-col items-center gap-1 pt-0.5">
                  <span
                    className={`flex h-9 w-9 items-center justify-center rounded-lg text-xs font-bold tabular-nums ${badge.cls}`}
                  >
                    {badge.label}
                  </span>
                  <span className="text-[10px] font-semibold text-slate-400 tabular-nums">
                    {ball.ballLabel}
                  </span>
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-slate-200">
                      {ball.bowler} <span className="text-slate-500">to</span> {ball.batter}
                    </p>
                    <span className="rounded bg-pitch-950 px-1.5 py-0.5 text-[10px] text-slate-500 tabular-nums">
                      seq #{ball.seq}
                    </span>
                  </div>

                  {ball.commentary ? (
                    <p className="mt-1.5 text-sm leading-relaxed text-slate-200">{ball.commentary}</p>
                  ) : (
                    <div className="mt-1.5 flex items-center gap-1.5 text-xs text-slate-400">
                      <Sparkles className="h-3 w-3 animate-pulse text-emerald-400" />
                      <span>Generating live commentary...</span>
                    </div>
                  )}

                  {ball.isWicket && ball.dismissedBatter && (
                    <p className="mt-1.5 text-xs font-medium text-red-300">
                      Wicket: {ball.dismissedBatter} ({(ball.wicketType || 'out').replace('_', ' ')})
                    </p>
                  )}
                </div>
              </div>
            </article>
          );
        })
      )}
    </div>
  );
}
