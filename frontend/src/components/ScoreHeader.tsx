import { Bell, BellOff, LogIn, LogOut, Shield, Wifi, WifiOff } from 'lucide-react';
import type { PublicUser, ScoreboardSnapshot } from '../types';

export type ConnectionState = 'connecting' | 'connected' | 'reconnecting' | 'offline';

interface ScoreHeaderProps {
  title: string;
  teamA: string;
  teamB: string;
  scorecard: ScoreboardSnapshot | null;
  lastSix: Array<{ seq: number; label: string; isWicket: boolean; runsBatter: number; extraType: string | null }>;
  connection: ConnectionState;
  lastSyncedSeq: number;
  offlineSavedAt: string | null;
  user: PublicUser | null;
  pushSubscribed: boolean;
  onTogglePush: () => void;
  onOpenAuth: () => void;
  onLogout: () => void;
  onOpenAdmin: () => void;
}

function chipColor(item: { label: string; isWicket: boolean; runsBatter: number; extraType: string | null }): string {
  if (item.isWicket) return 'bg-red-500/20 text-red-300 border-red-500/40';
  if (item.runsBatter === 6) return 'bg-amber-500/20 text-amber-300 border-amber-500/40';
  if (item.runsBatter === 4) return 'bg-blue-500/20 text-blue-300 border-blue-500/40';
  if (item.extraType === 'wide' || item.extraType === 'no_ball') {
    return 'bg-purple-500/20 text-purple-300 border-purple-500/40';
  }
  return 'bg-pitch-800 text-slate-300 border-pitch-700';
}

export function ScoreHeader({
  title,
  teamA,
  teamB,
  scorecard,
  lastSix,
  connection,
  lastSyncedSeq,
  offlineSavedAt,
  user,
  pushSubscribed,
  onTogglePush,
  onOpenAuth,
  onLogout,
  onOpenAdmin,
}: ScoreHeaderProps) {
  const isLive = connection === 'connected';

  return (
    <header className="sticky top-0 z-30 border-b border-pitch-700/80 bg-pitch-950/95 backdrop-blur-md">
      {/* Top Utility Bar */}
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-2.5">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-emerald-500/15 ring-1 ring-emerald-500/40">
            <span className="font-display text-sm font-bold text-emerald-400">KB</span>
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-display text-sm font-bold tracking-tight text-white">Krikbuzz Live</span>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
                  isLive
                    ? 'bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30'
                    : connection === 'offline'
                    ? 'bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/30'
                    : 'bg-slate-700/50 text-slate-300'
                }`}
              >
                {isLive ? (
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
                ) : connection === 'offline' ? (
                  <WifiOff className="h-2.5 w-2.5" />
                ) : (
                  <Wifi className="h-2.5 w-2.5" />
                )}
                {connection === 'connected' ? 'LIVE' : connection}
              </span>
            </div>
            <p className="truncate text-[11px] text-slate-400">{title}</p>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onTogglePush}
            title="Toggle wicket push alerts"
            aria-label="Toggle wicket push alerts"
            className={`rounded-lg border p-2 transition ${
              pushSubscribed
                ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                : 'border-pitch-700 bg-pitch-900 text-slate-300 hover:border-slate-500'
            }`}
          >
            {pushSubscribed ? <Bell className="h-4 w-4" /> : <BellOff className="h-4 w-4" />}
          </button>

          {user?.role === 'admin' && (
            <button
              type="button"
              onClick={onOpenAdmin}
              aria-label="Open admin simulator controls"
              className="flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/20"
            >
              <Shield className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Admin</span>
            </button>
          )}

          {user ? (
            <button
              type="button"
              onClick={onLogout}
              aria-label={`Sign out ${user.name}`}
              className="flex items-center gap-1.5 rounded-lg border border-pitch-700 bg-pitch-900 px-2.5 py-1.5 text-xs text-slate-200 hover:border-slate-500"
            >
              <span className="hidden max-w-[90px] truncate sm:inline">{user.name}</span>
              <LogOut className="h-3.5 w-3.5 text-slate-400" />
            </button>
          ) : (
            <button
              type="button"
              onClick={onOpenAuth}
              className="flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-pitch-950 transition hover:bg-emerald-400"
            >
              <LogIn className="h-3.5 w-3.5" />
              <span>Sign in</span>
            </button>
          )}
        </div>
      </div>

      {/* Offline Banner */}
      {connection === 'offline' && (
        <div className="border-t border-amber-500/30 bg-amber-500/10 px-4 py-1.5 text-center text-xs text-amber-200">
          Offline mode — showing cached scorecard
          {offlineSavedAt ? ` (last synced ${new Date(offlineSavedAt).toLocaleTimeString()})` : ''}.
          Missed balls will replay automatically when reconnected.
        </div>
      )}

      {/* Main Scoreboard Strip */}
      <div className="mx-auto max-w-6xl px-4 pb-3 pt-1">
        <div
          className="rounded-xl border border-pitch-700/80 bg-gradient-to-br from-pitch-900 to-pitch-800/80 p-3.5 shadow-lg"
          aria-live="polite"
        >
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <span className="font-semibold text-slate-200">{scorecard?.battingTeam || teamA}</span>
                <span>vs</span>
                <span>{scorecard?.bowlingTeam || teamB}</span>
                {scorecard && (
                  <span className="rounded bg-pitch-950/70 px-1.5 py-0.5 text-[10px] text-slate-400 tabular-nums">
                    Inns {scorecard.innings} · Cycle #{scorecard.cycle} · seq #{lastSyncedSeq}
                  </span>
                )}
              </div>
              <div className="mt-1 flex items-baseline gap-2.5">
                <span className="font-display text-3xl font-bold tracking-tight text-white tabular-nums sm:text-4xl">
                  {scorecard ? `${scorecard.runs}/${scorecard.wickets}` : '0/0'}
                </span>
                <span className="text-sm font-medium text-slate-300 tabular-nums">
                  ({scorecard?.overs || '0.0'} ov)
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 text-xs tabular-nums">
              <div className="rounded-lg bg-pitch-950/60 px-2.5 py-1.5">
                <span className="block text-[10px] uppercase text-slate-400">CRR</span>
                <span className="font-semibold text-emerald-300">
                  {scorecard ? scorecard.runRate.toFixed(2) : '0.00'}
                </span>
              </div>
              {scorecard?.target !== null && scorecard?.target !== undefined && (
                <>
                  <div className="rounded-lg bg-pitch-950/60 px-2.5 py-1.5">
                    <span className="block text-[10px] uppercase text-slate-400">Target</span>
                    <span className="font-semibold text-amber-300">{scorecard.target}</span>
                  </div>
                  {scorecard.requiredRunRate !== null && (
                    <div className="rounded-lg bg-pitch-950/60 px-2.5 py-1.5">
                      <span className="block text-[10px] uppercase text-slate-400">RRR</span>
                      <span className="font-semibold text-blue-300">{scorecard.requiredRunRate.toFixed(2)}</span>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>

          {scorecard?.resultText && (
            <div className="mt-2 rounded-lg bg-emerald-500/15 px-3 py-1.5 text-xs font-semibold text-emerald-300">
              {scorecard.resultText}
            </div>
          )}

          {/* Active Players & Last 6 Balls */}
          <div className="mt-3 flex flex-col justify-between gap-2 border-t border-pitch-700/60 pt-2.5 sm:flex-row sm:items-center">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-300">
              {scorecard?.currentStriker && (
                <span>
                  <span className="font-semibold text-white">{scorecard.currentStriker}*</span>
                  {scorecard.currentNonStriker ? ` & ${scorecard.currentNonStriker}` : ''}
                </span>
              )}
              {scorecard?.currentBowler && (
                <span className="text-slate-400">
                  Bowl: <span className="text-slate-200">{scorecard.currentBowler}</span>
                </span>
              )}
            </div>

            <div className="flex items-center gap-1.5" aria-label="Recent deliveries">
              {lastSix.length === 0 ? (
                <span className="text-[11px] text-slate-500">Waiting for first ball...</span>
              ) : (
                lastSix.map((item) => (
                  <span
                    key={item.seq}
                    className={`inline-flex h-6 min-w-[26px] items-center justify-center rounded-md border px-1 text-[11px] font-bold tabular-nums ${chipColor(
                      item
                    )}`}
                  >
                    {item.label}
                  </span>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </header>
  );
}
