import { FormEvent, useState } from 'react';
import { Mic, MicOff, Send, ShieldAlert, Sparkles } from 'lucide-react';
import { ApiError, api } from '../lib/api';
import type { AskResponse, PublicUser } from '../types';

interface AskPanelProps {
  matchId: string;
  user: PublicUser | null;
  onRequireAuth: () => void;
}

interface QaTurn {
  question: string;
  response: AskResponse;
}

const SUGGESTIONS = [
  'Who is the top scorer?',
  'Who has taken the most wickets?',
  'What is the current run rate?',
  'Summarize the last 6 balls',
  'What was the fastest ball speed in km/h?',
];

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
}

function getSpeechCtor(): (new () => SpeechRecognitionInstance) | null {
  const w = window as unknown as Record<string, unknown>;
  return (w.SpeechRecognition || w.webkitSpeechRecognition || null) as (new () => SpeechRecognitionInstance) | null;
}

export function AskPanel({ matchId, user, onRequireAuth }: AskPanelProps) {
  const [question, setQuestion] = useState('');
  const [turns, setTurns] = useState<QaTurn[]>([]);
  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const voiceSupported = typeof window !== 'undefined' && getSpeechCtor() !== null;

  async function askQuestion(q: string) {
    if (!user) {
      onRequireAuth();
      return;
    }
    const clean = q.trim();
    if (clean.length < 2) return;
    setError(null);
    setLoading(true);
    try {
      const response = await api.askMatch(matchId, clean);
      setTurns((prev) => [{ question: clean, response }, ...prev]);
      setQuestion('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to answer right now.');
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void askQuestion(question);
  }

  function handleVoice() {
    const Ctor = getSpeechCtor();
    if (!Ctor) return;
    const rec = new Ctor();
    rec.lang = 'en-IN';
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    setListening(true);
    rec.onresult = (ev) => {
      const transcript = ev.results[0]?.[0]?.transcript ?? '';
      if (transcript) {
        setQuestion(transcript);
        void askQuestion(transcript);
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    rec.start();
  }

  return (
    <section className="rounded-xl border border-pitch-700 bg-pitch-900 p-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-emerald-400" />
          <h2 className="font-display text-sm font-bold text-white">Ask the Match</h2>
        </div>
        <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
          Grounded in live DB only
        </span>
      </div>
      <p className="mt-1 text-xs text-slate-400">
        Every stat is verified against stored match records. Out-of-scope questions are refused instead of hallucinated.
      </p>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {SUGGESTIONS.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => void askQuestion(s)}
            className="rounded-full border border-pitch-700 bg-pitch-950/70 px-2.5 py-1 text-[11px] text-slate-300 transition hover:border-emerald-400/60 hover:text-white"
          >
            {s}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="mt-3 flex gap-2">
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about scores, batters, bowlers, extras..."
          className="flex-1 rounded-lg border border-pitch-700 bg-pitch-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-emerald-400 focus:outline-none"
        />
        {voiceSupported && (
          <button
            type="button"
            onClick={handleVoice}
            title="Voice Ask the Match"
            aria-label="Voice Ask the Match"
            className={`rounded-lg border px-2.5 py-2 transition ${
              listening
                ? 'border-red-400 bg-red-500/20 text-red-300 animate-pulse'
                : 'border-pitch-700 bg-pitch-800 text-slate-200 hover:border-emerald-400'
            }`}
          >
            {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
          </button>
        )}
        <button
          type="submit"
          disabled={loading}
          aria-label="Submit question"
          className="rounded-lg bg-emerald-500 px-3 py-2 text-pitch-950 transition hover:bg-emerald-400 disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>

      {error && <p className="mt-2 text-xs text-red-300">{error}</p>}

      <div className="mt-4 space-y-3">
        {loading && (
          <div className="h-16 animate-pulse rounded-lg border border-pitch-700 bg-pitch-950/60" />
        )}
        {turns.map((turn, idx) => (
          <div
            key={idx}
            className={`rounded-lg border p-3 text-xs ${
              turn.response.refused
                ? 'border-amber-500/35 bg-amber-500/10'
                : 'border-pitch-700 bg-pitch-950/70'
            }`}
          >
            <p className="font-semibold text-slate-300">Q: {turn.question}</p>
            <div className="mt-1.5 flex items-start gap-2">
              {turn.response.refused && <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />}
              <p className={`leading-relaxed ${turn.response.refused ? 'text-amber-100' : 'text-white'}`}>
                {turn.response.answer}
              </p>
            </div>
            {turn.response.citations.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1">
                {turn.response.citations.map((c) => (
                  <span
                    key={c}
                    className="rounded bg-pitch-800 px-1.5 py-0.5 text-[10px] text-slate-400"
                  >
                    source: {c}
                  </span>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
