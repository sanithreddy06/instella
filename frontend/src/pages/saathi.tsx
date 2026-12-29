/**
 * Saathi: a private wellbeing companion for students (`/wellbeing/*`). Chat lives in this browser tab only
 * (sessionStorage) and is never stored on the server or shared with mentors or staff. Crisis messages always show
 * Indian helplines. Exercises are short, guided and work without any network.
 */
import { KeyboardEvent, useEffect, useRef, useState } from 'react';
import { ArrowUp, Heart, Lock, Phone, PlayCircle, RotateCcw, Sparkles, X } from 'lucide-react';
import { api, errorMessage, sessionPrefix } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useApi } from '../lib/useApi';
import { ChatMarkdown } from '../components/assistant';
import { Button, cx } from '../components/ui';

interface Exercise { id: string; title: string; minutes: number; why: string; steps: string[]; kind: 'breathing' | 'steps' }
interface Helpline { name: string; phone: string; alt?: string }
interface Reply { reply: string; mood: string; crisis: boolean; helplines: Helpline[]; exercise: Exercise | null; kind: string }
interface Msg { id: number; role: 'user' | 'assistant'; content: string; reply?: Reply }

const MOODS: [string, string, string][] = [
  ['😊', 'Good', "I'm feeling good today"], ['😐', 'Okay', "I'm feeling okay, just a bit meh"],
  ['😔', 'Low', "I'm feeling low today"], ['😟', 'Anxious', "I'm feeling anxious"],
  ['😫', 'Stressed', "I'm really stressed about studies"], ['😴', 'Tired', "I'm feeling tired and drained"],
];

/* ------------------------------------------------------------------ guided exercise player */
function BreathingGuide({ onDone }: { onDone: () => void }) {
  const phases = [['Breathe in', 'grow'], ['Hold', 'hold'], ['Breathe out', 'shrink'], ['Hold', 'hold']] as const;
  const [tick, setTick] = useState(0); // seconds elapsed
  const rounds = 4;
  useEffect(() => { const t = setInterval(() => setTick((x) => x + 1), 1000); return () => clearInterval(t); }, []);
  const phase = Math.floor(tick / 4) % 4;
  const round = Math.floor(tick / 16) + 1;
  const count = 4 - (tick % 4);
  useEffect(() => { if (round > rounds) onDone(); }, [round, onDone]);
  const big = phases[phase][1] === 'grow' || (phases[phase][1] === 'hold' && phase === 1);
  return (
    <div className="flex flex-col items-center py-4">
      <div className="relative flex h-56 w-56 items-center justify-center">
        <span className="absolute inset-0 rounded-full bg-forest-soft" />
        <span className="absolute rounded-full bg-forest/80 transition-all ease-in-out" style={{ width: big ? 208 : 96, height: big ? 208 : 96, transitionDuration: '4000ms' }} />
        <span className="relative text-center text-white">
          <span className="block text-[18px] font-semibold">{phases[phase][0]}</span>
          <span className="block text-[32px] font-bold tnum">{count}</span>
        </span>
      </div>
      <p className="mt-4 text-[13px] text-muted">Round {Math.min(round, rounds)} of {rounds} · follow the circle</p>
    </div>
  );
}

function ExercisePlayer({ ex, onClose, onFinish }: { ex: Exercise; onClose: () => void; onFinish: () => void }) {
  const [step, setStep] = useState(0);
  const [done, setDone] = useState(false);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4" role="dialog" aria-modal="true" aria-label={ex.title}>
      <div className="animate-in w-full max-w-md overflow-hidden rounded-2xl bg-surface shadow-pop">
        <header className="flex items-start justify-between gap-3 px-5 py-4" style={{ background: 'linear-gradient(120deg, rgb(var(--forest-soft)), rgb(var(--violet-soft)))' }}>
          <div><h2 className="text-[16px] font-semibold text-ink">{ex.title}</h2><p className="text-[12.5px] text-muted">{ex.why}</p></div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded p-1 text-muted hover:bg-surface"><X size={16} /></button>
        </header>
        <div className="px-6 py-5">
          {done ? (
            <div className="py-6 text-center">
              <div className="text-[40px]">🌱</div>
              <h3 className="mt-2 text-[17px] font-semibold text-ink">Well done</h3>
              <p className="mt-1 text-[13.5px] text-muted">You took a few minutes for yourself. That matters.</p>
              <Button variant="primary" className="mt-5" onClick={onFinish}>Tell Saathi how I feel now</Button>
            </div>
          ) : ex.kind === 'breathing' ? (
            <BreathingGuide onDone={() => setDone(true)} />
          ) : (
            <div>
              <div className="mb-4 flex gap-1.5">{ex.steps.map((_, i) => <span key={i} className={cx('h-1.5 flex-1 rounded-full', i <= step ? 'bg-forest' : 'bg-sunken')} />)}</div>
              <p className="text-[12px] font-semibold uppercase tracking-wide text-faint">Step {step + 1} of {ex.steps.length}</p>
              <p className="mt-2 min-h-[72px] text-[17px] leading-snug text-ink">{ex.steps[step]}</p>
              <p className="mt-2 text-[12px] text-faint">Take your time. There's no rush.</p>
            </div>
          )}
        </div>
        {!done && ex.kind !== 'breathing' && (
          <footer className="flex justify-between border-t border-line px-5 py-3">
            <Button disabled={step === 0} onClick={() => setStep((s) => s - 1)}>Back</Button>
            <Button variant="primary" onClick={() => (step + 1 < ex.steps.length ? setStep((s) => s + 1) : setDone(true))}>{step + 1 < ex.steps.length ? 'Next' : 'Finish'}</Button>
          </footer>
        )}
        {!done && ex.kind === 'breathing' && <footer className="flex justify-end border-t border-line px-5 py-3"><Button onClick={() => setDone(true)}>I'm done</Button></footer>}
      </div>
    </div>
  );
}

function Helplines({ list, urgent }: { list: Helpline[]; urgent?: boolean }) {
  return (
    <ul className="space-y-2">{list.map((h) => (
      <li key={h.phone}>
        <a href={`tel:${h.phone}`} className={cx('flex items-center gap-3 rounded-lg border px-3 py-2.5 transition hover:shadow-card', urgent ? 'border-danger/30 bg-surface' : 'border-line bg-surface')}>
          <span className={cx('flex h-8 w-8 shrink-0 items-center justify-center rounded-full', urgent ? 'bg-danger-soft text-danger' : 'bg-forest-soft text-forest')}><Phone size={15} /></span>
          <span className="min-w-0"><span className="block text-[13px] font-semibold text-ink">{h.phone}</span><span className="block truncate text-[11.5px] text-muted">{h.name}{h.alt ? ` · ${h.alt}` : ''}</span></span>
        </a>
      </li>
    ))}</ul>
  );
}

/* ------------------------------------------------------------------ page */
export function SaathiPage() {
  const { me } = useAuth();
  const store = sessionPrefix + `kp.saathi.${me?.id ?? 'anon'}`;
  const [msgs, setMsgs] = useState<Msg[]>(() => { try { return JSON.parse(sessionStorage.getItem(store) || '[]'); } catch { return []; } });
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [playing, setPlaying] = useState<Exercise | null>(null);
  const lib = useApi<{ exercises: Exercise[]; helplines: Helpline[] }>('/wellbeing/exercises');
  const end = useRef<HTMLDivElement>(null);
  const first = (me?.full_name || '').replace(/\s*\[.*\]/, '').split(' ')[0];

  useEffect(() => { try { sessionStorage.setItem(store, JSON.stringify(msgs.slice(-40))); } catch { /* storage unavailable */ } }, [msgs, store]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [msgs, busy]);

  const send = async (m: string) => {
    const message = m.trim();
    if (!message || busy) return;
    const history = msgs.slice(-8).map((x) => ({ role: x.role, content: x.content }));
    setMsgs((x) => [...x, { id: Date.now(), role: 'user', content: message }]);
    setText(''); setBusy(true);
    try {
      const r = await api.post<Reply>('/wellbeing/chat', { message, history });
      setMsgs((x) => [...x, { id: Date.now() + 1, role: 'assistant', content: r.reply, reply: r }]);
    } catch (e) {
      setMsgs((x) => [...x, { id: Date.now() + 1, role: 'assistant', content: errorMessage(e, "I couldn't reply just now. I'm still here; try again in a moment.") }]);
    } finally { setBusy(false); }
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(text); } };

  return (
    <div>
      <section className="relative mb-6 overflow-hidden rounded-2xl p-6 shadow-card sm:p-7" style={{ background: 'linear-gradient(120deg, #FDEDE7 0%, #F4EEF9 55%, #E3F4F1 100%)' }}>
        <div className="flex flex-wrap items-center gap-4">
          <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-white/80 text-[#E07A62] shadow-card"><Heart size={28} className="fill-current" /></span>
          <div className="min-w-0 flex-1">
            <h1 className="text-[24px] font-semibold text-[#1F2D30]">Saathi</h1>
            <p className="text-[14px] text-[#4A595D]">Your friend for the tough days. Talk about anything on your mind, or try a quick exercise to feel a little better.</p>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/80 px-3 py-1.5 text-[12px] font-medium text-[#2F5D57]"><Lock size={13} />Private: not saved, not shared with mentors or staff</span>
        </div>
      </section>

      <div className="grid items-start gap-6 lg:grid-cols-[1fr_320px]">
        {/* chat */}
        <section className="flex h-[min(680px,calc(100vh-14rem))] flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-card">
          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-6">
            {!msgs.length ? (
              <div className="flex h-full flex-col items-center justify-center text-center">
                <span className="text-[44px]">👋</span>
                <h2 className="mt-2 text-[18px] font-semibold text-ink">Hey {first}, how are you feeling today?</h2>
                <p className="mt-1 max-w-sm text-[13px] text-muted">Tap one, or just type whatever is on your mind. There's no wrong answer.</p>
                <div className="mt-5 grid w-full max-w-md grid-cols-3 gap-2">
                  {MOODS.map(([emoji, label, msg]) => (
                    <button key={label} type="button" onClick={() => send(msg)}
                      className="flex flex-col items-center gap-1 rounded-xl border border-line bg-surface px-3 py-3 text-[13px] font-medium text-ink shadow-card transition hover:-translate-y-0.5 hover:border-[#E07A62]/50 hover:shadow-lift">
                      <span className="text-[26px]">{emoji}</span>{label}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="mx-auto max-w-2xl space-y-5">
                {msgs.map((m) => m.role === 'user' ? (
                  <div key={m.id} className="flex justify-end"><div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-[#2F7A71] px-3.5 py-2.5 text-[13.5px] text-white shadow-card">{m.content}</div></div>
                ) : (
                  <div key={m.id} className="kp-rise flex gap-2.5">
                    <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#FDEDE7] text-[#E07A62]"><Heart size={15} className="fill-current" /></span>
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className={cx('rounded-2xl rounded-tl-md border px-4 py-3 shadow-card', m.reply?.crisis ? 'border-danger/30 bg-danger-soft/40' : 'border-[#F3D9D0] bg-[#FFFAF8]')}>
                        <ChatMarkdown text={m.content} />
                      </div>
                      {m.reply?.crisis && m.reply.helplines.length > 0 && <Helplines list={m.reply.helplines} urgent />}
                      {m.reply?.exercise && !m.reply.crisis && (
                        <button type="button" onClick={() => setPlaying(m.reply!.exercise)}
                          className="flex w-full items-center gap-3 rounded-xl border border-forest/25 bg-forest-soft/50 px-3.5 py-2.5 text-left transition hover:shadow-card">
                          <PlayCircle size={22} className="shrink-0 text-forest" />
                          <span className="min-w-0"><span className="block text-[13px] font-semibold text-ink">Try: {m.reply.exercise.title} · {m.reply.exercise.minutes} min</span>
                            <span className="block truncate text-[12px] text-muted">{m.reply.exercise.why}</span></span>
                        </button>
                      )}
                    </div>
                  </div>
                ))}
                {busy && (
                  <div className="flex items-center gap-2.5">
                    <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[#FDEDE7] text-[#E07A62]"><Heart size={15} className="fill-current" /></span>
                    <div className="flex gap-1 rounded-2xl rounded-tl-md border border-[#F3D9D0] bg-[#FFFAF8] px-4 py-3.5" aria-label="Saathi is typing">
                      {[0, 150, 300].map((d) => <span key={d} className="h-2 w-2 animate-bounce rounded-full bg-[#E07A62]/60" style={{ animationDelay: `${d}ms` }} />)}
                    </div>
                  </div>
                )}
                <div ref={end} />
              </div>
            )}
          </div>
          <form onSubmit={(e) => { e.preventDefault(); send(text); }} className="border-t border-line bg-surface p-3">
            <div className="mx-auto flex max-w-2xl items-end gap-2 rounded-2xl border border-line-strong bg-paper p-1.5 pl-3.5 focus-within:border-[#E07A62] focus-within:ring-2 focus-within:ring-[#E07A62]/15">
              <textarea value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} rows={1} maxLength={2000}
                placeholder="Tell Saathi what's on your mind…" aria-label="Message Saathi"
                className="max-h-32 min-h-[36px] flex-1 resize-none bg-transparent py-2 text-[13.5px] text-ink outline-none placeholder:text-faint" />
              {!!msgs.length && <button type="button" onClick={() => setMsgs([])} title="Start over" aria-label="Start over" className="flex h-9 w-9 items-center justify-center rounded-xl text-faint hover:bg-sunken hover:text-ink"><RotateCcw size={15} /></button>}
              <button type="submit" disabled={!text.trim() || busy} aria-label="Send" className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#E07A62] text-white transition hover:bg-[#D36A52] disabled:opacity-40"><ArrowUp size={17} /></button>
            </div>
            <p className="mt-1.5 text-center text-[11px] text-faint">Saathi is a supportive friend, not a counsellor. In an emergency call 112.</p>
          </form>
        </section>

        {/* exercises + help */}
        <aside className="space-y-5">
          <section className="rounded-2xl border border-line bg-surface p-4 shadow-card">
            <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ink"><Sparkles size={15} className="text-violet" />Feel-better exercises</h2>
            <p className="mt-0.5 text-[12px] text-muted">Short, guided, and they really help.</p>
            <ul className="mt-3 space-y-2">{(lib.data?.exercises || []).map((ex) => (
              <li key={ex.id}>
                <button type="button" onClick={() => setPlaying(ex)} className="flex w-full items-center gap-3 rounded-xl border border-line px-3 py-2.5 text-left transition hover:-translate-y-0.5 hover:border-forest/40 hover:shadow-card">
                  <PlayCircle size={20} className="shrink-0 text-forest" />
                  <span className="min-w-0 flex-1"><span className="block text-[13px] font-semibold text-ink">{ex.title}</span><span className="block truncate text-[11.5px] text-muted">{ex.why}</span></span>
                  <span className="shrink-0 text-[11.5px] text-faint">{ex.minutes} min</span>
                </button>
              </li>
            ))}</ul>
          </section>
          <section className="rounded-2xl border border-line bg-surface p-4 shadow-card">
            <h2 className="text-[14px] font-semibold text-ink">Need to talk to someone now?</h2>
            <p className="mb-3 mt-0.5 text-[12px] text-muted">Free, confidential, and you can call any time.</p>
            <Helplines list={lib.data?.helplines || []} />
          </section>
        </aside>
      </div>

      {playing && <ExercisePlayer ex={playing} onClose={() => setPlaying(null)} onFinish={() => { const t = playing.title; setPlaying(null); send(`I just finished the ${t} exercise.`); }} />}
    </div>
  );
}
