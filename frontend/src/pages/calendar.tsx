/**
 * Platform calendar: meetings and follow-ups the team schedules with universities, plus the dates that matter
 * on their own (go-lives, new enquiries). Scheduled items are enquiry activities on the server, so they also
 * appear in that enquiry's history and move a fresh enquiry to "Meeting scheduled".
 */
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { BellRing, CalendarPlus, ChevronLeft, ChevronRight, Inbox, Rocket, Trash2, Users } from 'lucide-react';
import { api, errorMessage } from '../lib/api';
import { useApi } from '../lib/useApi';
import { PageHeader } from '../components/shell';
import { Button, cx, Dialog, EmptyState, Field, Input, Select, Textarea, useToast } from '../components/ui';
import type { EnquiryList } from '../types/api';

type EventType = 'meeting' | 'follow_up' | 'go_live' | 'enquiry';
interface CalEvent { id: string; activity_id?: number; type: EventType; at: string; title: string; note?: string | null; who?: string | null; link?: string | null }

const TYPES: Record<EventType, { label: string; chip: string; dot: string; icon: JSX.Element }> = {
  meeting: { label: 'Meetings', chip: 'bg-forest-soft text-forest', dot: 'bg-forest', icon: <Users size={13} /> },
  follow_up: { label: 'Follow-ups', chip: 'bg-bronze-soft text-bronze', dot: 'bg-bronze', icon: <BellRing size={13} /> },
  go_live: { label: 'Go-lives', chip: 'bg-violet-soft text-violet', dot: 'bg-violet', icon: <Rocket size={13} /> },
  enquiry: { label: 'New enquiries', chip: 'bg-info-soft text-info', dot: 'bg-info', icon: <Inbox size={13} /> },
};
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

const pad = (n: number) => String(n).padStart(2, '0');
const keyOf = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const addDays = (d: Date, n: number) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const timeOf = (iso: string) => iso.length > 10 ? iso.slice(11, 16) : '';
const nice = (k: string) => new Date(`${k}T00:00:00`).toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' });

export function CalendarPage() {
  const today = keyOf(new Date());
  const [month, setMonth] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [selected, setSelected] = useState(today);
  const [hidden, setHidden] = useState<Set<EventType>>(new Set());
  const [adding, setAdding] = useState<string | null>(null);

  // The grid always shows 6 weeks starting on the Monday on or before the 1st.
  const gridStart = useMemo(() => addDays(month, -((month.getDay() + 6) % 7)), [month]);
  const days = useMemo(() => Array.from({ length: 42 }, (_, i) => addDays(gridStart, i)), [gridStart]);
  const range = { start: `${keyOf(gridStart)}T00:00:00`, end: `${keyOf(addDays(gridStart, 42))}T00:00:00` };
  const cal = useApi<CalEvent[]>('/platform/calendar', range);
  const upcoming = useApi<CalEvent[]>('/platform/calendar', { start: `${today}T00:00:00`, end: `${keyOf(addDays(new Date(), 30))}T00:00:00` });
  const reload = () => { cal.reload(); upcoming.reload(); };

  const byDay = useMemo(() => {
    const m: Record<string, CalEvent[]> = {};
    (cal.data || []).filter((e) => !hidden.has(e.type)).forEach((e) => { (m[e.at.slice(0, 10)] ||= []).push(e); });
    return m;
  }, [cal.data, hidden]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    (cal.data || []).forEach((e) => { if (e.at.slice(0, 7) === keyOf(month).slice(0, 7)) c[e.type] = (c[e.type] || 0) + 1; });
    return c;
  }, [cal.data, month]);
  const toggle = (t: EventType) => setHidden((h) => { const n = new Set(h); if (n.has(t)) n.delete(t); else n.add(t); return n; });
  const go = (delta: number) => setMonth((m) => new Date(m.getFullYear(), m.getMonth() + delta, 1));
  const goToday = () => { const d = new Date(); setMonth(new Date(d.getFullYear(), d.getMonth(), 1)); setSelected(today); };
  const nextUp = (upcoming.data || []).filter((e) => e.type === 'meeting' || e.type === 'follow_up').slice(0, 6);

  return (
    <div>
      <PageHeader title="Calendar" lede="Plan calls and follow-ups with universities, and see go-lives and new enquiries as they happen."
        actions={<Button variant="primary" icon={<CalendarPlus size={15} />} onClick={() => setAdding(selected)}>Schedule</Button>} />

      <div className="mb-4 flex flex-wrap gap-2" aria-label="Show or hide event types">
        {(Object.keys(TYPES) as EventType[]).map((t) => (
          <button key={t} type="button" aria-pressed={!hidden.has(t)} onClick={() => toggle(t)}
            className={cx('inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12.5px] font-medium transition',
              hidden.has(t) ? 'border-line bg-surface text-faint line-through' : cx('border-transparent', TYPES[t].chip))}>
            {TYPES[t].icon}{TYPES[t].label}<span className="tnum opacity-70">{counts[t] || 0}</span>
          </button>
        ))}
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[1fr_320px]">
        <section className="overflow-hidden rounded-xl border border-line bg-surface shadow-card">
          <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
            <h2 className="text-[16px] font-semibold text-ink">{month.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</h2>
            <div className="flex items-center gap-1">
              <Button size="sm" variant="ghost" onClick={goToday}>Today</Button>
              <Button size="sm" variant="quiet" aria-label="Previous month" onClick={() => go(-1)}><ChevronLeft size={16} /></Button>
              <Button size="sm" variant="quiet" aria-label="Next month" onClick={() => go(1)}><ChevronRight size={16} /></Button>
            </div>
          </header>
          <div className="grid grid-cols-7 border-b border-line bg-sunken/50 text-center text-[11.5px] font-semibold uppercase tracking-wide text-faint">
            {WEEKDAYS.map((d) => <div key={d} className="py-2">{d}</div>)}
          </div>
          <div className="grid grid-cols-7">
            {days.map((d) => {
              const k = keyOf(d);
              const ev = byDay[k] || [];
              const inMonth = d.getMonth() === month.getMonth();
              const isToday = k === today;
              const isSel = k === selected;
              return (
                <button key={k} type="button" onClick={() => setSelected(k)} onDoubleClick={() => setAdding(k)}
                  aria-label={`${nice(k)}, ${ev.length} event${ev.length === 1 ? '' : 's'}`} aria-pressed={isSel}
                  className={cx('group relative flex min-h-[92px] flex-col gap-1 border-b border-r border-line p-1.5 text-left transition-colors [&:nth-child(7n)]:border-r-0',
                    isSel ? 'bg-forest-soft/60' : 'hover:bg-sunken/60', !inMonth && 'bg-sunken/30')}>
                  <span className={cx('flex h-6 w-6 items-center justify-center rounded-full text-[12px] font-semibold tnum',
                    isToday ? 'bg-bronze text-white' : isSel ? 'bg-forest text-on-forest' : inMonth ? 'text-ink' : 'text-faint')}>{d.getDate()}</span>
                  {ev.slice(0, 2).map((e) => (
                    <span key={e.id} className={cx('truncate rounded px-1.5 py-[1px] text-[11px] font-medium', TYPES[e.type].chip)}>
                      {timeOf(e.at) && (e.type === 'meeting' || e.type === 'follow_up') ? `${timeOf(e.at)} ` : ''}{e.title}
                    </span>
                  ))}
                  {ev.length > 2 && <span className="px-1 text-[11px] font-medium text-muted">+{ev.length - 2} more</span>}
                  <span className="absolute right-1.5 top-1.5 hidden h-5 w-5 items-center justify-center rounded text-faint group-hover:flex" aria-hidden>
                    <CalendarPlus size={13} />
                  </span>
                </button>
              );
            })}
          </div>
        </section>

        <div className="space-y-6">
          <section className="rounded-xl border border-line bg-surface shadow-card">
            <header className="flex items-center justify-between border-b border-line px-4 py-3">
              <h2 className="text-[14px] font-semibold text-ink">{selected === today ? 'Today' : nice(selected)}</h2>
              <Button size="sm" variant="ghost" icon={<CalendarPlus size={14} />} onClick={() => setAdding(selected)}>Add</Button>
            </header>
            <DayList events={byDay[selected] || []} onChanged={reload} />
          </section>

          <section className="rounded-xl border border-line bg-surface shadow-card">
            <header className="border-b border-line px-4 py-3"><h2 className="text-[14px] font-semibold text-ink">Coming up</h2>
              <p className="text-[12px] text-muted">Your meetings and follow-ups in the next 30 days</p></header>
            {nextUp.length ? (
              <ul className="divide-y divide-line">{nextUp.map((e) => (
                <li key={e.id}>
                  <button type="button" onClick={() => { const d = new Date(`${e.at.slice(0, 10)}T00:00:00`); setMonth(new Date(d.getFullYear(), d.getMonth(), 1)); setSelected(e.at.slice(0, 10)); }}
                    className="flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-sunken/60">
                    <span className="w-11 shrink-0 text-center leading-tight">
                      <span className="block text-[10.5px] font-semibold uppercase text-bronze">{new Date(`${e.at.slice(0, 10)}T00:00:00`).toLocaleDateString('en-IN', { month: 'short' })}</span>
                      <span className="block text-[18px] font-semibold text-ink tnum">{Number(e.at.slice(8, 10))}</span>
                    </span>
                    <span className="min-w-0"><span className="block truncate text-[13px] font-semibold text-ink">{e.title}</span>
                      <span className="block truncate text-[12px] text-muted">{e.type === 'meeting' ? 'Meeting' : 'Follow-up'} · {timeOf(e.at)}{e.note ? ` · ${e.note}` : ''}</span></span>
                  </button>
                </li>
              ))}</ul>
            ) : <div className="px-4"><EmptyState title="Nothing scheduled">Double-click any day to plan a call.</EmptyState></div>}
          </section>
        </div>
      </div>

      {adding && <ScheduleDialog date={adding} onClose={() => setAdding(null)} onSaved={() => { setSelected(adding); setAdding(null); reload(); }} />}
    </div>
  );
}

function DayList({ events, onChanged }: { events: CalEvent[]; onChanged: () => void }) {
  const toast = useToast();
  if (!events.length) return <div className="px-4"><EmptyState title="Nothing on this day">Click “Add” to schedule a call or a reminder.</EmptyState></div>;
  const remove = async (e: CalEvent) => {
    try { await api.del(`/platform/calendar/events/${e.activity_id}`); toast('Removed from calendar'); onChanged(); }
    catch (er) { toast(errorMessage(er), 'error'); }
  };
  return (
    <ul className="divide-y divide-line">{events.map((e) => (
      <li key={e.id} className="flex items-start gap-3 px-4 py-3">
        <span className={cx('mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg', TYPES[e.type].chip)}>{TYPES[e.type].icon}</span>
        <div className="min-w-0 flex-1">
          {e.link ? <Link to={e.link} className="block truncate text-[13.5px] font-semibold text-ink hover:text-forest">{e.title}</Link>
            : <span className="block truncate text-[13.5px] font-semibold text-ink">{e.title}</span>}
          <span className="block text-[12px] text-muted">{TYPES[e.type].label.replace(/s$/, '')}{timeOf(e.at) && (e.type === 'meeting' || e.type === 'follow_up') ? ` · ${timeOf(e.at)}` : ''}{e.who ? ` · ${e.who}` : ''}</span>
          {e.note && <p className="mt-1 text-[12.5px] text-ink/80">{e.note}</p>}
        </div>
        {e.activity_id && <button type="button" onClick={() => remove(e)} aria-label="Remove" title="Remove" className="rounded p-1 text-faint hover:bg-danger-soft hover:text-danger"><Trash2 size={14} /></button>}
      </li>
    ))}</ul>
  );
}

function ScheduleDialog({ date, onClose, onSaved }: { date: string; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const list = useApi<EnquiryList>('/platform/enquiries', { status: '', limit: 100 });
  const options = (list.data?.items || []).filter((e) => !['rejected', 'closed'].includes(e.status));
  const [f, setF] = useState({ enquiry_id: '', kind: 'meeting', date, time: '10:00', note: '' });
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await api.post('/platform/calendar/events', { enquiry_id: Number(f.enquiry_id), kind: f.kind, at: `${f.date}T${f.time}:00`, note: f.note.trim() });
      toast(f.kind === 'meeting' ? 'Meeting scheduled' : 'Follow-up added');
      onSaved();
    } catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(false); }
  };
  return (
    <Dialog open onClose={onClose} title="Schedule" description="It's saved to that university's history too."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!f.enquiry_id || f.note.trim().length < 2 || !f.date || !f.time} onClick={save}>Save</Button></>}>
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Type">
          {(['meeting', 'follow_up'] as const).map((k) => (
            <button key={k} type="button" role="radio" aria-checked={f.kind === k} onClick={() => setF({ ...f, kind: k })}
              className={cx('flex items-center gap-2 rounded-lg border p-3 text-left transition', f.kind === k ? 'border-forest bg-forest-soft/60' : 'border-line hover:border-forest/40')}>
              <span className={cx('flex h-8 w-8 items-center justify-center rounded-lg', TYPES[k].chip)}>{TYPES[k].icon}</span>
              <span><span className="block text-[13.5px] font-semibold text-ink">{k === 'meeting' ? 'Meeting' : 'Follow-up'}</span>
                <span className="block text-[11.5px] text-muted">{k === 'meeting' ? 'Call, demo or visit' : 'A reminder to check in'}</span></span>
            </button>
          ))}
        </div>
        <Field label="University"><Select value={f.enquiry_id} onChange={(e) => setF({ ...f, enquiry_id: e.target.value })}>
          <option value="">{list.loading ? 'Loading…' : 'Choose…'}</option>{options.map((e) => <option key={e.id} value={e.id}>{e.university_name}</option>)}</Select></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Date"><Input type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>
          <Field label="Time"><Input type="time" value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} /></Field>
        </div>
        <Field label="What's it about?"><Textarea value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} className="min-h-[64px]"
          placeholder={f.kind === 'meeting' ? 'e.g. Product demo with the Registrar' : 'e.g. Ask if the agreement is signed'} /></Field>
      </div>
    </Dialog>
  );
}
