/**
 * Career readiness (student). Three steps, all backed by `/career/*`:
 * 1. choose up to three career paths suggested for your department;
 * 2. tick the skills that path needs and say how good you are;
 * 3. see readiness, an AI coach that reads the live job market, and real job listings matched to your skills.
 * Campus drives from the placement office stay in their own tab.
 */
import { ReactNode, useEffect, useMemo, useState } from 'react';
import { ArrowRight, BadgeCheck, Briefcase, Check, ExternalLink, MapPin, RefreshCw, Sparkles, Star, Target, TrendingUp } from 'lucide-react';
import { api, errorMessage } from '../lib/api';
import { useApi } from '../lib/useApi';
import { relTime } from '../lib/format';
import { PageHeader } from '../components/shell';
import { Async, Badge, Button, cx, EmptyState, Input, Panel, Tabs, useToast } from '../components/ui';
import { CareerRoadmap } from '../components/career-roadmap';
import { CampusDrives } from './student';

interface RoleOption { id: number; code: string; title: string; description?: string | null; salary?: string | null; demand?: string | null; skills: number; suggested: boolean; selected: boolean; rank: number | null }
interface Options { department: string | null; has_department_paths: boolean; roles: RoleOption[]; selected: string[] }
interface SkillRow { skill_id: number; name: string; category?: string; required: string; core: boolean; level: string | null; verified: boolean; meets: boolean }
interface Job { id: string; title: string; company: string; location: string; salary?: string | null; posted?: string | null; url: string; source: string; matched: string[]; missing: string[]; match: number | null; title_fit: boolean }
interface Jobs { role: string; source: string; total: number; cached: boolean; jobs: Job[]; market: { skill: string; jobs: number; share: number; you_have: boolean }[] }
interface Coach { external_provider?: string | null; role: string; readiness: number; summary: string; kind: 'ai' | 'template'; learn_next: { skill: string; share: number; unlocks: number; why: string }[]; strengths: string[]; jobs_found: number; source: string }

const LEVELS = ['Beginner', 'Intermediate', 'Advanced', 'Expert'];

/* ------------------------------------------------------------------ step 1: choose paths */
function ChoosePaths({ opts, onSaved, onCancel }: { opts: Options; onSaved: () => void; onCancel?: () => void }) {
  const toast = useToast();
  const [picked, setPicked] = useState<number[]>(opts.roles.filter((r) => r.selected).sort((a, b) => (a.rank ?? 9) - (b.rank ?? 9)).map((r) => r.id));
  const [showAll, setShowAll] = useState(!opts.has_department_paths);
  const [busy, setBusy] = useState(false);
  const list = opts.roles.filter((r) => showAll || r.suggested || picked.includes(r.id));
  const toggle = (id: number) => setPicked((p) => p.includes(id) ? p.filter((x) => x !== id) : p.length >= 3 ? p : [...p, id]);
  const save = async () => {
    setBusy(true);
    try { await api.put('/career/goals', { role_ids: picked }); toast('Career paths saved'); onSaved(); }
    catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(false); }
  };
  return (
    <section className="rounded-xl border border-line bg-surface shadow-card">
      <header className="border-b border-line px-6 py-4">
        <p className="text-[12px] font-semibold uppercase tracking-wide text-forest">Step 1 of 2</p>
        <h2 className="mt-0.5 text-[17px] font-semibold text-ink">Which careers interest you?</h2>
        <p className="mt-0.5 text-[13px] text-muted">{opts.has_department_paths ? `Suggested for ${opts.department}. ` : ''}Pick up to three. Your first choice is your main goal; tap ★ to change it.</p>
      </header>
      <div className="grid gap-3 p-5 sm:grid-cols-2 lg:grid-cols-3">
        {list.map((r) => {
          const i = picked.indexOf(r.id);
          const on = i >= 0;
          return (
            <button key={r.id} type="button" onClick={() => toggle(r.id)} aria-pressed={on}
              className={cx('relative flex flex-col rounded-xl border p-4 text-left transition hover:-translate-y-0.5 hover:shadow-lift', on ? 'border-forest bg-forest-soft/50 shadow-card' : 'border-line bg-surface')}>
              <span className="flex items-start justify-between gap-2">
                <span className="text-[14.5px] font-semibold text-ink">{r.title}</span>
                <span className={cx('flex h-6 w-6 shrink-0 items-center justify-center rounded-full border', on ? 'border-forest bg-forest text-on-forest' : 'border-line-strong')}>{on && <Check size={13} strokeWidth={3} />}</span>
              </span>
              {r.description && <span className="mt-1 line-clamp-2 text-[12.5px] text-muted">{r.description}</span>}
              <span className="mt-3 flex flex-wrap gap-1.5 text-[11.5px]">
                {r.salary && <span className="rounded-full bg-sunken px-2 py-0.5 text-muted">{r.salary}</span>}
                {r.demand && <span className={cx('rounded-full px-2 py-0.5 font-medium', r.demand === 'Critical' ? 'bg-bronze-soft text-bronze' : 'bg-info-soft text-info')}>{r.demand} demand</span>}
                <span className="rounded-full bg-sunken px-2 py-0.5 text-muted">{r.skills} skills</span>
                {r.suggested && <span className="rounded-full bg-forest-soft px-2 py-0.5 font-medium text-forest">Fits your department</span>}
              </span>
              {on && (
                <span role="button" tabIndex={0} title="Make this my main goal"
                  onClick={(e) => { e.stopPropagation(); setPicked((p) => [r.id, ...p.filter((x) => x !== r.id)]); }}
                  className={cx('absolute bottom-3 right-3 rounded p-1', i === 0 ? 'text-bronze' : 'text-faint hover:text-bronze')}>
                  <Star size={15} className={i === 0 ? 'fill-current' : ''} />
                </span>
              )}
            </button>
          );
        })}
      </div>
      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-line bg-sunken/40 px-6 py-3.5">
        {opts.has_department_paths ? <button type="button" className="text-[12.5px] font-medium text-forest hover:underline" onClick={() => setShowAll((s) => !s)}>{showAll ? 'Show only careers for my department' : 'Show all careers'}</button> : <span />}
        <span className="flex gap-2">
          {onCancel && <Button onClick={onCancel}>Cancel</Button>}
          <Button variant="primary" disabled={!picked.length} loading={busy} onClick={save} icon={<ArrowRight size={14} />}>Save {picked.length ? `${picked.length} path${picked.length > 1 ? 's' : ''}` : ''}</Button>
        </span>
      </footer>
    </section>
  );
}

/* ------------------------------------------------------------------ readiness ring */
function Ring({ value }: { value: number }) {
  const r = 42, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, value));
  return (
    <svg viewBox="0 0 100 100" className="h-28 w-28 -rotate-90" aria-label={`${v}% ready`}>
      <circle cx="50" cy="50" r={r} fill="none" stroke="rgb(var(--sunken))" strokeWidth="10" />
      <circle cx="50" cy="50" r={r} fill="none" stroke={v >= 70 ? 'rgb(var(--forest))' : v >= 40 ? 'rgb(var(--bronze))' : 'rgb(var(--danger))'} strokeWidth="10"
        strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - v / 100)} style={{ transition: 'stroke-dashoffset 600ms ease' }} />
    </svg>
  );
}

/* ------------------------------------------------------------------ step 2: skills */
function SkillsEditor({ roleId, onSaved }: { roleId: number; onSaved: () => void }) {
  const toast = useToast();
  const data = useApi<{ role: { title: string }; skills: SkillRow[] }>('/career/skills', { role_id: roleId });
  const [levels, setLevels] = useState<Record<number, string | null>>({});
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data.data) setLevels(Object.fromEntries(data.data.skills.map((s) => [s.skill_id, s.level]))); }, [data.data]);
  const [preview, setPreview] = useState<{ skill_id: number; name: string }[] | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const review = async (file: File) => {
    setPreview(null);
    setReviewing(true);
    const form = new FormData();
    form.append('file', file);
    try {
      const result = await api.post<{ skills: { skill_id: number; name: string }[] }>('/career/resume/preview', form);
      setPreview(result.skills);
    } catch (e) { toast(errorMessage(e), 'error'); } finally { setReviewing(false); }
  };
  const dirty = data.data?.skills.some((s) => (levels[s.skill_id] ?? null) !== s.level) ?? false;
  const save = async () => {
    setBusy(true);
    try {
      await api.put('/career/skills', { items: data.data!.skills.filter((s) => !s.verified).map((s) => ({ skill_id: s.skill_id, level: levels[s.skill_id] ?? null })) });
      toast('Skills saved. Readiness and job matches updated'); await data.reload(); onSaved();
    } catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(false); }
  };
  return (
    <Panel title={`Skills for ${data.data?.role.title ?? '…'}`} description="Tick what you know and how well. Faculty-verified skills count fully; self-reported ones count half until verified." padded={false}
      actions={<Button variant="primary" size="sm" disabled={!dirty} loading={busy} onClick={save}>Save skills</Button>}>
      <div className="space-y-2 px-5 py-3 text-sm">
        <label className="block">Preview resume skills (PDF or DOCX)
          <input className="block" type="file" accept=".pdf,.docx" disabled={reviewing}
            onChange={(event) => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = '';
              if (file) void review(file);
            }} />
        </label>
        {reviewing && <p role="status">Reading resume…</p>}
        {preview && <p role="status">{preview.length ? `Skill mentions: ${preview.map((skill) => skill.name).join(', ')}. Review the matches and set your own levels below for skills in this role.` : 'No catalogue skills matched.'} The preview does not save skills.</p>}
      </div>
      <Async state={data}>{(d) => (
        <ul className="divide-y divide-line">{d.skills.map((s) => {
          const lv = levels[s.skill_id] ?? null;
          return (
            <li key={s.skill_id} className="flex flex-wrap items-center gap-3 px-5 py-3">
              <span className="min-w-[10rem] flex-1">
                <span className="flex items-center gap-1.5 text-[13.5px] font-semibold text-ink">{s.name}{s.core && <Badge tone="forest">core</Badge>}{s.verified && <span title="Verified by faculty" className="text-ok"><BadgeCheck size={15} /></span>}</span>
                <span className="text-[12px] text-muted">Needs {s.required}</span>
              </span>
              <span className={cx('inline-flex overflow-hidden rounded-lg border border-line', s.verified && 'opacity-60')} role="radiogroup" aria-label={`${s.name} level`}>
                {[null, ...LEVELS].map((l) => (
                  <button key={l ?? 'none'} type="button" role="radio" aria-checked={lv === l} disabled={s.verified}
                    onClick={() => setLevels((m) => ({ ...m, [s.skill_id]: l }))}
                    className={cx('px-2.5 py-1.5 text-[12px] font-medium transition-colors', lv === l ? 'bg-forest text-on-forest' : 'bg-surface text-muted hover:bg-sunken')}>
                    {l ?? 'None'}
                  </button>
                ))}
              </span>
            </li>
          );
        })}</ul>
      )}</Async>
    </Panel>
  );
}

/* ------------------------------------------------------------------ AI coach + live jobs */
function CoachCard({ coach, roleId, where }: { coach: Coach; roleId: number; where: string }) {
  const [summary, setSummary] = useState<Coach>();
  const [sending, setSending] = useState(false);
  const [failure, setFailure] = useState<string>();
  async function approve(origin: string) {
    setSending(true);
    setFailure(undefined);
    try {
      setSummary(await api.post<Coach>('/career/coach', { role_id: roleId, where: where || undefined, approve_external: true, provider_origin: origin }));
    } catch (error) {
      setFailure(errorMessage(error, 'Could not generate the optional summary.'));
    } finally {
      setSending(false);
    }
  }
  return (
    <section className="relative overflow-hidden rounded-xl border border-violet/20 bg-surface p-5 shadow-card">
      <span aria-hidden className="pointer-events-none absolute -right-12 -top-12 h-40 w-40 rounded-full" style={{ background: 'radial-gradient(circle, rgb(var(--violet) / 0.15), transparent 70%)' }} />
      <div className="relative flex flex-col gap-5 sm:flex-row sm:items-center">
        <div className="relative flex shrink-0 items-center justify-center">
          <Ring value={coach.readiness} />
          <span className="absolute text-center"><span className="block text-[24px] font-bold text-ink tnum">{coach.readiness}%</span><span className="text-[11px] text-muted">ready</span></span>
        </div>
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-wide text-violet"><Sparkles size={13} />Career coach</p>
          <p className="mt-1 text-[14px] leading-relaxed text-ink">{(summary ?? coach).summary}</p>
          {!!coach.learn_next.length && (
            <div className="mt-3 flex flex-wrap gap-2">
              {coach.learn_next.map((l, i) => (
                <span key={l.skill} title={l.why} className={cx('inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[12.5px] font-medium', i === 0 ? 'bg-bronze text-white' : 'bg-bronze-soft text-bronze')}>
                  <TrendingUp size={13} />Learn {l.skill} · in {l.share}% of jobs{l.unlocks ? ` · unlocks ${l.unlocks}` : ''}
                </span>
              ))}
            </div>
          )}
          <p className="mt-2 text-[11.5px] text-faint">Based on {coach.jobs_found} live listings from {coach.source}{summary?.kind === 'ai' ? ' · written by the configured AI provider' : ' · local summary'}.</p>
          {coach.external_provider && <div className="mt-3 space-y-2 text-[12px] text-muted">
            <p>Generate an optional summary by sending your selected role, saved skill names for that role, readiness score and job-market learning suggestions to {coach.external_provider}. Your resume and account identifiers stay in Instella. This choice applies to one request.</p>
            <Button size="sm" disabled={sending} onClick={() => { void approve(coach.external_provider!); }}>
              {sending ? 'Generating…' : 'Allow sharing and generate once'}
            </Button>
            {failure && <p role="alert">{failure}</p>}
            {summary?.kind === 'template' && <p role="status">The external summary is unavailable. Showing the local summary.</p>}
          </div>}
        </div>
      </div>
    </section>
  );
}

function LiveJobs({ roleId, where, setWhere, refreshKey, onRoadmap }: { roleId: number; where: string; setWhere: (v: string) => void; refreshKey: number; onRoadmap: (id: string) => void }) {
  const [draft, setDraft] = useState(where);
  const jobs = useApi<Jobs>('/career/jobs', { role_id: roleId, where: where || undefined, r: refreshKey });
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[1.6fr_1fr]">
      <Panel padded={false} title={<span className="flex items-center gap-2">Live jobs <span className="flex items-center gap-1 rounded-full bg-ok-soft px-2 py-0.5 text-[11px] font-semibold text-ok"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-ok" />Live</span></span>}
        description={jobs.data ? `${jobs.data.total} real listings for ${jobs.data.role}, from ${jobs.data.source}. Sorted by how well they match your skills.` : 'Fetching real listings…'}
        actions={<form onSubmit={(e) => { e.preventDefault(); setWhere(draft.trim()); }} className="flex gap-1.5"><Input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="City (e.g. Bengaluru)" className="h-8 w-40 text-[12.5px]" aria-label="Location" /><Button size="sm" type="submit" icon={<MapPin size={13} />}>Go</Button></form>}>
        <Async state={jobs}>{(d) => d.jobs.length ? (
          <ul className="divide-y divide-line">{d.jobs.map((j) => (
            <li key={j.id} className="px-5 py-4 transition-colors hover:bg-sunken/40">
              <div className="flex items-start gap-3">
                <span className={cx('flex h-11 w-11 shrink-0 flex-col items-center justify-center rounded-xl text-[13px] font-bold tnum', j.match === null ? 'bg-sunken text-faint' : j.match >= 75 ? 'bg-ok-soft text-ok' : j.match >= 40 ? 'bg-bronze-soft text-bronze' : 'bg-danger-soft text-danger')}>
                  {j.match === null ? '—' : `${j.match}%`}<span className="text-[8.5px] font-medium uppercase">match</span>
                </span>
                <div className="min-w-0 flex-1">
                  <a href={j.url} target="_blank" rel="noreferrer noopener" className="text-[14px] font-semibold text-ink hover:text-forest">{j.title}</a>
                  <div className="text-[12.5px] text-muted">{j.company} · {j.location}{j.salary ? ` · ${j.salary}` : ''}{j.posted ? ` · ${relTime(j.posted)}` : ''}</div>
                  <Button size="sm" variant="quiet" onClick={() => onRoadmap(j.id)}>View job roadmap</Button>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {j.matched.map((s) => <span key={s} className="inline-flex items-center gap-1 rounded-full bg-ok-soft px-2 py-0.5 text-[11.5px] font-medium text-ok"><Check size={11} />{s}</span>)}
                    {j.missing.map((s) => <span key={s} className="rounded-full bg-bronze-soft px-2 py-0.5 text-[11.5px] font-medium text-bronze">+ learn {s}</span>)}
                  </div>
                </div>
                <a href={j.url} target="_blank" rel="noreferrer noopener" className="hidden shrink-0 sm:block"><Button size="sm" icon={<ExternalLink size={13} />}>View &amp; apply</Button></a>
              </div>
            </li>
          ))}</ul>
        ) : <div className="px-5"><EmptyState title="No live listings found">Try another city, or check back later. Job sources update through the day.</EmptyState></div>}</Async>
        {jobs.data && <p className="border-t border-line px-5 py-2.5 text-[11.5px] text-faint">Listings belong to {jobs.data.source} and open on their site. Instella doesn't copy job ads; it reads each one to show which of your skills it asks for.</p>}
      </Panel>
      <Panel title="What employers ask for" description="Share of these live listings that mention each skill">
        <Async state={jobs}>{(d) => (
          <ul className="space-y-2.5">{d.market.map((m) => (
            <li key={m.skill}>
              <div className="mb-1 flex justify-between text-[12.5px]"><span className={cx('font-medium', m.you_have ? 'text-ink' : 'text-bronze')}>{m.skill}{m.you_have ? ' ✓' : ''}</span><span className="tnum text-muted">{m.share}%</span></div>
              <div className="h-2 overflow-hidden rounded-full bg-sunken"><div className={cx('h-full rounded-full', m.you_have ? 'bg-forest' : 'bg-bronze')} style={{ width: `${Math.max(3, m.share)}%` }} /></div>
            </li>
          ))}</ul>
        )}</Async>
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ page */
export function CareerPage() {
  const opts = useApi<Options>('/career/options');
  const [editing, setEditing] = useState(false);
  const [active, setActive] = useState<number | null>(null);
  const [tab, setTab] = useState<'jobs' | 'skills' | 'campus' | 'roadmap'>('jobs');
  const [jobId, setJobId] = useState<string>();
  const [where, setWhere] = useState('');
  const [refresh, setRefresh] = useState(0);
  const chosen = useMemo(() => (opts.data?.roles || []).filter((r) => r.selected).sort((a, b) => (a.rank ?? 9) - (b.rank ?? 9)), [opts.data]);
  const roleId = active ?? chosen[0]?.id ?? null;
  const coach = useApi<Coach>(roleId ? '/career/coach' : null, { role_id: roleId ?? undefined, where: where || undefined, r: refresh });
  const needsSetup = !!opts.data && !chosen.length;

  const header: ReactNode = (
    <PageHeader title="Career readiness" lede="Pick the careers you want, tell us your skills, and see real jobs that match, with an AI coach telling you what to learn next."
      actions={chosen.length && !editing ? <Button icon={<Target size={14} />} onClick={() => setEditing(true)}>Change career paths</Button> : undefined} />
  );
  if (opts.error) return <div>{header}<Panel><EmptyState title="Career readiness isn't available">{opts.error}</EmptyState></Panel></div>;
  if (!opts.data) return <div>{header}<Panel><div className="space-y-2">{[0, 1, 2].map((i) => <div key={i} className="skeleton h-10" />)}</div></Panel></div>;
  if (needsSetup || editing) {
    return <div>{header}<ChoosePaths opts={opts.data} onCancel={editing ? () => setEditing(false) : undefined}
      onSaved={async () => { setEditing(false); setActive(null); setJobId(undefined); await opts.reload(); setTab('skills'); }} /></div>;
  }

  return (
    <div>
      {header}
      <div className="mb-5 flex flex-wrap items-center gap-2">
        {chosen.map((r, i) => (
          <button key={r.id} type="button" onClick={() => { setActive(r.id); setJobId(undefined); }}
            className={cx('inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-[13px] font-medium transition-colors', r.id === roleId ? 'border-forest bg-forest text-on-forest' : 'border-line bg-surface text-muted hover:border-forest/40 hover:text-ink')}>
            {i === 0 && <Star size={12} className="fill-current" />}{r.title}
          </button>
        ))}
        <Button size="sm" variant="quiet" icon={<RefreshCw size={13} />} onClick={() => setRefresh((x) => x + 1)}>Refresh</Button>
      </div>

      <div className="mb-6">
        <Async state={coach}>{(c) => roleId && <CoachCard key={JSON.stringify([roleId, where, refresh])} coach={c} roleId={roleId} where={where} />}</Async>
      </div>

      <Tabs value={tab} onChange={setTab} className="mb-5" tabs={[
        { id: 'jobs', label: <span className="inline-flex items-center gap-1.5"><Briefcase size={14} />Live jobs</span> },
        { id: 'skills', label: <span className="inline-flex items-center gap-1.5"><Check size={14} />My skills</span> },
        { id: 'roadmap', label: 'Roadmap' },
        { id: 'campus', label: <span className="inline-flex items-center gap-1.5"><Target size={14} />Campus drives</span> },
      ]} />
      {roleId && tab === 'jobs' && <LiveJobs key={JSON.stringify([roleId, where, refresh])} roleId={roleId} where={where} setWhere={(value) => { setWhere(value); setJobId(undefined); }} refreshKey={refresh} onRoadmap={(id) => { setJobId(id); setTab('roadmap'); }} />}
      {roleId && tab === 'skills' && <SkillsEditor roleId={roleId} onSaved={() => setRefresh((x) => x + 1)} />}
      {roleId && tab === 'roadmap' && <CareerRoadmap key={JSON.stringify([roleId, jobId, where, refresh])}
        roleId={roleId} jobId={jobId} where={where} onRole={() => setJobId(undefined)} onJobs={() => setTab('jobs')} />}
      {tab === 'campus' && <CampusDrives />}
    </div>
  );
}
