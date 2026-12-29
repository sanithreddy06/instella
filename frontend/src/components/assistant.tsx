/**
 * Instella Assistant chat. Answers come from `/assistant/ask`: live data and how-to answers are instant, free-form
 * questions use the language model. The conversation is kept for this browser tab only (sessionStorage).
 */
import { FormEvent, KeyboardEvent, ReactNode, useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ArrowUp, BookMarked, Check, Copy, Database, Lightbulb, MessageCircle, RotateCcw, Sparkles, X } from 'lucide-react';
import { api, errorMessage, sessionPrefix } from '../lib/api';
import { useAuth } from '../lib/auth';
import { cx } from './ui';
import { InstellaMark } from './brand';
import { AnalyticsResults, type LiveAnalysis } from './assistant-analytics';

type Kind = 'data' | 'guide' | 'ai' | 'documents' | 'fallback' | 'greeting' | 'wellbeing';
interface AssistantSource { title: string; section?: string | null; document_id?: number; chunk_id?: number; index_version?: string; document_version?: string }

function SourcePreview({ source, number }: { source: AssistantSource; number: number }) {
  const [content, setContent] = useState('');
  const request = useRef(0);
  async function toggle(expanded: boolean) {
    const id = ++request.current;
    setContent('');
    if (!expanded) return;
    if (!source.document_id || !source.chunk_id) { setContent('This source is unavailable.'); return; }
    setContent('Checking source access…');
    try {
      const chunk = await api.get<{ content: string }>(`/ai/documents/${source.document_id}/chunks/${source.chunk_id}`, {
        index_version: source.index_version, document_version: source.document_version,
      });
      if (request.current === id) setContent(chunk.content);
    } catch {
      if (request.current === id) setContent('This source is unavailable.');
    }
  }
  return <details className="rounded border border-line p-2" onToggle={(event) => { void toggle(event.currentTarget.open); }}>
    <summary className="cursor-pointer font-medium text-forest">[{number}] {source.title}{source.section ? ` · ${source.section}` : ''}</summary>
    {content && <p className="mt-2 whitespace-pre-wrap" aria-live="polite">{content}</p>}
  </details>;
}

interface Reply { analytics?: LiveAnalysis; answer: string; kind: Kind; took_ms: number; links: { label: string; to: string }[]; sources: AssistantSource[] }
interface Msg { id: number; role: 'user' | 'assistant'; content: string; reply?: Reply; error?: boolean }

const KIND: Record<Kind, { label: string; icon: ReactNode; cls: string } | null> = {
  data: { label: 'Live data', icon: <Database size={11} />, cls: 'bg-forest-soft text-forest' },
  guide: { label: 'How-to', icon: <Lightbulb size={11} />, cls: 'bg-bronze-soft text-bronze' },
  ai: { label: 'AI answer', icon: <Sparkles size={11} />, cls: 'bg-violet-soft text-violet' },
  documents: { label: 'From documents', icon: <BookMarked size={11} />, cls: 'bg-info-soft text-info' },
  fallback: null, greeting: null, wellbeing: null,
};

/* ------------------------------------------------------------------ tiny markdown: paragraphs, lists, bold, italics */
function inline(s: string): ReactNode[] {
  return s.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[\d+\])/g).map((p, i) =>
    p.startsWith('**') ? <strong key={i} className="font-semibold text-ink">{p.slice(2, -2)}</strong>
      : p.startsWith('`') ? <code key={i} className="rounded bg-sunken px-1 text-[12px]">{p.slice(1, -1)}</code>
        : /^\[\d+\]$/.test(p) ? <sup key={i} className="ml-0.5 text-[10px] font-semibold text-forest">{p}</sup>
          : /^\*[^*]/.test(p) && p.endsWith('*') ? <em key={i}>{p.slice(1, -1)}</em> : p);
}
export function ChatMarkdown({ text }: { text: string }) {
  const out: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = () => {
    if (!list) return;
    const Tag = list.ordered ? 'ol' : 'ul';
    out.push(<Tag key={out.length} className={cx('my-1.5 space-y-1 pl-5', list.ordered ? 'list-decimal' : 'list-disc')}>{list.items.map((t, i) => <li key={i}>{inline(t)}</li>)}</Tag>);
    list = null;
  };
  text.split('\n').forEach((raw) => {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const num = line.match(/^\s*\d+\.\s+(.*)$/);
    if (bullet || num) {
      const ordered = !!num;
      if (!list || list.ordered !== ordered) { flush(); list = { ordered, items: [] }; }
      list.items.push((bullet || num)![1]);
      return;
    }
    flush();
    if (!line.trim()) return;
    if (/^#{1,4}\s/.test(line)) { out.push(<p key={out.length} className="mt-2 font-semibold text-ink">{inline(line.replace(/^#+\s/, ''))}</p>); return; }
    if (line.startsWith('>')) { out.push(<blockquote key={out.length} className="my-1.5 border-l-2 border-forest/40 pl-3 text-muted">{inline(line.replace(/^>\s?/, ''))}</blockquote>); return; }
    out.push(<p key={out.length} className="my-1">{inline(line)}</p>);
  });
  flush();
  return <div className="text-[13.5px] leading-relaxed text-ink/90">{out}</div>;
}

/* ------------------------------------------------------------------ the chat */
export function InstellaChat({ compact = false, onNavigate }: { compact?: boolean; onNavigate?: () => void }) {
  const { me } = useAuth();
  const store = sessionPrefix + `kp.assistant.${me?.id ?? 'anon'}`;
  const [msgs, setMsgs] = useState<Msg[]>(() => { try { return JSON.parse(sessionStorage.getItem(store) || '[]'); } catch { return []; } });
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [suggest, setSuggest] = useState<string[]>([]);
  const [mode, setMode] = useState<'local' | 'configured_model' | null>(null);
  const [generalChat, setGeneralChat] = useState(false);
  const [copied, setCopied] = useState<number | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    api.get<string[]>('/assistant/suggestions').then(setSuggest).catch(() => {});
    api.get<{ mode: 'local' | 'configured_model'; general_chat?: boolean }>('/assistant/status').then((r) => { setMode(r.mode); setGeneralChat(!!r.general_chat); }).catch(() => {});
  }, []);
  useEffect(() => { try { sessionStorage.setItem(store, JSON.stringify(msgs.slice(-40).filter(m => !m.reply?.analytics))); } catch { /* storage unavailable */ } }, [msgs, store]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [msgs, busy]);

  const send = async (q: string) => {
    const question = q.trim();
    if (!question || busy) return;
    const history = msgs.filter((m) => !m.error && m.role === 'user').slice(-5).map((m) => ({ role: m.role, content: m.content.slice(0, 4000) }));
    setMsgs((m) => [...m, { id: Date.now(), role: 'user', content: question }]);
    setText(''); setBusy(true);
    try {
      const r = await api.post<Reply>('/assistant/ask', { question, history });
      setMsgs((m) => [...m, { id: Date.now() + 1, role: 'assistant', content: r.answer, reply: r }]);
    } catch (e) {
      setMsgs((m) => [...m, { id: Date.now() + 1, role: 'assistant', content: errorMessage(e, 'Something went wrong. Please try again.'), error: true }]);
    } finally { setBusy(false); box.current?.focus(); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); send(text); };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(text); } };
  const copy = async (m: Msg) => { try { await navigator.clipboard.writeText(m.content); setCopied(m.id); setTimeout(() => setCopied(null), 1500); } catch { /* blocked */ } };
  const first = (me?.full_name || '').replace(/\s*\[.*\]/, '').replace(/^(Dr|Prof|Mr|Ms|Mrs)\.?\s+/i, '').split(' ')[0];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className={cx('min-h-0 flex-1 overflow-y-auto', compact ? 'px-4 py-4' : 'px-5 py-6 sm:px-8')}>
        {!msgs.length ? (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <InstellaMark size={compact ? 44 : 56} />
            <h2 className={cx('mt-4 font-semibold text-ink', compact ? 'text-[16px]' : 'text-[20px]')}>Hi {first}, how can I help?</h2>
            <p className="mt-1 max-w-sm text-[13px] text-muted">{generalChat ? 'Ask about campus life, academic records, university policies, or general knowledge. Live web search is not available.' : 'Ask about your campus, academic records, university policies, or how to use Instella. Web search is not available.'}</p>
            {mode && <p className="mt-2 text-xs font-medium text-muted">{mode === 'local' ? 'Local mode · no language model connected' : generalChat ? 'Gemini · conversational AI and university knowledge' : 'AI model configured · answers use approved university documents'}</p>}
            <div className={cx('mt-5 grid w-full gap-2', compact ? 'grid-cols-1' : 'max-w-xl sm:grid-cols-2')}>
              {suggest.map((s) => (
                <button key={s} type="button" onClick={() => send(s)}
                  className="rounded-xl border border-line bg-surface px-3.5 py-2.5 text-left text-[13px] text-ink shadow-card transition hover:-translate-y-0.5 hover:border-forest/40 hover:shadow-lift">{s}</button>
              ))}
            </div>
          </div>
        ) : (
          <div className={cx('space-y-5', !compact && 'mx-auto max-w-3xl')}>
            {msgs.map((m) => m.role === 'user' ? (
              <div key={m.id} className="flex justify-end">
                <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-forest px-3.5 py-2.5 text-[13.5px] text-on-forest shadow-card">{m.content}</div>
              </div>
            ) : (
              <div key={m.id} className="kp-rise flex gap-2.5">
                <InstellaMark size={28} animated={false} className="mt-0.5 shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className={cx('rounded-2xl rounded-tl-md border px-4 py-3 shadow-card', m.error ? 'border-danger/30 bg-danger-soft' : 'border-line bg-surface')}>
                    <ChatMarkdown text={m.reply?.analytics && 'metric' in m.reply.analytics ? m.reply.analytics.summary : m.content} />
                    {m.reply?.analytics && <AnalyticsResults analysis={m.reply.analytics} />}
                    {!!m.reply?.links.length && (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {m.reply.links.map((l) => <Link key={l.to + l.label} to={l.to} onClick={onNavigate} className="rounded-full border border-forest/30 bg-forest-soft/60 px-2.5 py-1 text-[12px] font-medium text-forest hover:bg-forest-soft">{l.label} →</Link>)}
                      </div>
                    )}
                    {!!m.reply?.sources.length && (
                      <div className="mt-2.5 space-y-0.5 border-t border-line pt-2 text-[12px] text-muted">
                        {m.reply.sources.map((source, i) => <SourcePreview key={i} source={source} number={i + 1} />)}
                      </div>
                    )}
                  </div>
                  {m.reply && (
                    <div className="mt-1 flex items-center gap-2 pl-1 text-[11px] text-faint">
                      {KIND[m.reply.kind] && <span className={cx('inline-flex items-center gap-1 rounded-full px-1.5 py-[1px] font-medium', KIND[m.reply.kind]!.cls)}>{KIND[m.reply.kind]!.icon}{KIND[m.reply.kind]!.label}</span>}
                      <span className="tnum">{m.reply.took_ms < 1000 ? `${m.reply.took_ms} ms` : `${(m.reply.took_ms / 1000).toFixed(1)} s`}</span>
                      <button type="button" onClick={() => copy(m)} className="ml-auto inline-flex items-center gap-1 rounded px-1 hover:text-ink" aria-label="Copy answer">
                        {copied === m.id ? <><Check size={11} />Copied</> : <><Copy size={11} />Copy</>}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}
            {busy && (
              <div className="flex items-center gap-2.5">
                <InstellaMark size={28} animated={false} />
                <div className="flex gap-1 rounded-2xl rounded-tl-md border border-line bg-surface px-4 py-3.5 shadow-card" aria-label="Instella Assistant is typing">
                  {[0, 150, 300].map((d) => <span key={d} className="h-2 w-2 animate-bounce rounded-full bg-forest/60" style={{ animationDelay: `${d}ms` }} />)}
                </div>
              </div>
            )}
            <div ref={end} />
          </div>
        )}
      </div>

      <form onSubmit={submit} className={cx('border-t border-line bg-surface', compact ? 'p-3' : 'px-5 py-4 sm:px-8')}>
        <div className={cx('flex items-end gap-2 rounded-2xl border border-line-strong bg-paper p-1.5 pl-3.5 transition focus-within:border-forest focus-within:ring-2 focus-within:ring-forest/15', !compact && 'mx-auto max-w-3xl')}>
          <textarea ref={box} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} rows={1} maxLength={1000}
            placeholder={generalChat ? 'Ask about campus or general knowledge…' : me?.role === 'student' ? 'Ask about your attendance, marks or campus policies…' : 'Ask about academic records, alerts or university policies…'} aria-label="Message Instella Assistant"
            className="max-h-32 min-h-[36px] flex-1 resize-none bg-transparent py-2 text-[13.5px] text-ink outline-none placeholder:text-faint" />
          {!!msgs.length && <button type="button" disabled={busy} onClick={() => setMsgs([])} title="New chat" aria-label="New chat" className="flex h-9 w-9 items-center justify-center rounded-xl text-faint hover:bg-sunken hover:text-ink"><RotateCcw size={15} /></button>}
          <button type="submit" disabled={!text.trim() || busy} aria-label="Send"
            className="flex h-9 w-9 items-center justify-center rounded-xl bg-forest text-on-forest transition hover:bg-forest/90 disabled:opacity-40"><ArrowUp size={17} /></button>
        </div>
        <p className={cx('mt-1.5 text-center text-[11px] text-faint', !compact && 'mx-auto max-w-3xl')}>{mode === 'local' ? 'Local answers use supported data queries and documents; free-form conversation is limited.' : generalChat ? 'General chat, approved policy queries and de-identified intent cues may use Gemini. Academic records stay local; don’t include private details.' : 'Live records stay local. Policy queries may be sent to the configured model; do not include personal information.'}</p>
      </form>
    </div>
  );
}

/* ------------------------------------------------------------------ full page */
export function InstellaAssistantPage() {
  return (
    <div className="-mx-4 -mb-10 -mt-6 flex h-[calc(100vh-56px)] flex-col sm:-mx-6 lg:-mx-8">
      <div className="flex items-center gap-3 border-b border-line bg-surface px-5 py-3 sm:px-8">
        <InstellaMark size={30} />
        <div><h1 className="text-[16px] font-semibold text-ink">Instella Assistant</h1><p className="text-[12px] text-muted">Academic records, campus policies and support</p></div>
      </div>
      <div className="min-h-0 flex-1"><InstellaChat /></div>
    </div>
  );
}

/* ------------------------------------------------------------------ floating launcher on every page */
export function AssistantLauncher({ hidden = false }: { hidden?: boolean }) {
  const { me } = useAuth();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(false); }, [pathname]);
  if (hidden || !me || pathname.endsWith('/assistant')) return null;
  return (
    <>
      {open && (
        <div className="animate-in fixed bottom-[calc(6rem+var(--cookie-consent-height,0px))] right-4 z-40 flex h-[min(620px,calc(100vh-8rem))] w-[min(400px,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-pop sm:right-6">
          <div className="flex items-center gap-2.5 px-4 py-3 text-white" style={{ background: 'linear-gradient(120deg, #0F5A54, #127A71)' }}>
            <InstellaMark size={26} />
            <div className="min-w-0 flex-1"><div className="text-[14px] font-semibold">Instella Assistant</div><div className="text-[11.5px] text-white/75">Usually answers instantly</div></div>
            <button type="button" onClick={() => setOpen(false)} aria-label="Close assistant" className="rounded-lg p-1.5 text-white/80 hover:bg-white/10 hover:text-white"><X size={16} /></button>
          </div>
          <div className="min-h-0 flex-1 bg-paper"><InstellaChat compact onNavigate={() => setOpen(false)} /></div>
        </div>
      )}
      <button type="button" onClick={() => setOpen((o) => !o)} aria-label={open ? 'Close Instella Assistant' : 'Open Instella Assistant'} aria-expanded={open}
        className="fixed bottom-[calc(1.25rem+var(--cookie-consent-height,0px))] right-4 z-40 flex h-14 w-14 items-center justify-center rounded-full text-white shadow-pop transition hover:scale-105 sm:right-6"
        style={{ background: 'linear-gradient(135deg, #127A71, #0B4440)' }}>
        {open ? <X size={22} /> : <MessageCircle size={24} />}
        {!open && <span className="absolute -right-0.5 -top-0.5 h-3.5 w-3.5 rounded-full border-2 border-white bg-[#F08A70]" aria-hidden />}
      </button>
    </>
  );
}
