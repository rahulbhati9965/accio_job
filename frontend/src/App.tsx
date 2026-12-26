import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { MessageCircle, Radio, Sparkles, Trophy } from 'lucide-react';
import { AdminDrawer } from './components/AdminDrawer';
import { AskPanel } from './components/AskPanel';
import { AuthModal } from './components/AuthModal';
import { ChatPanel } from './components/ChatPanel';
import { CommentaryFeed } from './components/CommentaryFeed';
import { PredictPanel } from './components/PredictPanel';
import { ScoreHeader, type ConnectionState } from './components/ScoreHeader';
import { api, clearAuth, getStoredUser } from './lib/api';
import { loadOfflineSnapshot, saveOfflineSnapshot } from './lib/offlineStore';
import { subscribeToWicketAlerts } from './lib/push';
import type {
  BallRecord,
  ChatMessageRecord,
  InningsSummaryRecord,
  LeaderboardEntry,
  MatchDetail,
  NextPredictableOver,
  PredictionRecord,
  PublicUser,
  ScoreboardSnapshot,
  WsMessage,
} from './types';

const MATCH_ID = 'demo';
type TabId = 'live' | 'predict' | 'chat' | 'ask';

function buildWsUrl(since: number): string {
  const configuredWs = (import.meta.env.VITE_WS_URL as string | undefined)?.replace(/\/+$/, '');
  const configuredApi = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/+$/, '');
  let base: string;
  if (configuredWs) {
    base = configuredWs.endsWith('/ws') ? configuredWs : `${configuredWs}/ws`;
  } else if (configuredApi) {
    base = `${configuredApi.replace(/^http/i, 'ws')}/ws`;
  } else {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    base = `${proto}//${window.location.host}/ws`;
  }
  return `${base}?matchId=${encodeURIComponent(MATCH_ID)}&since=${since}`;
}

export default function App() {
  const [tab, setTab] = useState<TabId>('live');
  const [user, setUser] = useState<PublicUser | null>(() => getStoredUser());
  const [authOpen, setAuthOpen] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);

  const [match, setMatch] = useState<MatchDetail | null>(null);
  const [scorecard, setScorecard] = useState<ScoreboardSnapshot | null>(null);
  const [nextOver, setNextOver] = useState<NextPredictableOver>({
    innings: 1,
    over: 1,
    isOpen: true,
    reason: null,
  });
  const [balls, setBalls] = useState<BallRecord[]>([]);
  const [summaries, setSummaries] = useState<InningsSummaryRecord[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatMessageRecord[]>([]);
  const [leaderboard, setLeaderboard] = useState<LeaderboardEntry[]>([]);
  const [myPredictions, setMyPredictions] = useState<PredictionRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [connection, setConnection] = useState<ConnectionState>('connecting');
  const [lastSyncedSeq, setLastSyncedSeq] = useState(0);
  const [offlineSavedAt, setOfflineSavedAt] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [pushSubscribed, setPushSubscribed] = useState(false);

  const lastSeqRef = useRef(0);
  const seenSeqsRef = useRef<Set<number>>(new Set());
  const matchRef = useRef<MatchDetail | null>(null);

  useEffect(() => {
    matchRef.current = match;
  }, [match]);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3500);
  }, []);

  const refreshLeaderboard = useCallback(async () => {
    try {
      const lb = await api.getLeaderboard(MATCH_ID);
      setLeaderboard(lb.leaderboard);
      setMyPredictions(lb.myPredictions);
    } catch {
      // Ignore transient errors while offline
    }
  }, []);

  const bootstrap = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [detail, chat, lb] = await Promise.all([
        api.getMatchDetail(MATCH_ID),
        api.getChat(MATCH_ID),
        api.getLeaderboard(MATCH_ID),
      ]);
      const currSc = detail.inningsScorecards[detail.inningsScorecards.length - 1];
      const snap: ScoreboardSnapshot = {
        runs: currSc?.runs ?? detail.scorecard.runs,
        wickets: currSc?.wickets ?? detail.scorecard.wickets,
        overs: currSc?.overs ?? detail.scorecard.overs,
        runRate: currSc?.runRate ?? detail.scorecard.runRate,
        innings: detail.currentInnings,
        cycle: detail.cycle,
        status: detail.status,
        battingTeam: currSc?.battingTeam ?? detail.scorecard.battingTeam,
        bowlingTeam: currSc?.bowlingTeam ?? detail.scorecard.bowlingTeam,
        target: detail.target,
        requiredRuns: currSc?.requiredRuns ?? null,
        requiredRunRate: currSc?.requiredRunRate ?? null,
        currentStriker: currSc?.currentStriker ?? null,
        currentNonStriker: currSc?.currentNonStriker ?? null,
        currentBowler: currSc?.currentBowler ?? null,
        resultText: detail.resultText,
      };
      setMatch(detail);
      setScorecard(snap);
      setNextOver(detail.nextPredictableOver);
      setBalls(detail.recentBalls);
      setSummaries(detail.inningsSummaries);
      setChatMessages(chat.messages);
      setLeaderboard(lb.leaderboard);
      setMyPredictions(lb.myPredictions);

      lastSeqRef.current = detail.lastSeq;
      setLastSyncedSeq(detail.lastSeq);
      seenSeqsRef.current = new Set(detail.recentBalls.map((b) => b.seq));

      saveOfflineSnapshot({
        savedAt: new Date().toISOString(),
        lastSeq: detail.lastSeq,
        match: detail,
        liveScorecard: snap,
        balls: detail.recentBalls,
      });
    } catch {
      const cached = loadOfflineSnapshot();
      if (cached) {
        setMatch(cached.match);
        setScorecard(cached.liveScorecard ?? null);
        setBalls(cached.balls);
        setLastSyncedSeq(cached.lastSeq);
        lastSeqRef.current = cached.lastSeq;
        setOfflineSavedAt(cached.savedAt);
        setConnection('offline');
      } else {
        setLoadError('Could not connect to Krikbuzz Live server.');
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    void refreshLeaderboard();
  }, [user, refreshLeaderboard]);

  // WebSocket lifecycle with jittered exponential backoff & since=<lastSeq> replay
  useEffect(() => {
    let ws: WebSocket | null = null;
    let retryTimer: number | null = null;
    let pingTimer: number | null = null;
    let disposed = false;
    let attempt = 0;

    const connect = () => {
      if (disposed) return;
      if (!navigator.onLine) {
        setConnection('offline');
        return;
      }
      setConnection(attempt === 0 ? 'connecting' : 'reconnecting');
      const socket = new WebSocket(buildWsUrl(lastSeqRef.current));
      ws = socket;

      socket.onopen = () => {
        attempt = 0;
        setConnection('connected');
        pingTimer = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) socket.send('ping');
        }, 25000);
      };

      socket.onmessage = (event) => {
        let msg: WsMessage;
        try {
          msg = JSON.parse(event.data) as WsMessage;
        } catch {
          return;
        }

        if (msg.type === 'ball') {
          if (seenSeqsRef.current.has(msg.seq)) return;
          seenSeqsRef.current.add(msg.seq);
          if (msg.seq > lastSeqRef.current) {
            lastSeqRef.current = msg.seq;
            setLastSyncedSeq(msg.seq);
          }

          if (msg.scorecard) setScorecard(msg.scorecard);
          if (msg.nextPredictableOver) setNextOver(msg.nextPredictableOver);

          const ballEntry: BallRecord = {
            seq: msg.seq,
            cycle: msg.cycle,
            innings: msg.innings,
            over: msg.over,
            legalBallInOver: msg.legalBallInOver,
            ballLabel: msg.ballLabel,
            isLegal: msg.isLegal,
            batter: msg.batter,
            nonStriker: msg.nonStriker,
            bowler: msg.bowler,
            runsBatter: msg.runsBatter,
            extrasRuns: msg.extrasRuns,
            extraType: msg.extraType,
            totalRuns: msg.totalRuns,
            isWicket: msg.isWicket,
            wicketType: msg.wicketType,
            dismissedBatter: msg.dismissedBatter,
            commentary: msg.commentary,
            createdAt: msg.createdAt,
          };

          setBalls((prev) => {
            const next = [ballEntry, ...prev].slice(0, 60);
            if (matchRef.current) {
              saveOfflineSnapshot({
                savedAt: new Date().toISOString(),
                lastSeq: lastSeqRef.current,
                match: matchRef.current,
                liveScorecard: msg.scorecard,
                balls: next,
              });
            }
            return next;
          });
        } else if (msg.type === 'commentary') {
          setBalls((prev) =>
            prev.map((b) => (b.seq === msg.seq ? { ...b, commentary: msg.commentary } : b))
          );
        } else if (msg.type === 'chat') {
          setChatMessages((prev) => {
            if (prev.some((m) => m.id === msg.id)) return prev;
            return [...prev.slice(-99), msg];
          });
        } else if (msg.type === 'leaderboard') {
          setLeaderboard(msg.leaderboard);
          showToast(
            `Over ${msg.over} done (${msg.actualRuns} runs · ${msg.actualBucket}) — leaderboard updated!`
          );
          void refreshLeaderboard();
        } else if (msg.type === 'innings_summary') {
          setSummaries((prev) => {
            if (prev.some((s) => s.cycle === msg.cycle && s.innings === msg.innings)) return prev;
            return [...prev, msg];
          });
        } else if (msg.type === 'match_cycle') {
          setBalls([]);
          setSummaries([]);
          showToast(msg.message);
        } else if (msg.type === 'status') {
          setMatch((prev) =>
            prev ? { ...prev, status: msg.status, simulatorPaused: msg.simulatorPaused } : prev
          );
        } else if (msg.type === 'replay_complete') {
          if (msg.lastSeq > lastSeqRef.current) {
            lastSeqRef.current = msg.lastSeq;
            setLastSyncedSeq(msg.lastSeq);
          }
        }
      };

      socket.onclose = () => {
        if (pingTimer) window.clearInterval(pingTimer);
        if (disposed) return;
        if (!navigator.onLine) {
          setConnection('offline');
          return;
        }
        attempt += 1;
        setConnection('reconnecting');
        const base = Math.min(5000, 350 * 2 ** Math.min(attempt, 4));
        const jitter = base * (0.8 + Math.random() * 0.4);
        retryTimer = window.setTimeout(connect, jitter);
      };
    };

    const handleOnline = () => {
      showToast('Back online — replaying missed balls...');
      connect();
    };
    const handleOffline = () => {
      setConnection('offline');
      setOfflineSavedAt(new Date().toISOString());
      ws?.close();
    };

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    connect();

    return () => {
      disposed = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
      ws?.close();
    };
  }, [refreshLeaderboard, showToast]);

  const lastSix = useMemo(() => {
    const currCycle = scorecard?.cycle;
    const currInn = scorecard?.innings;
    return balls
      .filter((b) => (currCycle ? b.cycle === currCycle : true) && (currInn ? b.innings === currInn : true))
      .slice(0, 6)
      .reverse()
      .map((b) => ({
        seq: b.seq,
        label: b.isWicket
          ? 'W'
          : b.extraType === 'wide'
          ? b.totalRuns > 1
            ? `${b.totalRuns}Wd`
            : 'Wd'
          : b.extraType === 'no_ball'
          ? b.totalRuns > 1
            ? `${b.totalRuns}Nb`
            : 'Nb'
          : b.runsBatter === 0
          ? '•'
          : String(b.totalRuns),
        isWicket: b.isWicket,
        runsBatter: b.runsBatter,
        extraType: b.extraType,
      }));
  }, [balls, scorecard]);

  async function handleTogglePush() {
    try {
      const msg = await subscribeToWicketAlerts(MATCH_ID);
      if (msg.toLowerCase().includes('subscribed')) setPushSubscribed(true);
      showToast(msg);
    } catch {
      showToast('Could not enable push notifications.');
    }
  }

  function handleLogout() {
    clearAuth();
    setUser(null);
    setMyPredictions([]);
    showToast('Signed out.');
  }

  const tabs: Array<{ id: TabId; label: string; icon: typeof Radio }> = [
    { id: 'live', label: 'Live', icon: Radio },
    { id: 'predict', label: 'Predict', icon: Trophy },
    { id: 'chat', label: 'Chat', icon: MessageCircle },
    { id: 'ask', label: 'Ask AI', icon: Sparkles },
  ];

  return (
    <div className="min-h-screen bg-pitch-950 pb-20 lg:pb-8">
      <ScoreHeader
        title={match?.title ?? 'IND vs AUS — Live T5 Showdown'}
        teamA={match?.teamA ?? 'India'}
        teamB={match?.teamB ?? 'Australia'}
        scorecard={scorecard}
        lastSix={lastSix}
        connection={connection}
        lastSyncedSeq={lastSyncedSeq}
        offlineSavedAt={offlineSavedAt}
        user={user}
        pushSubscribed={pushSubscribed}
        onTogglePush={() => void handleTogglePush()}
        onOpenAuth={() => setAuthOpen(true)}
        onLogout={handleLogout}
        onOpenAdmin={() => setAdminOpen(true)}
      />

      {toast && (
        <div
          role="status"
          className="fixed left-1/2 top-24 z-40 -translate-x-1/2 rounded-full border border-emerald-500/40 bg-pitch-900/95 px-4 py-1.5 text-xs font-medium text-emerald-200 shadow-lg backdrop-blur-md"
        >
          {toast}
        </div>
      )}

      <main className="mx-auto max-w-6xl px-4 pt-4">
        {loadError && (
          <div className="mb-4 rounded-xl border border-red-500/40 bg-red-500/10 p-4 text-center text-sm text-red-200">
            <p>{loadError}</p>
            <button
              type="button"
              onClick={() => void bootstrap()}
              className="mt-2 rounded-lg bg-red-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-400"
            >
              Retry
            </button>
          </div>
        )}

        {/* Desktop split layout */}
        <div className="hidden gap-5 lg:grid lg:grid-cols-12">
          <div className="lg:col-span-7">
            <h2 className="mb-3 font-display text-sm font-bold uppercase tracking-wide text-slate-400">
              Ball-by-Ball Live Commentary
            </h2>
            <CommentaryFeed balls={balls} summaries={summaries} loading={loading} />
          </div>
          <div className="space-y-5 lg:col-span-5">
            <PredictPanel
              matchId={MATCH_ID}
              user={user}
              nextOver={nextOver}
              leaderboard={leaderboard}
              myPredictions={myPredictions}
              onRefreshLeaderboard={refreshLeaderboard}
              onRequireAuth={() => setAuthOpen(true)}
            />
            <AskPanel
              matchId={MATCH_ID}
              user={user}
              onRequireAuth={() => setAuthOpen(true)}
            />
            <ChatPanel
              matchId={MATCH_ID}
              user={user}
              messages={chatMessages}
              onRequireAuth={() => setAuthOpen(true)}
            />
          </div>
        </div>

        {/* Mobile single-column active tab */}
        <div className="lg:hidden">
          {tab === 'live' && (
            <CommentaryFeed balls={balls} summaries={summaries} loading={loading} />
          )}
          {tab === 'predict' && (
            <PredictPanel
              matchId={MATCH_ID}
              user={user}
              nextOver={nextOver}
              leaderboard={leaderboard}
              myPredictions={myPredictions}
              onRefreshLeaderboard={refreshLeaderboard}
              onRequireAuth={() => setAuthOpen(true)}
            />
          )}
          {tab === 'chat' && (
            <ChatPanel
              matchId={MATCH_ID}
              user={user}
              messages={chatMessages}
              onRequireAuth={() => setAuthOpen(true)}
            />
          )}
          {tab === 'ask' && (
            <AskPanel
              matchId={MATCH_ID}
              user={user}
              onRequireAuth={() => setAuthOpen(true)}
            />
          )}
        </div>
      </main>

      {/* Mobile Bottom Tab Bar */}
      <nav
        role="tablist"
        aria-label="Match centre sections"
        className="fixed bottom-0 left-0 right-0 z-30 border-t border-pitch-700/80 bg-pitch-950/95 backdrop-blur-md lg:hidden"
      >
        <div className="grid grid-cols-4">
          {tabs.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                role="tab"
                type="button"
                aria-selected={active}
                onClick={() => setTab(item.id)}
                className={`flex flex-col items-center gap-1 py-2.5 text-[11px] font-medium transition ${
                  active ? 'text-emerald-400' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      <AuthModal
        open={authOpen}
        onClose={() => setAuthOpen(false)}
        onAuthenticated={(u) => {
          setUser(u);
          showToast(`Welcome, ${u.name}!`);
        }}
      />

      <AdminDrawer
        open={adminOpen}
        matchId={MATCH_ID}
        paused={match?.simulatorPaused ?? false}
        onClose={() => setAdminOpen(false)}
      />
    </div>
  );
}
