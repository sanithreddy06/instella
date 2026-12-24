/**
 * Attendance Recovery Planner. The server works out, per subject, how many of the coming classes are needed to get
 * back above the university's rule (`/assistant/attendance-plan`). Two sliders make it a what-if:
 * "classes left" re-asks the server; "I'll attend …%" projects each subject instantly in the browser.
 */
import { useEffect, useState } from 'react';
import { CalendarCheck, Sparkles } from 'lucide-react';
import { useApi } from '../lib/useApi';
import { cx } from './ui';

interface SubjectPlan {
  subject: string; code: string; attended: number; held: number; current: number; remaining: number;
  need: number; can_miss: number; best_possible: number; status: 'safe' | 'recoverable' | 'condonation' | 'critical'; message: string;
}
interface Plan { name: string; target: number; floor: number; remaining: number; overall_current: number; subjects: SubjectPlan[]; summary: string; below: number }

const STATUS: Record<SubjectPlan['status'], { label: string; cls: string }> = {
  safe: { label: 'On track', cls: 'bg-ok-soft text-ok' },
  recoverable: { label: 'Recoverable', cls: 'bg-bronze-soft text-bronze' },
  condonation: { label: 'Condonation', cls: 'bg-caution-soft text-caution' },
  critical: { label: 'Talk to mentor', cls: 'bg-danger-soft text-danger' },
};

export function AttendancePlanner({ studentId, you = true }: { studentId?: number; you?: boolean }) {
  const [left, setLeft] = useState(15);
  const [debounced, setDebounced] = useState(15);
  const [attendPct, setAttendPct] = useState(100);
  useEffect(() => { const t = setTimeout(() => setDebounced(left), 250); return () => clearTimeout(t); }, [left]);
  const plan = useApi<Plan>('/assistant/attendance-plan', { student_id: studentId, remaining: debounced });
  const p = plan.data;
  const project = (s: SubjectPlan) => {
    const attend = Math.round((attendPct / 100) * s.remaining);
    return Math.round((1000 * (s.attended + attend)) / (s.held + s.remaining)) / 10;
  };
  const projectedBelow = p ? p.subjects.filter((s) => project(s) < p.target).length : 0;

  return (
    <section className="overflow-hidden rounded-xl border border-line bg-surface shadow-card">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4" style={{ background: 'linear-gradient(120deg, rgb(var(--forest-soft)), rgb(var(--surface)) 70%)' }}>
        <div>
          <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink"><CalendarCheck size={17} className="text-forest" />Attendance Recovery Planner</h2>
          <p className="mt-0.5 text-[12.5px] text-muted">Exactly how many classes {you ? 'you need' : 'are needed'} in each subject to stay above {p?.target ?? 75}%. Move the sliders to try a plan.</p>
        </div>
        {p && <span className={cx('rounded-full px-2.5 py-1 text-[12px] font-semibold', p.below ? 'bg-bronze-soft text-bronze' : 'bg-ok-soft text-ok')}>{p.below ? `${p.below} of ${p.subjects.length} subjects below ${p.target}%` : 'All subjects on track'}</span>}
      </header>

      <div className="grid gap-4 border-b border-line px-5 py-4 sm:grid-cols-2">
        <label className="block">
          <span className="flex justify-between text-[12.5px] font-medium text-muted"><span>Classes left in each subject</span><span className="font-semibold text-ink tnum">{left}</span></span>
          <input type="range" min={5} max={30} value={left} onChange={(e) => setLeft(Number(e.target.value))} className="mt-2 w-full accent-[rgb(var(--forest))]" aria-label="Classes left in each subject" />
        </label>
        <label className="block">
          <span className="flex justify-between text-[12.5px] font-medium text-muted"><span>{you ? 'If I attend' : 'If they attend'}</span><span className="font-semibold text-ink tnum">{attendPct}% of them</span></span>
          <input type="range" min={0} max={100} step={5} value={attendPct} onChange={(e) => setAttendPct(Number(e.target.value))} className="mt-2 w-full accent-[rgb(var(--bronze))]" aria-label="Share of upcoming classes attended" />
        </label>
      </div>

      {plan.error ? <p className="px-5 py-4 text-[13px] text-danger">{plan.error}</p> : !p ? (
        <div className="space-y-2 px-5 py-4">{[0, 1, 2].map((i) => <div key={i} className="skeleton h-8" />)}</div>
      ) : !p.subjects.length ? <p className="px-5 py-6 text-center text-[13px] text-muted">No attendance recorded for this semester yet.</p> : (
        <>
          <div className="flex gap-2 border-b border-line bg-violet-soft/40 px-5 py-3 text-[13px] text-ink">
            <Sparkles size={15} className="mt-0.5 shrink-0 text-violet" />
            <span>{attendPct === 100 ? p.summary
              : projectedBelow ? `Attending ${attendPct}% of the next ${p.remaining} classes leaves ${projectedBelow} subject${projectedBelow === 1 ? '' : 's'} below ${p.target}%.`
                : `Attending ${attendPct}% of the next ${p.remaining} classes keeps every subject above ${p.target}%.`}</span>
          </div>
          <ul className="divide-y divide-line">{p.subjects.map((s) => {
            const proj = project(s);
            const projOk = proj >= p.target;
            return (
              <li key={s.code} className="px-5 py-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="min-w-0"><span className="block truncate text-[13.5px] font-semibold text-ink">{s.subject}</span>
                    <span className="text-[12px] text-muted">{s.attended} of {s.held} classes · {s.current}% now</span></span>
                  <span className={cx('rounded-full px-2 py-[2px] text-[11.5px] font-semibold', STATUS[s.status].cls)}>{STATUS[s.status].label}</span>
                </div>
                {/* bar: current (solid), projected (outline marker), rule (line) */}
                <div className="relative mt-2 h-2.5 rounded-full bg-sunken" role="img" aria-label={`${s.current}% now, ${proj}% projected, rule ${p.target}%`}>
                  <div className={cx('h-full rounded-full', s.current >= p.target ? 'bg-forest' : 'bg-bronze')} style={{ width: `${Math.min(100, s.current)}%` }} />
                  <div className={cx('absolute -top-1 h-4.5 w-1.5 -translate-x-1/2 rounded-full ring-2 ring-surface', projOk ? 'bg-ok' : 'bg-danger')} style={{ left: `${Math.min(100, proj)}%`, height: 18 }} title={`Projected ${proj}%`} />
                  <div className="absolute -top-1.5 h-5 w-px bg-ink/60" style={{ left: `${p.target}%` }} title={`Rule ${p.target}%`} />
                </div>
                <div className="mt-1.5 flex flex-wrap justify-between gap-2 text-[12.5px]">
                  <span className="text-ink/85">{s.message}</span>
                  <span className={cx('font-semibold tnum', projOk ? 'text-ok' : 'text-danger')}>→ {proj}% if {attendPct}% attended</span>
                </div>
              </li>
            );
          })}</ul>
          <p className="border-t border-line px-5 py-2.5 text-[11.5px] text-faint">Rule {p.target}% · condonation possible from {p.floor}% · based on recorded classes this semester.</p>
        </>
      )}
    </section>
  );
}
