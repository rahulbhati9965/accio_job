export type UserRole = 'fan' | 'admin';
export type PredictionBucket = '0-5' | '6-10' | '11+';
export type ExtraType = 'wide' | 'no_ball' | 'bye' | 'leg_bye';
export type MatchStatus = 'live' | 'innings_break' | 'completed';

export interface PublicUser {
  id: string;
  email: string;
  name: string;
  role: UserRole;
}

export interface BallRecord {
  seq: number;
  cycle: number;
  innings: number;
  over: number;
  legalBallInOver: number;
  ballLabel: string;
  isLegal: boolean;
  batter: string;
  nonStriker: string;
  bowler: string;
  runsBatter: number;
  extrasRuns: number;
  extraType: ExtraType | null;
  totalRuns: number;
  isWicket: boolean;
  wicketType: string | null;
  dismissedBatter: string | null;
  commentary: string | null;
  createdAt: string;
}

export interface BatterStats {
  name: string;
  runs: number;
  balls: number;
  fours: number;
  sixes: number;
  strikeRate: number;
  isOut: boolean;
  dismissal: string | null;
  isOnStrike?: boolean;
}

export interface BowlerStats {
  name: string;
  legalBalls: number;
  overs: string;
  runsConceded: number;
  wickets: number;
  economy: number;
}

export interface InningsScorecard {
  innings: number;
  battingTeam: string;
  bowlingTeam: string;
  runs: number;
  wickets: number;
  legalBalls: number;
  overs: string;
  runRate: number;
  target: number | null;
  requiredRuns: number | null;
  requiredRunRate: number | null;
  extras: {
    wides: number;
    noBalls: number;
    byes: number;
    legByes: number;
    total: number;
  };
  batters: BatterStats[];
  bowlers: BowlerStats[];
  lastSixBalls: Array<{
    seq: number;
    label: string;
    totalRuns: number;
    isWicket: boolean;
    extraType: ExtraType | null;
    runsBatter: number;
  }>;
  currentStriker: string | null;
  currentNonStriker: string | null;
  currentBowler: string | null;
  isComplete: boolean;
}

export interface InningsSummaryRecord {
  cycle: number;
  innings: number;
  summary: string;
  highlights: string[];
  createdAt?: string;
}

export interface ScoreboardSnapshot {
  runs: number;
  wickets: number;
  overs: string;
  runRate: number;
  innings: number;
  cycle: number;
  status: MatchStatus;
  battingTeam: string;
  bowlingTeam: string;
  target: number | null;
  requiredRuns: number | null;
  requiredRunRate: number | null;
  currentStriker: string | null;
  currentNonStriker: string | null;
  currentBowler: string | null;
  resultText: string | null;
}

export interface NextPredictableOver {
  innings: number;
  over: number;
  isOpen: boolean;
  reason: string | null;
}

export interface MatchDetail {
  id: string;
  title: string;
  teamA: string;
  teamB: string;
  oversPerInnings: number;
  status: MatchStatus;
  cycle: number;
  currentInnings: number;
  lastSeq: number;
  target: number | null;
  simulatorPaused: boolean;
  resultText: string | null;
  scorecard: {
    runs: number;
    wickets: number;
    overs: string;
    runRate: number;
    battingTeam: string;
    bowlingTeam: string;
  };
  nextPredictableOver: NextPredictableOver;
  inningsScorecards: InningsScorecard[];
  inningsSummaries: InningsSummaryRecord[];
  recentBalls: BallRecord[];
}

export interface LeaderboardEntry {
  rank: number;
  userId: string;
  name: string;
  points: number;
  exactHits: number;
  adjacentHits: number;
  totalPredictions: number;
}

export interface PredictionRecord {
  id: string;
  matchId: string;
  cycle: number;
  userId: string;
  innings: number;
  over: number;
  bucket: PredictionBucket;
  actualRuns: number | null;
  actualBucket: PredictionBucket | null;
  pointsAwarded: number | null;
  scoredAt: string | null;
  createdAt: string;
}

export interface ChatMessageRecord {
  id: string;
  matchId: string;
  userId: string;
  userName: string;
  text: string;
  createdAt: string;
}

export interface AskResponse {
  answer: string;
  refused: boolean;
  grounded: boolean;
  citations: string[];
  usedFallback?: boolean;
}

export type WsMessage =
  | ({
      type: 'ball';
      scorecard: ScoreboardSnapshot;
      nextPredictableOver: NextPredictableOver;
    } & BallRecord)
  | { type: 'commentary'; seq: number; commentary: string }
  | { type: 'replay_complete'; lastSeq: number }
  | ({ type: 'chat' } & ChatMessageRecord)
  | {
      type: 'leaderboard';
      innings: number;
      over: number;
      actualRuns: number;
      actualBucket: PredictionBucket;
      leaderboard: LeaderboardEntry[];
    }
  | ({ type: 'innings_summary' } & InningsSummaryRecord)
  | { type: 'match_cycle'; cycle: number; lastSeq: number; message: string }
  | { type: 'status'; status: MatchStatus; simulatorPaused: boolean }
  | { type: 'pong' }
  | { type: 'error'; message: string };
