import { ReactNode, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, Award, CalendarCheck, Copy, FlagTriangleRight, GraduationCap, HeartHandshake, Plus, RefreshCw, Sparkles, UserPlus, Users } from 'lucide-react';
import { api, errorMessage } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useApi } from '../lib/useApi';
import { cleanName, fmtDate, num, pct, titleCase } from '../lib/format';
import { PageHeader } from '../components/shell';
import { Distribution } from '../components/charts';
import { AttendanceWatch } from '../components/attendanceWatch';
import type { AdminAnalytics, AdminDashboard, MentorDashboard, PlacementDashboard, Application, CareerRole, DepartmentSummary, FacultyAnalytics, Opportunity, PlacementReadiness, RiskAlertList, RiskStatistics, RoleDashboard, StudentProfile } from '../types/api';
import {
  Async, Avatar, Badge, Button, cx, DataTable, Dialog, Drawer, EmptyState, Field, Input, Meter, Notice, Pagination, Panel, SearchInput, Select,
  Stat, StatStrip, StatusBadge, Textarea, Toolbar, useToast,
} from '../components/ui';

const words = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'];
const say = (n: number) => (n <= 10 ? words[n] : String(n));
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/* ------------------------------------------------------------------ faculty */
export function FacultyOverview() {
  const { me, hasModule } = useAuth();
  const nav = useNavigate();
  const a = useApi<FacultyAnalytics>('/students/analytics/faculty');
  const alerts = useApi<RiskAlertList>(hasModule('risk_identification') ? '/risk/alerts' : null, { status: 'ACTIVE', limit: 6 });
  const minAtt = me?.university?.academic_structure?.minimum_attendance_percent ?? 75;
  const below = (a.data?.students_summary || []).filter((s) => s.attendance < minAtt);
  return (
    <div>
      <PageHeader meta={a.data?.department_name}
        title={a.data ? `${cap(say(a.data.total_assigned_students))} students in ${say(a.data.assigned_courses?.length || 0)} ${a.data.assigned_courses?.length === 1 ? 'course' : 'courses'}.` : 'Your teaching'}
        lede={a.data ? (below.length ? `${cap(say(below.length))} ${below.length === 1 ? 'is' : 'are'} below the ${minAtt}% attendance requirement.` : 'Attendance in your sections is above the requirement.') : undefined} />
      <Async state={a} rows={3}>{(d) => !d.profile_configured ? (
        <Notice title="Your faculty profile hasn’t been set up yet">Your administrator links your account to a department and assigns the sections you teach. Your students will appear here once that is done.</Notice>
      ) : (
        <>
          <StatStrip className="mb-6">
            <Stat label="Average attendance" value={pct(d.average_cohort_attendance, 1)} tone={d.average_cohort_attendance < minAtt ? 'attention' : undefined} />
            <Stat label="Average internal marks" value={pct(d.average_cohort_marks, 0)} />
            <Stat label="Below attendance requirement" value={below.length} tone={below.length ? 'attention' : undefined} />
            {alerts.data && <Stat label="Open alerts" value={alerts.data.total} />}
          </StatStrip>
          <div className="grid gap-6 lg:grid-cols-[1fr_2fr]">
            <Panel title="Sections you teach" padded={false}>
              <ul className="divide-y divide-line">
                {d.assigned_courses?.map((c) => (
                  <li key={c.assignment_id} className="px-4 py-2.5"><div className="font-medium">{c.subject_name}</div><div className="text-[12px] text-muted">{c.subject_code} · Section {c.section} · {c.academic_year}</div></li>
                ))}
                {!d.assigned_courses?.length && <li className="px-4 py-6"><EmptyState title="No teaching assignments yet">Your administrator assigns sections in Academic structure.</EmptyState></li>}
              </ul>
            </Panel>
            <Panel title="Students" description="Sorted by attendance, lowest first" padded={false} actions={<Link to="/app/students"><Button size="sm" variant="ghost">All students</Button></Link>}>
              <DataTable rows={d.students_summary || []} onRowClick={(s) => nav(`/app/students/${s.id}`)} initialSort={{ key: 'att', dir: 'asc' }}
                empty={<EmptyState title="No students assigned" />} columns={[
                  { key: 'n', header: 'Student', sort: (s) => s.name, render: (s) => <div><div className="font-medium">{cleanName(s.name)}</div><div className="text-[12px] text-muted">{s.usn} · Sec {s.section}</div></div> },
                  { key: 'cgpa', header: 'CGPA', align: 'right', sort: (s) => s.cgpa, render: (s) => num(s.cgpa, 2) },
                  { key: 'att', header: 'Attendance', sort: (s) => s.attendance, className: 'w-44', render: (s) => <div className="flex items-center gap-2"><Meter value={s.attendance} threshold={minAtt} className="w-20" /><span className={cx('tnum text-[12.5px]', s.attendance < minAtt && 'font-medium text-bronze')}>{pct(s.attendance)}</span></div> },
                ]} />
            </Panel>
          </div>
          {!!alerts.data?.items.length && (
            <Panel className="mt-6" title="Recent alerts for your students" padded={false} actions={<Link to="/app/alerts"><Button size="sm" variant="ghost">Review alerts</Button></Link>}>
              <DataTable rows={alerts.data.items} dense columns={[
                { key: 's', header: 'Student', render: (x) => cleanName(x.student_name) },
                { key: 'r', header: 'Rule', render: (x) => x.rule_name },
                { key: 'v', header: 'Severity', render: (x) => <StatusBadge status={x.severity} /> },
              ]} />
            </Panel>
          )}
        </>
      )}</Async>
    </div>
  );
}

/* ------------------------------------------------------------------ mentor */
interface Priority {
  student_id: number; name: string; usn: string; semester: number; attendance: number | null; cgpa: number | null;
  level: 'critical' | 'high' | 'watch'; why: string; suggestion: string;
  case: { id: number; title: string; status: string } | null;
}
interface Priorities { brief: string; need_support: number; total: number; open_cases: number; items: Priority[]; took_ms: number }
interface Prep { name: string; summary: string; talking_points: string[]; message: string; kind: 'ai' | 'template'; took_ms: number }

const LEVEL: Record<Priority['level'], { label: string; cls: string; bar: string }> = {
  critical: { label: 'Act today', cls: 'bg-danger-soft text-danger', bar: 'bg-danger' },
  high: { label: 'This week', cls: 'bg-bronze-soft text-bronze', bar: 'bg-bronze' },
  watch: { label: 'Keep an eye', cls: 'bg-info-soft text-info', bar: 'bg-info' },
};

/** AI meeting prep: summary, talking points and an editable draft message, for one student. */
function PrepDrawer({ student, onClose }: { student: Priority; onClose: () => void }) {
  const toast = useToast();
  const [prep, setPrep] = useState<Prep | null>(null);
  const [msg, setMsg] = useState('');
  const [loading, setLoading] = useState(true);
  const load = async () => {
    setLoading(true);
    try { const p = await api.post<Prep>('/assistant/prep', { student_id: student.student_id }); setPrep(p); setMsg(p.message); }
    catch (e) { toast(errorMessage(e), 'error'); } finally { setLoading(false); }
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [student.student_id]);
  const copy = async () => { try { await navigator.clipboard.writeText(msg); toast('Message copied'); } catch { toast('Copy blocked: select the text instead', 'error'); } };
  return (
    <Drawer open onClose={onClose} title={<span className="flex items-center gap-2"><Sparkles size={16} className="text-violet" />Prepare for {student.name.split(' ')[0]}</span>}
      subtitle={`${student.usn} · Semester ${student.semester} · ${student.why}`}
      footer={<><Link to={`/app/students/${student.student_id}`}><Button>Open full profile</Button></Link><Button variant="primary" onClick={onClose}>Done</Button></>}>
      {loading && !prep ? (
        <div className="space-y-3 py-2" aria-busy="true">
          <div className="flex items-center gap-2 text-[13px] text-muted"><Sparkles size={14} className="animate-pulse text-violet" />Instella Assistant is reading {student.name.split(' ')[0]}’s record…</div>
          {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-4" style={{ width: `${90 - i * 12}%` }} />)}
        </div>
      ) : prep && (
        <div className="space-y-5">
          <section>
            <h3 className="mb-1.5 text-[12px] font-semibold uppercase tracking-wide text-faint">In short</h3>
            <p className="text-[14px] leading-relaxed text-ink">{prep.summary}</p>
          </section>
          <section>
            <h3 className="mb-2 text-[12px] font-semibold uppercase tracking-wide text-faint">Talk about</h3>
            <ol className="space-y-2">{prep.talking_points.map((t, i) => (
              <li key={i} className="flex gap-2.5 text-[13.5px] text-ink"><span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-forest-soft text-[11px] font-semibold text-forest">{i + 1}</span>{t}</li>
            ))}</ol>
          </section>
          <section>
            <div className="mb-1.5 flex items-center justify-between">
              <h3 className="text-[12px] font-semibold uppercase tracking-wide text-faint">Message to send</h3>
              <span className="flex gap-1">
                <Button size="sm" variant="ghost" loading={loading} icon={<RefreshCw size={13} />} onClick={load}>New draft</Button>
                <Button size="sm" icon={<Copy size={13} />} onClick={copy}>Copy</Button>
              </span>
            </div>
            <Textarea value={msg} onChange={(e) => setMsg(e.target.value)} className="min-h-[150px]" aria-label="Draft message" />
          </section>
          <p className="flex items-center gap-1.5 text-[11.5px] text-faint">
            <Sparkles size={12} />{prep.kind === 'ai' ? `Written by Instella Assistant from live records in ${(prep.took_ms / 1000).toFixed(1)} s.` : 'Prepared from live records.'} Read it before sending.
          </p>
        </div>
      )}
    </Drawer>
  );
}

export function MentorOverview() {
  const { me } = useAuth();
  const p = useApi<Priorities>('/assistant/priorities');
  const d = useApi<RoleDashboard<MentorDashboard['quick_stats'], MentorDashboard['details']>>('/dashboards/me');
  const [prepFor, setPrepFor] = useState<Priority | null>(null);
  const q = d.data?.quick_stats;
  const det = d.data?.details;
  const first = cleanName(me?.full_name || '').replace(/^(Dr|Prof|Mr|Ms|Mrs)\.?\s+/i, '').split(' ')[0];
  return (
    <div>
      <section className="relative mb-6 overflow-hidden rounded-2xl p-6 text-white shadow-lift sm:p-8" style={{ background: 'linear-gradient(120deg, #0F5A54 0%, #127A71 55%, #1B8C80 100%)' }}>
        <span aria-hidden className="pointer-events-none absolute -right-10 -top-16 h-56 w-56 rounded-full" style={{ background: 'radial-gradient(circle, rgba(240,138,112,0.5), rgba(240,138,112,0) 70%)' }} />
        <div className="relative flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
          <div className="max-w-2xl">
            <p className="text-[12.5px] font-medium uppercase tracking-[0.12em] text-white/70">{hello()}, {first}</p>
            <p className="mt-2 flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-wide text-[#F7B7A6]"><Sparkles size={13} />Your AI brief</p>
            <h1 className="mt-1 text-[22px] font-semibold leading-snug text-white sm:text-[24px]">{p.data ? p.data.brief : 'Reading your mentees’ records…'}</h1>
          </div>
          <Link to="/app/assistant"><Button className="bg-[#F08A70] text-white hover:bg-[#E77A5F]" icon={<Sparkles size={15} />}>Ask Instella Assistant</Button></Link>
        </div>
      </section>

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <KpiCard to="/app/students" icon={<Users size={18} />} label="Mentees" value={q?.total_mentees ?? p.data?.total ?? '…'} hint="Assigned to you" />
        <KpiCard to="/app/alerts" tone="coral" icon={<FlagTriangleRight size={18} />} label="Need you" value={p.data?.need_support ?? '…'} hint="Ranked below by urgency" />
        <KpiCard to="/app/interventions" tone="plum" icon={<HeartHandshake size={18} />} label="Open support cases" value={q?.open_interventions ?? '…'} hint="Cases you’re running" />
        <KpiCard to="/app/interventions" tone="blue" icon={<CalendarCheck size={18} />} label="Follow-ups due" value={q?.pending_followups_count ?? '…'} hint="Scheduled check-ins" />
      </div>

      <div className="mb-6"><AttendanceWatch /></div>

      <div className="grid items-start gap-6 lg:grid-cols-[1.6fr_1fr]">
        <Panel title={<span className="flex items-center gap-2">Today’s priorities <Badge tone="olive" className="bg-violet-soft text-violet"><Sparkles size={11} />Live priorities</Badge></span>}
          description="Who needs you most, why, and one suggested next step. Updated from live records every time you open this page." padded={false}>
          <Async state={p}>{(x) => x.items.length ? (
            <ul className="divide-y divide-line">{x.items.map((it) => (
              <li key={it.student_id} className="relative px-5 py-4">
                <span className={cx('absolute inset-y-3 left-0 w-1 rounded-r', LEVEL[it.level].bar)} aria-hidden />
                <div className="flex flex-wrap items-start gap-3">
                  <Avatar name={it.name} size={36} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link to={`/app/students/${it.student_id}`} className="font-semibold text-ink hover:text-forest">{it.name}</Link>
                      <span className={cx('rounded-full px-2 py-[1px] text-[11.5px] font-semibold', LEVEL[it.level].cls)}>{LEVEL[it.level].label}</span>
                    </div>
                    <div className="text-[12.5px] text-muted">{it.why}</div>
                    <div className="mt-2 flex gap-2 rounded-lg bg-violet-soft/50 px-3 py-2 text-[13px] text-ink">
                      <Sparkles size={14} className="mt-0.5 shrink-0 text-violet" /><span>{it.suggestion}</span>
                    </div>
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      <Button size="sm" variant="primary" icon={<Sparkles size={13} />} onClick={() => setPrepFor(it)}>Prepare for meeting</Button>
                      {it.case
                        ? <Link to="/app/interventions"><Button size="sm" icon={<HeartHandshake size={13} />}>Open case</Button></Link>
                        : <Link to={`/app/alerts`}><Button size="sm" icon={<FlagTriangleRight size={13} />}>Review alerts</Button></Link>}
                    </div>
                  </div>
                </div>
              </li>
            ))}</ul>
          ) : <div className="px-5"><EmptyState title="Everyone is on track">No mentee needs you right now. Nice work.</EmptyState></div>}</Async>
        </Panel>

        <div className="space-y-6">
          <Panel title="Upcoming follow-ups" padded={false}>
            {det?.pending_followups?.length ? <ul className="divide-y divide-line">{det.pending_followups.slice(0, 6).map((f) => (
              <li key={f.id} className="flex items-center gap-3 px-5 py-2.5">
                <span className="w-10 shrink-0 text-center leading-tight"><span className="block text-[10.5px] font-semibold uppercase text-bronze">{fmtDate(f.scheduled_date).split(' ')[1] || ''}</span><span className="block text-[16px] font-semibold text-ink tnum">{fmtDate(f.scheduled_date).split(' ')[0]}</span></span>
                <span className="min-w-0"><span className="block truncate font-medium text-ink">{cleanName(f.student_name)}</span><span className="block truncate text-[12px] text-muted">{f.intervention_title || `Case #${f.intervention_id}`}</span></span>
              </li>
            ))}</ul> : <div className="px-5"><EmptyState title="Nothing scheduled">Schedule a follow-up from any support case.</EmptyState></div>}
          </Panel>
          <Panel title="All mentees" description="Lowest attendance first" padded={false}
            actions={<Link to="/app/students"><Button size="sm" variant="ghost" icon={<ArrowRight size={14} />}>See all</Button></Link>}>
            <ul className="divide-y divide-line">{[...(det?.mentee_roster || [])].sort((a, b) => a.attendance - b.attendance).slice(0, 8).map((m) => (
              <li key={m.id}>
                <Link to={`/app/students/${m.id}`} className="flex items-center gap-3 px-5 py-2.5 hover:bg-sunken/60">
                  <span className="min-w-0 flex-1"><span className="block truncate text-[13.5px] font-medium text-ink">{cleanName(m.name)}</span><span className="text-[12px] text-muted">Sem {m.semester} · CGPA {num(m.cgpa, 2)}</span></span>
                  <span className={cx('text-[13px] font-semibold tnum', m.attendance < (me?.university?.academic_structure?.minimum_attendance_percent ?? 75) ? 'text-bronze' : 'text-ink')}>{pct(m.attendance)}</span>
                </Link>
              </li>
            ))}</ul>
          </Panel>
        </div>
      </div>

      {prepFor && <PrepDrawer student={prepFor} onClose={() => setPrepFor(null)} />}
    </div>
  );
}

/* ------------------------------------------------------------------ administrator */
const hello = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'; };

/** A big clickable number that leads to the list behind it. */
function KpiCard({ to, label, value, hint, tone = 'teal', icon }: { to: string; label: string; value: ReactNode; hint: ReactNode; tone?: 'teal' | 'coral' | 'plum' | 'blue'; icon: ReactNode }) {
  const toneCls = { teal: 'bg-forest-soft text-forest', coral: 'bg-bronze-soft text-bronze', plum: 'bg-violet-soft text-violet', blue: 'bg-info-soft text-info' }[tone];
  return (
    <Link to={to} className="group flex flex-col rounded-xl border border-line bg-surface p-4 shadow-card transition hover:-translate-y-0.5 hover:border-forest/40 hover:shadow-lift">
      <span className="flex items-center justify-between">
        <span className={cx('flex h-9 w-9 items-center justify-center rounded-lg', toneCls)}>{icon}</span>
        <ArrowRight size={16} className="text-faint transition group-hover:translate-x-0.5 group-hover:text-forest" />
      </span>
      <span className={cx('mt-3 text-[28px] font-semibold leading-none tnum', tone === 'coral' ? 'text-bronze' : 'text-ink')}>{value}</span>
      <span className="mt-2 text-[13.5px] font-semibold text-ink">{label}</span>
      <span className="text-[12.5px] text-muted">{hint}</span>
    </Link>
  );
}

export function AdminOverview() {
  const { me, hasModule } = useAuth();
  const riskOn = hasModule('risk_identification');
  const a = useApi<AdminAnalytics>('/students/analytics/admin');
  const risk = useApi<RiskStatistics>(riskOn ? '/risk/statistics' : null);
  const urgent = useApi<RiskAlertList>(riskOn ? '/risk/alerts' : null, { status: 'ACTIVE', severity: 'CRITICAL', limit: 6 });
  const depts = useApi<DepartmentSummary[]>('/tenant/departments');
  const dash = useApi<RoleDashboard<AdminDashboard['quick_stats'], AdminDashboard['details']>>(hasModule('interventions') ? '/dashboards/me' : null);
  const minAtt = me?.university?.academic_structure?.minimum_attendance_percent ?? 75;
  const firstName = cleanName(me?.full_name || '').replace(/^(Dr|Prof|Mr|Ms|Mrs)\.?\s+/i, '').split(' ')[0];
  const deptId = (code: string) => depts.data?.find((d) => d.code === code)?.id;
  const iv = dash.data?.quick_stats?.intervention_stats;
  const openCases = iv ? iv.in_progress + iv.assigned + iv.open : null;

  return (
    <div>
      <section className="relative mb-6 overflow-hidden rounded-2xl p-6 text-white shadow-lift sm:p-8" style={{ background: 'linear-gradient(120deg, #0F5A54 0%, #127A71 55%, #1B8C80 100%)' }}>
        <span aria-hidden className="pointer-events-none absolute -right-10 -top-16 h-56 w-56 rounded-full" style={{ background: 'radial-gradient(circle, rgba(240,138,112,0.5), rgba(240,138,112,0) 70%)' }} />
        <div className="relative flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-[12.5px] font-medium uppercase tracking-[0.12em] text-white/70">{me?.university?.name}</p>
            <h1 className="mt-1 text-[28px] font-semibold leading-tight text-white">{hello()}, {firstName}</h1>
            <p className="mt-1.5 max-w-xl text-[14px] text-white/80">
              {risk.data ? (risk.data.total_students_at_risk
                ? `${risk.data.total_students_at_risk} students need support right now${risk.data.severity_distribution.critical ? `, ${risk.data.severity_distribution.critical} of their alerts are critical` : ''}.`
                : 'No student has an open alert. Everything is on track.') : 'Here is how your university is doing.'}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link to="/app/people"><Button className="border-white/30 bg-white/10 text-white hover:bg-white/20" icon={<UserPlus size={15} />}>Invite people</Button></Link>
            {riskOn && <Link to="/app/alerts"><Button className="bg-[#F08A70] text-white hover:bg-[#E77A5F]" icon={<FlagTriangleRight size={15} />}>Review alerts</Button></Link>}
          </div>
        </div>
      </section>

      <Async state={a} rows={4}>{(d) => (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard to="/app/students" icon={<GraduationCap size={18} />} label="Students" value={d.institutional_stats.active_students}
              hint={`${d.institutional_stats.total_departments} departments · ${d.institutional_stats.total_faculty} faculty`} />
            {riskOn && <KpiCard to="/app/alerts" tone="coral" icon={<FlagTriangleRight size={18} />} label="Need support" value={risk.data?.total_students_at_risk ?? '…'}
              hint={risk.data ? `${risk.data.total_active_alerts} open alerts` : 'Loading'} />}
            <KpiCard to="/app/students" tone="blue" icon={<CalendarCheck size={18} />} label="Average attendance" value={pct(d.institutional_stats.campus_average_attendance, 1)}
              hint={`${d.attendance_distribution.below_75_at_risk} below the ${minAtt}% rule`} />
            {openCases !== null
              ? <KpiCard to="/app/interventions" tone="plum" icon={<HeartHandshake size={18} />} label="Open support cases" value={openCases} hint={`${iv?.resolved ?? 0} resolved so far`} />
              : <KpiCard to="/app/students" tone="plum" icon={<Award size={18} />} label="Average CGPA" value={num(d.institutional_stats.campus_average_cgpa, 2)} hint="Across all students" />}
          </div>

          <div className="grid items-start gap-6 lg:grid-cols-[1.35fr_1fr]">
            {riskOn ? (
              <Panel title="Needs attention now" description="Critical alerts, newest first. Click a student to see why and act." padded={false}
                actions={<Link to="/app/alerts?severity=CRITICAL"><Button size="sm" variant="ghost" icon={<ArrowRight size={14} />}>All critical</Button></Link>}>
                <Async state={urgent}>{(l) => l.items.length ? (
                  <ul className="divide-y divide-line">{l.items.map((x) => (
                    <li key={x.id}>
                      <Link to={`/app/students/${x.student_id}`} className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-sunken/60">
                        <Avatar name={cleanName(x.student_name)} size={34} />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-semibold text-ink">{cleanName(x.student_name)}</span>
                          <span className="block truncate text-[12px] text-muted">{x.rule_name}{x.observed_display ? ` · ${x.observed_display}` : ''}</span>
                        </span>
                        <span className="hidden text-right text-[12px] text-muted sm:block">{x.student_department}<br />Sem {x.student_semester}</span>
                        <StatusBadge status={x.severity} />
                      </Link>
                    </li>
                  ))}</ul>
                ) : <div className="px-5"><EmptyState title="No critical alerts">Nothing urgent. Lower-priority alerts are under Alerts &amp; support.</EmptyState></div>}</Async>
              </Panel>
            ) : null}
            <Panel title="At a glance" padded={false}>
              <div className="space-y-5 p-5">
                <div><h3 className="mb-2 text-[12.5px] font-semibold text-muted">Attendance</h3>
                  <Distribution rows={[{ label: '85% and above', value: d.attendance_distribution.above_85 }, { label: `${minAtt}–85%`, value: d.attendance_distribution.between_75_85 }, { label: `Below ${minAtt}%`, value: d.attendance_distribution.below_75_at_risk, attention: true }]} /></div>
                <div><h3 className="mb-2 text-[12.5px] font-semibold text-muted">CGPA</h3>
                  <Distribution rows={[{ label: '8 and above', value: d.cgpa_distribution.tier_1_above_9 + d.cgpa_distribution.tier_2_8_to_9 }, { label: '6–8', value: d.cgpa_distribution.tier_3_7_to_8 + d.cgpa_distribution.tier_4_6_to_7 }, { label: 'Below 6', value: d.cgpa_distribution.below_6_at_risk, attention: true }]} /></div>
              </div>
            </Panel>
          </div>

          <div>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-[15px] font-semibold text-ink">Departments</h2>
              <Link to="/app/structure"><Button size="sm" variant="ghost" icon={<ArrowRight size={14} />}>Manage</Button></Link>
            </div>
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {d.department_wise_stats.map((r) => {
                const id = deptId(r.department_code);
                return (
                  <Link key={r.department_code} to={id ? `/app/students?department_id=${id}` : '/app/students'}
                    className="group flex flex-col rounded-xl border border-line bg-surface p-4 shadow-card transition hover:-translate-y-0.5 hover:border-forest/40 hover:shadow-lift">
                    <span className="block min-h-[40px] text-[14px] font-semibold leading-snug text-ink group-hover:text-forest">{r.department_name}</span>
                    <span className="mt-0.5 block truncate text-[12px] text-muted">{r.hod_name ? `HOD ${r.hod_name}` : r.department_code}</span>
                    <span className="mt-2">{r.at_risk_count > 0 ? <Badge tone="bronze">{r.at_risk_count} need support</Badge> : <Badge tone="ok">All on track</Badge>}</span>
                    <span className="mt-4 grid grid-cols-3 gap-2 text-center">
                      <span><span className="block text-[18px] font-semibold text-ink tnum">{r.total_students}</span><span className="text-[11.5px] text-muted">Students</span></span>
                      <span><span className="block text-[18px] font-semibold text-ink tnum">{num(r.average_cgpa, 1)}</span><span className="text-[11.5px] text-muted">CGPA</span></span>
                      <span><span className={cx('block text-[18px] font-semibold tnum', r.average_attendance < minAtt ? 'text-bronze' : 'text-ink')}>{Math.round(r.average_attendance)}%</span><span className="text-[11.5px] text-muted">Attend.</span></span>
                    </span>
                    <Meter value={r.average_attendance} threshold={minAtt} className="mt-3" label={`${r.department_name} attendance`} />
                  </Link>
                );
              })}
            </div>
          </div>
        </div>
      )}</Async>
    </div>
  );
}

/* ------------------------------------------------------------------ placement */
export function PlacementOverview() {
  const d = useApi<RoleDashboard<PlacementDashboard['quick_stats'], PlacementDashboard['details']>>('/dashboards/me');
  const q = d.data?.quick_stats;
  return (
    <div>
      <PageHeader title={q ? `${q.eligible_count} of ${q.total_students} students meet placement eligibility.` : 'Placement overview'}
        lede={q ? `${q.opportunities_count} open opportunities · ${q.placed_count} placed so far` : undefined}
        actions={<Link to="/app/opportunities"><Button variant="primary">Manage opportunities</Button></Link>} />
      <Async state={d} rows={4}>{(x) => (
        <>
          <Panel title="Application pipeline" className="mb-6">
            <ol className="grid gap-px overflow-hidden rounded border border-line bg-line sm:grid-cols-5">
              {x.quick_stats.pipeline.map((p, i) => (
                <li key={p.stage} className="bg-surface px-4 py-3">
                  <div className="text-[12px] text-muted">{i + 1}. {p.stage}</div>
                  <div className="mt-1 text-[22px] font-semibold tnum">{p.count}</div>
                </li>
              ))}
            </ol>
          </Panel>
          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Open opportunities" padded={false}>
              <DataTable rows={x.details.opportunities} dense empty={<EmptyState title="No open opportunities" />} columns={[
                { key: 't', header: 'Opportunity', render: (o) => <div><div className="font-medium">{o.title}</div><div className="text-[12px] text-muted">{o.company} · {o.location}</div></div> },
                { key: 'p', header: 'Package', hideOnMobile: true, render: (o) => o.salary_package },
                { key: 'd', header: 'Deadline', render: (o) => fmtDate(o.application_deadline) },
              ]} />
            </Panel>
            <Panel title="Career roles" padded={false}>
              <DataTable rows={x.details.roles} dense columns={[
                { key: 't', header: 'Role', render: (r) => r.title },
                { key: 's', header: 'Skills', align: 'right', render: (r) => r.required_skills_count },
                { key: 'c', header: 'Experience', hideOnMobile: true, render: (r) => r.min_experience_level || '—' },
                { key: 'd', header: 'Demand', hideOnMobile: true, render: (r) => r.category },
              ]} />
            </Panel>
          </div>
        </>
      )}</Async>
    </div>
  );
}

export function PlacementReadinessPage() {
  const roles = useApi<CareerRole[]>('/placement/roles');
  const [role, setRole] = useState('');
  const [search, setSearchValue] = useState('');
  const [skip, setSkip] = useState(0);
  const limit = 25;
  const setSearch = (v: string) => { setSearchValue(v); setSkip(0); };
  const students = useApi<StudentProfile[]>('/students/', { search, skip, limit });
  const count = useApi<{ total: number }>('/students/count', { search });
  const [selected, setSelected] = useState<StudentProfile | null>(null);
  const rows = students.data || [];
  return (
    <div>
      <PageHeader title="Student readiness" lede="Readiness compares a student’s skills with a role’s requirements. It is an internal indicator — not a prediction of placement or an employer certification." />
      <Panel padded={false}>
        <Toolbar>
          <SearchInput value={search} onChange={setSearch} placeholder="Search students" className="w-full sm:w-64" />
          <Select value={role} onChange={(e) => setRole(e.target.value)} className="w-56" aria-label="Role"><option value="">Each student’s target role</option>{roles.data?.map((r) => <option key={r.code} value={r.code}>{r.title}</option>)}</Select>
        </Toolbar>
        <Async state={students}>{() => (<>
          <DataTable rows={rows} empty={<EmptyState title="No students match" />} onRowClick={(s) => setSelected(s)} columns={[
            { key: 'n', header: 'Student', sort: (s) => s.full_name, render: (s) => <div><div className="font-medium">{cleanName(s.full_name)}</div><div className="text-[12px] text-muted">{s.usn} · {s.department_code}</div></div> },
            { key: 'c', header: 'CGPA', align: 'right', sort: (s) => s.cgpa, render: (s) => num(s.cgpa, 2) },
            { key: 'a', header: 'Attendance', align: 'right', sort: (s) => s.attendance_percentage, render: (s) => pct(s.attendance_percentage) },
            { key: 'p', header: 'Eligibility', render: (s) => <StatusBadge status={s.placement_status === 'Placed' ? 'placed' : s.placement_status === 'Eligible' ? 'ready' : 'pending'} label={s.placement_status} /> },
          ]} />
          <Pagination total={count.data?.total ?? skip + rows.length} skip={skip} limit={limit} onChange={setSkip} />
        </>)}</Async>
      </Panel>
      {selected && <ReadinessDrawer student={selected} role={role} onClose={() => setSelected(null)} />}
    </div>
  );
}

function ReadinessDrawer({ student, role, onClose }: { student: StudentProfile; role: string; onClose: () => void }) {
  const r = useApi<PlacementReadiness>(`/placement/readiness/${student.id}`, role ? { role } : undefined);
  return (
    <Drawer open onClose={onClose} title={cleanName(student.full_name)} subtitle={`${student.usn} · CGPA ${num(student.cgpa, 2)}`}>
      <Async state={r}>{(x) => (
        <div className="space-y-5">
          <StatStrip><Stat label={`Readiness · ${x.target_role?.title}`} value={pct(x.readiness_score)} note={titleCase(x.readiness_tier)} /><Stat label="Matched" value={`${x.skills_matched_count}/${x.total_role_skills_count}`} /><Stat label="Core skills met" value={x.mandatory_skills_met ? 'Yes' : 'No'} /></StatStrip>
          <DataTable rows={x.skill_gaps || []} rowKey={(g) => g.skill_name} dense columns={[
            { key: 'n', header: 'Skill', render: (g) => g.skill_name }, { key: 'r', header: 'Needed', render: (g) => g.required_proficiency },
            { key: 's', header: 'Has', render: (g) => g.student_proficiency || '—' },
            { key: 'v', header: 'Status', render: (g) => <span className={g.status === 'MATCHED' ? 'text-ok' : 'text-bronze'}>{titleCase(g.status)}</span> },
          ]} />
          <p className="text-[12px] text-faint">{x.disclaimer}</p>
        </div>
      )}</Async>
    </Drawer>
  );
}

export function OpportunitiesPage() {
  const { me } = useAuth();
  const toast = useToast();
  const opps = useApi<Opportunity[]>('/placement/opportunities');
  const roles = useApi<CareerRole[]>('/placement/roles');
  const depts = useApi<DepartmentSummary[]>('/tenant/departments');
  const [open, setOpen] = useState(false);
  const blank = { company_name: '', title: '', opportunity_type: 'JOB', role_id: '', location: '', work_mode: 'ONSITE', ctc_stipend: '', min_cgpa: '6.5', max_backlogs: '0', min_attendance: '75', application_deadline: '', open_positions: '1', description: '', eligible_departments: [] as string[] };
  const [f, setF] = useState(blank);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    try {
      await api.post('/placement/opportunities', { ...f, role_id: f.role_id ? Number(f.role_id) : null, min_cgpa: Number(f.min_cgpa), max_backlogs: Number(f.max_backlogs), min_attendance: Number(f.min_attendance), open_positions: Number(f.open_positions), eligible_semesters: [5, 6, 7, 8], status: 'OPEN', requirements: [] });
      toast('Opportunity published'); setOpen(false); setF(blank); opps.reload();
    } catch (e) { toast(errorMessage(e), 'error'); } finally { setSaving(false); }
  };
  return (
    <div>
      <PageHeader title="Opportunities" lede="Placement drives and internships with clear eligibility. Students only see those they qualify for."
        actions={me?.role === 'placement_officer' && <Button variant="primary" icon={<Plus size={14} />} onClick={() => setOpen(true)}>New opportunity</Button>} />
      <Panel padded={false}>
        <Async state={opps}>{(list) => (
          <DataTable rows={list} empty={<EmptyState title="No opportunities yet" action={<Button onClick={() => setOpen(true)}>Add the first one</Button>} />} columns={[
            { key: 't', header: 'Opportunity', sort: (o) => o.company_name, render: (o) => <div><div className="font-medium">{o.title}</div><div className="text-[12px] text-muted">{o.company_name} · {o.location} · {titleCase(o.work_mode)}</div></div> },
            { key: 'ty', header: 'Type', hideOnMobile: true, render: (o) => titleCase(o.opportunity_type) },
            { key: 'e', header: 'Eligibility', hideOnMobile: true, render: (o) => <span className="text-[12.5px]">CGPA {o.min_cgpa}+ · att. {o.min_attendance}% · ≤{o.max_backlogs} backlogs</span> },
            { key: 'p', header: 'Package', hideOnMobile: true, render: (o) => o.ctc_stipend },
            { key: 'a', header: 'Applicants', align: 'right', render: (o) => o.application_count },
            { key: 'd', header: 'Deadline', sort: (o) => o.application_deadline, render: (o) => fmtDate(o.application_deadline) },
            { key: 's', header: 'Status', render: (o) => <StatusBadge status={o.status} /> },
          ]} />
        )}</Async>
      </Panel>
      <Dialog open={open} onClose={() => setOpen(false)} title="New opportunity" wide
        footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" loading={saving} disabled={!f.company_name || !f.title || !f.application_deadline} onClick={save}>Publish opportunity</Button></>}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Company" required><Input value={f.company_name} onChange={(e) => setF({ ...f, company_name: e.target.value })} /></Field>
          <Field label="Title" required><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Type"><Select value={f.opportunity_type} onChange={(e) => setF({ ...f, opportunity_type: e.target.value })}><option value="JOB">Full-time role</option><option value="INTERNSHIP">Internship</option></Select></Field>
          <Field label="Career role"><Select value={f.role_id} onChange={(e) => setF({ ...f, role_id: e.target.value })}><option value="">None</option>{roles.data?.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}</Select></Field>
          <Field label="Location"><Input value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} /></Field>
          <Field label="Work mode"><Select value={f.work_mode} onChange={(e) => setF({ ...f, work_mode: e.target.value })}><option value="ONSITE">On-site</option><option value="HYBRID">Hybrid</option><option value="REMOTE">Remote</option></Select></Field>
          <Field label="Package / stipend"><Input value={f.ctc_stipend} onChange={(e) => setF({ ...f, ctc_stipend: e.target.value })} placeholder="e.g. 8 LPA" /></Field>
          <Field label="Application deadline" required><Input type="date" value={f.application_deadline} onChange={(e) => setF({ ...f, application_deadline: e.target.value })} /></Field>
          <Field label="Minimum CGPA"><Input type="number" step="0.1" value={f.min_cgpa} onChange={(e) => setF({ ...f, min_cgpa: e.target.value })} /></Field>
          <Field label="Minimum attendance %"><Input type="number" value={f.min_attendance} onChange={(e) => setF({ ...f, min_attendance: e.target.value })} /></Field>
          <Field label="Maximum backlogs"><Input type="number" value={f.max_backlogs} onChange={(e) => setF({ ...f, max_backlogs: e.target.value })} /></Field>
          <Field label="Open positions"><Input type="number" value={f.open_positions} onChange={(e) => setF({ ...f, open_positions: e.target.value })} /></Field>
          <div className="sm:col-span-2"><span className="label mb-1.5 block">Eligible departments</span><div className="flex flex-wrap gap-1.5">
            {depts.data?.map((d) => { const on = f.eligible_departments.includes(d.code); return (
              <button key={d.code} type="button" aria-pressed={on} onClick={() => setF({ ...f, eligible_departments: on ? f.eligible_departments.filter((x) => x !== d.code) : [...f.eligible_departments, d.code] })}
                className={cx('rounded border px-2 py-1 text-[12.5px]', on ? 'border-forest bg-forest-soft text-forest' : 'border-line-strong text-muted')}>{d.code}</button>); })}
          </div></div>
          <Field label="Description" className="sm:col-span-2"><Textarea value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        </div>
      </Dialog>
    </div>
  );
}

const APP_STATUSES = ['APPLIED', 'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'OFFERED', 'PLACED', 'REJECTED', 'WITHDRAWN'];
export function ApplicationsPage() {
  const toast = useToast();
  const [status, setStatusValue] = useState('');
  const [skip, setSkip] = useState(0);
  const limit = 25;
  const setStatus = (s: string) => { setStatusValue(s); setSkip(0); };
  const apps = useApi<Application[]>('/placement/applications', { status, skip, limit });
  const count = useApi<{ total: number }>('/placement/applications/count', { status });
  const update = async (a: Application, s: string) => {
    try { await api.put(`/placement/applications/${a.id}/status`, { status: s }); toast(`Moved to ${titleCase(s).toLowerCase()}`); apps.reload(); count.reload(); } catch (e) { toast(errorMessage(e), 'error'); }
  };
  return (
    <div>
      <PageHeader title="Applications" lede="Track each application from submission to outcome. Students see status changes in their workspace." />
      <Panel padded={false}>
        <Toolbar><Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-52" aria-label="Status"><option value="">All statuses</option>{APP_STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}</Select></Toolbar>
        <Async state={apps}>{(list) => (<>
          <DataTable rows={list} empty={<EmptyState title="No applications match" />} columns={[
            { key: 's', header: 'Student', render: (a) => <div><div className="font-medium">{cleanName(a.student_name)}</div><div className="text-[12px] text-muted">{a.student_srn}</div></div> },
            { key: 'o', header: 'Opportunity', render: (a) => <div><div>{a.opportunity_title}</div><div className="text-[12px] text-muted">{a.company_name}</div></div> },
            { key: 'r', header: 'Readiness at apply', align: 'right', hideOnMobile: true, render: (a) => pct(a.readiness_score_at_application) },
            { key: 'd', header: 'Applied', hideOnMobile: true, render: (a) => fmtDate(a.applied_at) },
            { key: 'st', header: 'Status', render: (a) => (
              <Select value={a.status} onChange={(e) => update(a, e.target.value)} className="h-8 w-48" aria-label="Application status">{APP_STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}</Select>) },
          ]} />
          <Pagination total={count.data?.total ?? skip + list.length} skip={skip} limit={limit} onChange={setSkip} />
        </>)}</Async>
      </Panel>
    </div>
  );
}

export function CareerRolesPage() {
  const roles = useApi<CareerRole[]>('/placement/roles');
  return (
    <div>
      <PageHeader title="Career roles" lede="The skills each role requires. Readiness scores are calculated against these definitions, so keep them current with recruiters’ expectations." />
      <Async state={roles}>{(list) => (
        <div className="grid gap-4 md:grid-cols-2">
          {list.map((r) => (
            <Panel key={r.id} title={r.title} description={`${r.min_experience_level} · ${r.average_salary_range} · demand ${r.industry_demand?.toLowerCase()}`}>
              <p className="mb-3 text-[13px] text-muted">{r.description}</p>
              <div className="flex flex-wrap gap-1.5">{r.skills?.map((s) => <Badge key={s.id} tone={s.is_mandatory ? 'forest' : 'neutral'}>{s.skill_name} · {s.min_proficiency}</Badge>)}</div>
            </Panel>
          ))}
        </div>
      )}</Async>
    </div>
  );
}
