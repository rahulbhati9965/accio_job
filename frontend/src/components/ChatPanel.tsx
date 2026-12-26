import { FormEvent, useEffect, useRef, useState } from 'react';
import { AlertTriangle, Send, ShieldCheck } from 'lucide-react';
import { ApiError, api } from '../lib/api';
import type { ChatMessageRecord, PublicUser } from '../types';

interface ChatPanelProps {
  matchId: string;
  user: PublicUser | null;
  messages: ChatMessageRecord[];
  onRequireAuth: () => void;
}

export function ChatPanel({ matchId, user, messages, onRequireAuth }: ChatPanelProps) {
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!user) {
      onRequireAuth();
      return;
    }
    const trimmed = text.trim();
    if (!trimmed) return;
    setError(null);
    setSending(true);
    try {
      await api.postChat(matchId, trimmed);
      setText('');
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 422) {
          setError(`Blocked by AI moderation: ${err.message}`);
        } else if (err.status === 429) {
          setError('Slow down! Limit is 5 messages every 10 seconds.');
        } else {
          setError(err.message);
        }
      } else {
        setError('Could not send message. Please retry.');
      }
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="flex h-[520px] flex-col rounded-xl border border-pitch-700 bg-pitch-900">
      <div className="flex items-center justify-between border-b border-pitch-700 px-4 py-2.5">
        <h2 className="font-display text-sm font-bold text-white">Fan Chat</h2>
        <span className="inline-flex items-center gap-1 text-[10px] text-emerald-300">
          <ShieldCheck className="h-3.5 w-3.5" /> AI moderated · 5 / 10s
        </span>
      </div>

      <div className="flex-1 space-y-2.5 overflow-y-auto px-4 py-3" aria-live="polite">
        {messages.length === 0 ? (
          <p className="py-12 text-center text-xs text-slate-500">
            Be the first to cheer in the live chat!
          </p>
        ) : (
          messages.map((m) => {
            const mine = user?.id === m.userId;
            return (
              <div key={m.id} className={`flex flex-col ${mine ? 'items-end' : 'items-start'}`}>
                <span className="mb-0.5 text-[10px] font-medium text-slate-400">
                  {m.userName} · {new Date(m.createdAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                </span>
                <div
                  className={`max-w-[85%] rounded-2xl px-3 py-2 text-xs leading-relaxed ${
                    mine
                      ? 'rounded-tr-sm bg-emerald-500/20 text-emerald-100 ring-1 ring-emerald-500/30'
                      : 'rounded-tl-sm bg-pitch-800 text-slate-200'
                  }`}
                >
                  {m.text}
                </div>
              </div>
            );
          })
        )}
        <div ref={bottomRef} />
      </div>

      {error && (
        <div
          role="alert"
          className="mx-3 mb-2 flex items-center gap-2 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-200"
        >
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} className="flex gap-2 border-t border-pitch-700 p-3">
        <input
          type="text"
          value={text}
          maxLength={280}
          onChange={(e) => setText(e.target.value)}
          placeholder={user ? 'Say something nice about the match...' : 'Sign in to join fan chat...'}
          className="flex-1 rounded-lg border border-pitch-700 bg-pitch-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-emerald-400 focus:outline-none"
        />
        <button
          type="submit"
          disabled={sending}
          aria-label="Send chat message"
          className="flex items-center justify-center rounded-lg bg-emerald-500 px-3 py-2 text-pitch-950 transition hover:bg-emerald-400 disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>
    </section>
  );
}
