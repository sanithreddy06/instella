/**
 * Attendance watch (mentor). Lists every mentee subject below the attendance rule, straight from recorded
 * attendance (`/risk/attendance-watch`). "Send alert" raises a mentor alert (`POST /risk/alerts`), which appears on
 * the student's Support & alerts page and in their notifications.
 */
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { BellRing, Check, Send } from 'lucide-react';
import { api, errorMessage } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useApi } from '../lib/useApi';
import { Async, Avatar, Button, cx, Dialog, EmptyState, Field, Panel, Textarea, useToast } from './ui';

interface WatchRow {
  student_id: number; name: string; usn: string; semester: number; subject_id: number; subject: string; code: string;
  attended: number; held: number; percent: number; severity: 'HIGH' | 'CRITICAL';
  alert: { id: number; status: string; by_mentor: boolean } | null;
}
interface Watch { target: number; floor: number; items: WatchRow[] }

const SEV = [
  { id: 'MODERATE', label: 'Moderate', cls: 'border-info text-info bg-info-soft' },
  { id: 'HIGH', label: 'High', cls: 'border-bronze text-bronze bg-bronze-soft' },
  { id: 'CRITICAL', label: 'Critical', cls: 'border-danger text-danger bg-danger-soft' },
];

function SendAlertDialog({ row, target, onClose, onSent }: { row: WatchRow; target: number; onClose: () => void; onSent: () => void }) {
  const { me } = useAuth();
  const toast = useToast();
  const mentor = (me?.full_name || '').replace(/\s*\[.*\]/, '');
  const first = row.name.split(' ')[0];
  // Same arithmetic as the Attendance Recovery Planner, assuming 15 classes left.
  const need = Math.max(0, Math.ceil((target / 100) * (row.held + 15) - row.attended));
  const [severity, setSeverity] = useState<string>(row.severity);
  const [msg, setMsg] = useState(
    `Hi ${first},\n\nYour attendance in ${row.subject} is ${row.percent}% (${row.attended} of ${row.held} classes), below the ${target}% requirement. `
    + (need <= 15 ? `If you attend at least ${need} of the next 15 classes you'll be back above ${target}%. ` : `Let's talk about condonation options. `)
    + `Let's meet this week to plan it together.\n\n${mentor}`);
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      await api.post('/risk/alerts', { student_id: row.student_id, subject_id: row.subject_id, severity, message: msg.trim() });
      toast(`Alert sent to ${first}`); onSent(); onClose();
    } catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(false); }
  };
  return (
    <Dialog open onClose={onClose} title={`Send an alert to ${row.name}`} description={`${row.subject} · ${row.percent}% attendance (${row.attended}/${row.held} classes)`}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={msg.trim().length < 5} onClick={send} icon={<Send size={14} />}>Send alert</Button></>}>
      <div className="space-y-4">
        <div>
          <span className="label mb-1.5 block">How urgent?</span>
          <div className="flex gap-2" role="radiogroup" aria-label="Severity">
            {SEV.map((s) => (
              <button key={s.id} type="button" role="radio" aria-checked={severity === s.id} onClick={() => setSeverity(s.id)}
                className={cx('flex-1 rounded-lg border px-3 py-2 text-[13px] font-semibold transition', severity === s.id ? s.cls : 'border-line text-muted hover:border-line-strong')}>{s.label}</button>
            ))}
          </div>
        </div>
        <Field label={`Message to ${first}`} hint="They see this on their Support & alerts page and get a notification.">
          <Textarea value={msg} onChange={(e) => setMsg(e.target.value)} className="min-h-[150px]" />
        </Field>
      </div>
    </Dialog>
  );
}

export function AttendanceWatch() {
  const watch = useApi<Watch>('/risk/attendance-watch');
  const [sending, setSending] = useState<WatchRow | null>(null);
  return (
    <Panel padded={false}
      title={<span className="flex items-center gap-2"><BellRing size={16} className="text-bronze" />Attendance watch</span>}
      description={watch.data ? `Your mentees' subjects below ${watch.data.target}%, from recorded attendance. Send an alert and the student sees it straight away.` : 'Checking attendance…'}>
      <Async state={watch}>{(w) => w.items.length ? (
        <ul className="max-h-[420px] divide-y divide-line overflow-y-auto">{w.items.map((r) => (
          <li key={`${r.student_id}-${r.subject_id}`} className="flex flex-wrap items-center gap-3 px-5 py-3">
            <Avatar name={r.name} size={32} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline gap-x-2">
                <Link to={`/app/students/${r.student_id}`} className="font-semibold text-ink hover:text-forest">{r.name}</Link>
                <span className="text-[12.5px] text-muted">{r.subject}</span>
              </div>
              <div className="mt-1 flex items-center gap-2">
                <span className="relative h-1.5 w-36 overflow-hidden rounded-full bg-sunken">
                  <span className={cx('absolute inset-y-0 left-0 rounded-full', r.severity === 'CRITICAL' ? 'bg-danger' : 'bg-bronze')} style={{ width: `${r.percent}%` }} />
                </span>
                <span className={cx('text-[12.5px] font-semibold tnum', r.severity === 'CRITICAL' ? 'text-danger' : 'text-bronze')}>{r.percent}%</span>
                <span className="text-[12px] text-faint">{r.attended}/{r.held}</span>
              </div>
            </div>
            {r.alert?.by_mentor
              ? <span className="inline-flex items-center gap-1 rounded-full bg-ok-soft px-2.5 py-1 text-[12px] font-semibold text-ok"><Check size={13} />Alert sent</span>
              : <span className="flex items-center gap-2">
                  {r.alert && <span className="hidden text-[11.5px] text-faint sm:inline" title="An automatic alert is already open">Auto-alert open</span>}
                  <Button size="sm" variant="primary" icon={<Send size={13} />} onClick={() => setSending(r)}>Send alert</Button>
                </span>}
          </li>
        ))}</ul>
      ) : <div className="px-5"><EmptyState title="Everyone is above the rule">No mentee is below the attendance requirement in any subject.</EmptyState></div>}</Async>
      {sending && watch.data && <SendAlertDialog row={sending} target={watch.data.target} onClose={() => setSending(null)} onSent={watch.reload} />}
    </Panel>
  );
}
