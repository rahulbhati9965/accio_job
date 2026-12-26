import type { BallRecord, MatchDetail, ScoreboardSnapshot } from '../types';

const SNAPSHOT_KEY = 'krikbuzz_offline_snapshot_v1';

export interface OfflineSnapshot {
  savedAt: string;
  lastSeq: number;
  match: MatchDetail;
  liveScorecard?: ScoreboardSnapshot;
  balls: BallRecord[];
}

export function saveOfflineSnapshot(snapshot: OfflineSnapshot): void {
  try {
    localStorage.setItem(
      SNAPSHOT_KEY,
      JSON.stringify({
        ...snapshot,
        balls: snapshot.balls.slice(0, 60),
      })
    );
  } catch {
    // Ignore storage quota errors
  }
}

export function loadOfflineSnapshot(): OfflineSnapshot | null {
  try {
    const raw = localStorage.getItem(SNAPSHOT_KEY);
    return raw ? (JSON.parse(raw) as OfflineSnapshot) : null;
  } catch {
    return null;
  }
}
