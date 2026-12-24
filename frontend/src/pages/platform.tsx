import { ReactNode, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowRight, Building2, CalendarDays, Check, Circle, Handshake, Inbox, Lightbulb, PartyPopper, Plus, Rocket, ShieldCheck, Trash2, X } from 'lucide-react';
import { api, errorMessage } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useApi } from '../lib/useApi';
import { fmtDate, MODULES, relTime, titleCase } from '../lib/format';
import { PageHeader, SectionTabs } from '../components/shell';
import type { EnquiryDetail, UniversityDetail, OutboxMessage, Enquiry, EnquiryList, OnboardingItem, Outbox, PlatformEmployee, PlatformOverview, UniversitySummary } from '../types/api';
import { DeleteUniversityDialog } from './onboarding';
import { InviteLinkDialog, inviteFrom, type InviteLinkInfo } from '../components/invite';

const isEnquiry = (v: unknown): v is EnquiryDetail => !!v && typeof v === 'object' && 'reference' in v && 'id' in v;
const isUniversity = (v: unknown): v is UniversityDetail => !!v && typeof v === 'object' && 'slug' in v && 'id' in v;
import {
  Async, Badge, Button, Checkbox, ConfirmDialog, cx, DataTable, Dialog, EmptyState, Field, Input, KeyValues, Notice, Panel,
  SearchInput, Select, Stat, StatusBadge, Tabs, Textarea, Timeline, Toolbar, useToast,
} from '../components/ui';

const STAGES: [string, string][] = [
  ['new', 'New'], ['under_review', 'Under review'], ['contacted', 'Contacted'], ['meeting_scheduled', 'Meeting scheduled'],
  ['requirements_gathering', 'Requirements'], ['proposal_agreement', 'Proposal / agreement'], ['approved', 'Approved'],
  ['onboarding', 'Onboarding'], ['active', 'Active'], ['rejected', 'Rejected'], ['closed', 'Closed'],
];
const stageLabel = (s?: string | null) => STAGES.find(([k]) => k === s)?.[1] || titleCase(s);

/* ------------------------------------------------------------------ overview */
const NEXT_LABEL: Record<string, string> = {
  agreement: 'Plan & agreement', workspace: 'Create workspace', admin: 'Invite admin', live: 'Go live', done: 'Live',
};

const greeting = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'; };

type CardTone = 'amber' | 'blue' | 'violet' | 'green';
const CARD_TONE: Record<CardTone, string> = {
  amber: 'bg-bronze-soft text-bronze', blue: 'bg-info-soft text-info', violet: 'bg-violet-soft text-violet', green: 'bg-forest-soft text-forest',
};
function ActionCard({ to, icon, value, label, hint, tone }: { to: string; icon: ReactNode; value: number; label: string; hint: string; tone: CardTone }) {
  return (
    <Link to={to} className="group flex flex-col rounded-xl border border-line bg-surface p-4 shadow-card transition hover:-translate-y-0.5 hover:border-forest/40 hover:shadow-lift">
      <div className="flex items-center justify-between">
        <span className={cx('flex h-9 w-9 items-center justify-center rounded-lg', CARD_TONE[tone])}>{icon}</span>
        <ArrowRight size={16} className="text-faint transition group-hover:translate-x-0.5 group-hover:text-forest" />
      </div>
      <div className={cx('mt-3 text-[30px] font-semibold leading-none tnum', value ? 'text-ink' : 'text-faint')}>{value}</div>
      <div className="mt-2 text-[13.5px] font-semibold text-ink">{label}</div>
      <div className="text-[12.5px] text-muted">{hint}</div>
    </Link>
  );
}

const GUIDE_KEY = 'acedra.platform.guide.hidden';
function HowItWorks() {
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(GUIDE_KEY) === '1'; } catch { return false; } });
  if (hidden) return (
    <button type="button" onClick={() => { setHidden(false); try { localStorage.removeItem(GUIDE_KEY); } catch { /* storage unavailable */ } }}
      className="mb-6 inline-flex items-center gap-1.5 text-[12.5px] font-medium text-forest hover:underline"><Lightbulb size={14} />How does onboarding work?</button>
  );
  const steps: [ReactNode, string, string, string][] = [
    [<Inbox size={16} />, 'Add the university', 'From a website enquiry, or start one yourself.', '/platform/onboarding/new'],
    [<Handshake size={16} />, 'Approve their plan', 'Tick the features in their agreement.', '/platform/onboarding'],
    [<Building2 size={16} />, 'Create & invite', 'Set up their workspace and invite their admin.', '/platform/onboarding'],
    [<Rocket size={16} />, 'Go live', 'Switch it on: their people can now sign in.', '/platform/onboarding'],
  ];
  return (
    <section className="mb-6 rounded-xl border border-forest/20 bg-forest-soft/50 p-4">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="flex items-center gap-1.5 text-[13px] font-semibold text-forest"><Lightbulb size={15} />How a university joins Instella</h2>
        <button type="button" aria-label="Hide this guide" onClick={() => { setHidden(true); try { localStorage.setItem(GUIDE_KEY, '1'); } catch { /* storage unavailable */ } }}
          className="rounded p-1 text-muted hover:bg-surface hover:text-ink"><X size={14} /></button>
      </div>
      <ol className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {steps.map(([icon, title, body, to], i) => (
          <li key={title}>
            <Link to={to} className="flex h-full gap-3 rounded-lg bg-surface p-3 shadow-card transition hover:shadow-lift">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-forest text-[12px] font-semibold text-on-forest">{i + 1}</span>
              <span className="min-w-0"><span className="flex items-center gap-1.5 text-[13px] font-semibold text-ink">{icon}{title}</span>
                <span className="mt-0.5 block text-[12px] leading-snug text-muted">{body}</span></span>
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function PlatformOverview() {
  const { me } = useAuth();
  const d = useApi<PlatformOverview>('/platform/overview');
  const unis = useApi<UniversitySummary[]>('/platform/universities');
  const onboarding = useApi<OnboardingItem[]>('/platform/onboarding');
  const firstName = me?.full_name.replace(/\s*\[.*\]/, '').split(' ')[0];
  const inFlight = onboarding.data || [];
  const readyToLaunch = inFlight.filter((i) => i.current === 'live').length;
  return (
    <div>
      <section className="relative mb-6 overflow-hidden rounded-2xl p-6 text-white shadow-lift sm:p-8" style={{ background: 'linear-gradient(120deg, #0F5A54 0%, #127A71 55%, #1B8C80 100%)' }}>
        <span aria-hidden className="pointer-events-none absolute -right-10 -top-16 h-56 w-56 rounded-full" style={{ background: 'radial-gradient(circle, rgba(240,138,112,0.55), rgba(240,138,112,0) 70%)' }} />
        <span aria-hidden className="pointer-events-none absolute -bottom-20 right-40 h-48 w-48 rounded-full" style={{ background: 'radial-gradient(circle, rgba(255,233,160,0.28), rgba(255,233,160,0) 70%)' }} />
        <div className="relative flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-[12.5px] font-medium uppercase tracking-[0.12em] text-white/70">{new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}</p>
            <h1 className="mt-1 text-[28px] font-semibold leading-tight text-white">{greeting()}, {firstName}</h1>
            <p className="mt-1.5 max-w-xl text-[14px] text-white/80">
              {inFlight.length ? `${inFlight.length} universit${inFlight.length === 1 ? 'y is' : 'ies are'} in onboarding${readyToLaunch ? `, and ${readyToLaunch} ${readyToLaunch === 1 ? 'is' : 'are'} ready to go live` : ''}.` : 'Every university is live. Time to bring in the next one.'}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link to="/platform/calendar"><Button className="border-white/30 bg-white/10 text-white hover:bg-white/20" icon={<CalendarDays size={15} />}>Calendar</Button></Link>
            <Link to="/platform/onboarding/new"><Button className="bg-[#F08A70] text-white hover:bg-[#E77A5F]" icon={<Plus size={15} />}>Onboard a university</Button></Link>
          </div>
        </div>
      </section>
      <HowItWorks />
      <Async state={d} rows={4}>{(x) => (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <ActionCard to="/platform/onboarding" tone="amber" icon={<Rocket size={18} />} value={inFlight.length}
              label="In onboarding" hint="Universities you're setting up" />
            <ActionCard to="/platform/enquiries?status=new" tone="blue" icon={<Inbox size={18} />} value={x.enquiries_by_status?.new || 0}
              label="New website enquiries" hint="Waiting for a first reply" />
            <ActionCard to="/platform/onboarding?step=live" tone="violet" icon={<PartyPopper size={18} />} value={readyToLaunch}
              label="Ready to go live" hint="Everything done but the switch" />
            <ActionCard to="/platform/universities" tone="green" icon={<Building2 size={18} />} value={x.tenants_by_status?.active || 0}
              label="Live universities" hint="Using Instella today" />
          </div>

          <div className="grid items-start gap-6 lg:grid-cols-[1.5fr_1fr]">
          <Panel title="Continue where you left off" description="Each one shows the single next step." padded={false}
            actions={<Link to="/platform/onboarding"><Button size="sm" variant="ghost" icon={<ArrowRight size={14} />}>All onboarding</Button></Link>}>
            <Async state={onboarding}>{(list) => list.length ? (
              <ul className="divide-y divide-line">{list.slice(0, 5).map((i) => (
                <li key={`${i.id}-${i.university_id}`}>
                  <Link to={i.id ? `/platform/onboarding/${i.id}` : `/platform/universities/${i.university_id}`} className="flex items-center gap-4 px-5 py-3 transition-colors hover:bg-sunken/60">
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold text-ink">{i.name}</span>
                      <span className="block truncate text-[12px] text-muted">{i.contact?.name || 'Created directly'}{i.owner ? ` · ${i.owner.full_name}` : ''}</span>
                    </span>
                    <span className="hidden w-40 sm:block">
                      <span className="mb-1 flex gap-0.5">{i.steps.map((s) => <span key={s.key} className={cx('h-1.5 flex-1 rounded-full', s.done ? 'bg-forest' : 'bg-sunken ring-1 ring-inset ring-line')} />)}</span>
                      <span className="block text-[11.5px] text-muted tnum">{i.completed} of 5 done</span>
                    </span>
                    <Badge tone="bronze">Next: {NEXT_LABEL[i.current] || i.current}</Badge>
                  </Link>
                </li>
              ))}</ul>
            ) : <div className="px-5"><EmptyState title="Nothing in progress" action={<Link to="/platform/onboarding/new"><Button variant="primary" icon={<Plus size={15} />}>Onboard a university</Button></Link>}>All your universities are live.</EmptyState></div>}</Async>
          </Panel>

          <ComingUp />
          </div>

          <div>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-[15px] font-semibold text-ink">Universities</h2>
              <Link to="/platform/universities"><Button size="sm" variant="ghost" icon={<ArrowRight size={14} />}>Manage all</Button></Link>
            </div>
            <Async state={unis}>{(list) => <UniversityCards list={list} />}</Async>
          </div>

          <p className="flex items-center gap-1.5 text-[12.5px] text-muted"><ShieldCheck size={14} className="text-forest" />
            Instella staff see counts only. Student records stay private to each university.</p>
        </div>
      )}</Async>
    </div>
  );
}

/** Runs a mutation, shows a toast and refreshes; resolves to whether it succeeded. */
type RunAction = (fn: () => Promise<unknown>, msg: string) => Promise<boolean>;

function EnquiryTable({ rows }: { rows: Enquiry[] }) {
  const nav = useNavigate();
  return <DataTable rows={rows} onRowClick={(e) => nav(`/platform/enquiries/${e.id}`)} empty={<EmptyState title="No enquiries" />} columns={[
    { key: 'u', header: 'Institution', render: (e) => <div><div className="font-medium">{e.university_name}</div><div className="text-[12px] text-muted">{e.reference} · {e.location}</div></div> },
    { key: 'c', header: 'Contact', hideOnMobile: true, render: (e) => <div><div>{e.contact_name}</div><div className="text-[12px] text-muted">{e.contact_designation}</div></div> },
    { key: 'o', header: 'Owner', hideOnMobile: true, render: (e) => e.owner?.full_name || <span className="text-faint">Unassigned</span> },
    { key: 's', header: 'Stage', render: (e) => <StatusBadge status={e.status} label={stageLabel(e.status)} /> },
    { key: 'd', header: 'Received', hideOnMobile: true, render: (e) => relTime(e.created_at) },
  ]} />;
}

/* ------------------------------------------------------------------ enquiries */
export function EnquiriesPage() {
  // The stage filter lives in the URL so Home's pipeline and cards can link straight to a filtered list.
  const [params, setParams] = useSearchParams();
  const status = params.get('status') ?? 'open';
  const setStatus = (s: string) => setParams(s === 'open' ? {} : { status: s }, { replace: true });
  const [search, setSearch] = useState('');
  const list = useApi<EnquiryList>('/platform/enquiries', { status, search, limit: 100 });
  return (
    <div>
      <SectionTabs section="onboarding" />
      <PageHeader title="Enquiries" lede="Universities that asked about Instella through the website. Click a row to call them, log notes and move them forward." />
      <Panel padded={false}>
        <Toolbar>
          <SearchInput value={search} onChange={setSearch} placeholder="Search institution, reference or contact" className="w-full sm:w-80" />
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-52" aria-label="Stage"><option value="open">Open enquiries</option><option value="">All</option>{STAGES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
        </Toolbar>
        <Async state={list}>{(d) => <EnquiryTable rows={d.items} />}</Async>
      </Panel>
    </div>
  );
}

function StageTrack({ status }: { status: string }) {
  const order = STAGES.slice(0, 9).map(([k]) => k);
  const idx = order.indexOf(status);
  const terminal = status === 'rejected' || status === 'closed';
  return (
    <ol className="flex flex-wrap gap-x-1 gap-y-2 text-[12px]" aria-label="Enquiry progress">
      {STAGES.slice(0, 9).map(([k, l], i) => (
        <li key={k} className={cx('flex items-center gap-1 rounded px-1.5 py-0.5', i === idx ? 'bg-forest text-on-forest' : i < idx ? 'text-forest' : 'text-faint')}>
          {i < idx ? <Check size={12} /> : <Circle size={8} className={i === idx ? 'fill-current' : ''} />}{l}
        </li>
      ))}
      {terminal && <li className="rounded bg-danger-soft px-1.5 py-0.5 text-danger">{stageLabel(status)}</li>}
    </ol>
  );
}

export function EnquiryDetailPage() {
  const { id } = useParams();
  const { me } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const e = useApi<EnquiryDetail>(`/platform/enquiries/${id}`);
  const team = useApi<PlatformEmployee[]>('/platform/employees');
  const [act, setAct] = useState({ kind: 'note', body: '', meeting_at: '' });
  const [statusTo, setStatusTo] = useState(''); const [statusNote, setStatusNote] = useState('');
  const [agreement, setAgreement] = useState<{ reference: string; agreed_modules: string[]; notes: string } | null>(null);
  const [tenant, setTenant] = useState<{ short_name: string; slug: string; domain: string; primary_employee_id: number | string } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const run = async (fn: () => Promise<unknown>, msg: string) => { try { const r = await fn(); if (isEnquiry(r)) e.setData(r); else e.reload(); toast(msg); return true; } catch (er) { toast(errorMessage(er), 'error'); return false; } };
  const isAdmin = me?.role === 'platform_admin';
  return (
    <Async state={e}>{(x) => (
      <div>
        <PageHeader meta={`${x.reference} · received ${fmtDate(x.created_at)}`} title={x.university_name}
          actions={<>
            {!['rejected', 'closed'].includes(x.status) && x.status !== 'active' && <Link to={`/platform/onboarding/${x.id}`}><Button variant="primary" icon={<Rocket size={14} />}>Continue onboarding</Button></Link>}
            {x.university_id && <Link to={`/platform/universities/${x.university_id}`}><Button>Open workspace</Button></Link>}
            {isAdmin && !x.university_id && <Button variant="quiet" icon={<Trash2 size={14} />} onClick={() => setDeleting(true)}>Delete</Button>}
          </>} />
        <ConfirmDialog open={deleting} onClose={() => setDeleting(false)} danger title={`Delete the enquiry from ${x.university_name}?`} confirmLabel="Delete"
          onConfirm={async () => { try { await api.del(`/platform/enquiries/${x.id}`); toast('Enquiry deleted'); nav('/platform/enquiries'); } catch (er) { toast(errorMessage(er), 'error'); } }}>
          The enquiry and all its notes are removed. This cannot be undone.
        </ConfirmDialog>
        <div className="mb-6"><StageTrack status={x.status} /></div>
        <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
          <div className="space-y-6">
            <Panel title="Institution & contact">
              <KeyValues items={[['Type', x.institution_type], ['Location', x.location], ['Students', x.student_population], ['Departments / campuses', `${x.department_count ?? '—'} / ${x.campus_count ?? '—'}`],
                ['Website', x.official_website ? <a className="link" href={x.official_website} target="_blank" rel="noreferrer noopener">{x.official_website}</a> : '—'],
                ['Contact', `${x.contact_name}, ${x.contact_designation}`], ['Email', <a className="link" href={`mailto:${x.contact_email}`}>{x.contact_email}</a>], ['Phone', x.contact_phone || '—'],
                ['Prefers', titleCase(x.preferred_contact_method)]]} />
            </Panel>
            <Panel title="Requirements">
              <div className="mb-4 flex flex-wrap gap-1.5">{x.requested_modules.map((m: string) => <Badge key={m} tone="forest">{MODULES[m]?.short || m}</Badge>)}</div>
              <KeyValues cols={1} items={[['Current systems', [x.existing_sis, x.existing_academic_systems].filter(Boolean).join(' · ') || '—'],
                ['Institutional requirements', x.institutional_requirements || '—'], ['Expected outcomes', x.expected_outcomes || '—'], ['Additional information', x.additional_information || '—'],
                ['Finalised requirements', x.finalized_requirements || <span className="text-faint">Not recorded yet</span>]]} />
            </Panel>
            <Panel title="Student email accounts">
              {x.email_provisioning === 'rio_assisted' ? (
                <Notice tone="attention" title={`Instella-assisted creation requested for ${x.accounts_required?.toLocaleString('en-IN') ?? '—'} accounts`}>
                  Additional chargeable service.{x.email_service_estimate ? ` Indicative estimate ₹${x.email_service_estimate.estimated_total_inr_per_year?.toLocaleString('en-IN')} per year.` : ''} Mailboxes are not created by Instella automatically.
                </Notice>
              ) : <p className="text-[13px]">The university will provide existing institutional addresses{x.has_student_emails ? '' : ' (they indicated students do not yet have addresses)'}.</p>}
            </Panel>
            <Panel title="Activity">
              <div className="mb-5 space-y-3 rounded-lg border border-line p-3.5">
                <div className="grid gap-3 sm:grid-cols-[10rem_1fr]">
                  <Field label="Type"><Select value={act.kind} onChange={(ev) => setAct({ ...act, kind: ev.target.value })}><option value="note">Internal note</option><option value="contact">Contact made</option><option value="meeting">Meeting</option><option value="requirements">Finalised requirements</option></Select></Field>
                  {act.kind === 'meeting' && <Field label="Meeting date and time"><Input type="datetime-local" value={act.meeting_at} onChange={(ev) => setAct({ ...act, meeting_at: ev.target.value })} /></Field>}
                </div>
                <Textarea value={act.body} onChange={(ev) => setAct({ ...act, body: ev.target.value })} placeholder={act.kind === 'requirements' ? 'The agreed scope, inputs and outputs' : 'What happened or what was agreed'} aria-label="Activity details" />
                <Button size="sm" disabled={act.body.trim().length < 2} onClick={async () => { if (await run(() => api.post(`/platform/enquiries/${id}/activities`, { kind: act.kind, body: act.body, meeting_at: act.meeting_at || null }), 'Activity recorded')) setAct({ kind: 'note', body: '', meeting_at: '' }); }}>Record</Button>
              </div>
              <Timeline items={x.activities.slice().reverse().map((a) => ({
                id: a.id, tone: a.kind === 'status_change' ? 'forest' : a.kind === 'system' ? 'muted' : 'bronze',
                title: a.kind === 'status_change' ? <>Stage → {stageLabel(a.to_status)}</> : titleCase(a.kind),
                meta: `${a.author?.full_name || 'System'} · ${fmtDate(a.created_at, true)}${a.meeting_at ? ` · meeting ${fmtDate(a.meeting_at, true)}` : ''}`, body: a.body,
              }))} />
            </Panel>
          </div>
          <div className="space-y-6">
            <Panel title="Move stage">
              <div className="space-y-3">
                <Select value={statusTo} onChange={(ev) => setStatusTo(ev.target.value)} aria-label="New stage"><option value="">Choose stage…</option>
                  {STAGES.filter(([k]) => !['onboarding', 'active', x.status].includes(k)).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
                <Textarea value={statusNote} onChange={(ev) => setStatusNote(ev.target.value)} placeholder="Note (optional)" className="min-h-[60px]" aria-label="Stage note" />
                <Button disabled={!statusTo} onClick={async () => { if (await run(() => api.post(`/platform/enquiries/${id}/status`, { status: statusTo, note: statusNote || null }), `Moved to ${stageLabel(statusTo)}`)) { setStatusTo(''); setStatusNote(''); } }}>Update stage</Button>
                <p className="text-[12px] text-muted">Approval needs a recorded agreement. Onboarding and Active are set when the workspace is created and activated.</p>
              </div>
            </Panel>
            <Panel title="Owner">
              <Select value={x.owner?.id || ''} onChange={(ev) => run(() => api.post(`/platform/enquiries/${id}/owner`, { owner_id: ev.target.value ? Number(ev.target.value) : null }), 'Owner updated')} aria-label="Owner">
                <option value="">Unassigned</option>{team.data?.filter((t) => t.is_active).map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}
              </Select>
            </Panel>
            <Panel title="Service agreement">
              {x.agreement_reference ? <KeyValues cols={1} items={[['Reference', x.agreement_reference], ['Recorded', fmtDate(x.agreement_recorded_at)], ['Agreed modules', x.agreed_modules.map((m: string) => MODULES[m]?.short).join(', ')]]} />
                : <p className="mb-3 text-[13px] text-muted">No agreement recorded yet.</p>}
              <Button size="sm" className="mt-3" onClick={() => setAgreement({ reference: x.agreement_reference || '', agreed_modules: x.agreed_modules.length ? x.agreed_modules : x.requested_modules, notes: '' })}>{x.agreement_reference ? 'Update agreement' : 'Record agreement'}</Button>
            </Panel>
          </div>
        </div>
        {agreement && (
          <Dialog open onClose={() => setAgreement(null)} title="Record service agreement" footer={<><Button onClick={() => setAgreement(null)}>Cancel</Button>
            <Button variant="primary" disabled={agreement.reference.length < 3 || !agreement.agreed_modules.length} onClick={async () => { if (await run(() => api.post(`/platform/enquiries/${id}/agreement`, agreement), 'Agreement recorded')) setAgreement(null); }}>Save agreement</Button></>}>
            <div className="space-y-4">
              <Field label="Agreement reference"><Input value={agreement.reference} onChange={(ev) => setAgreement({ ...agreement, reference: ev.target.value })} placeholder="e.g. Instella-SA-2026-014" /></Field>
              <div><span className="label mb-2 block">Agreed modules</span><div className="space-y-2">{Object.entries(MODULES).map(([k, m]) => (
                <Checkbox key={k} label={m.name} checked={agreement.agreed_modules.includes(k)} onChange={(c) => setAgreement({ ...agreement, agreed_modules: c ? [...agreement.agreed_modules, k] : agreement.agreed_modules.filter((v: string) => v !== k) })} />
              ))}</div></div>
              <Field label="Notes"><Textarea value={agreement.notes} onChange={(ev) => setAgreement({ ...agreement, notes: ev.target.value })} /></Field>
            </div>
          </Dialog>
        )}
        {tenant && (
          <Dialog open onClose={() => setTenant(null)} title="Create university workspace" description="Creates the tenant with the agreed modules, default rules and catalogue, and assigns the dedicated Instella employee."
            footer={<><Button onClick={() => setTenant(null)}>Cancel</Button><Button variant="primary" disabled={!tenant.short_name || !tenant.slug || !tenant.primary_employee_id}
              onClick={async () => { try { const u = await api.post<UniversitySummary>(`/platform/enquiries/${id}/create-tenant`, { short_name: tenant.short_name, slug: tenant.slug, domains: tenant.domain ? [tenant.domain] : [], primary_employee_id: Number(tenant.primary_employee_id) }); toast('Workspace created'); nav(`/platform/universities/${u.id}`); } catch (er) { toast(errorMessage(er), 'error'); } }}>Create workspace</Button></>}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Short name"><Input value={tenant.short_name} onChange={(ev) => setTenant({ ...tenant, short_name: ev.target.value, slug: tenant.slug || ev.target.value.toLowerCase().replace(/[^a-z0-9]+/g, '-') })} /></Field>
              <Field label="Workspace slug" hint="Lowercase letters, digits and hyphens"><Input value={tenant.slug} onChange={(ev) => setTenant({ ...tenant, slug: ev.target.value.toLowerCase() })} /></Field>
              <Field label="Primary email domain"><Input value={tenant.domain} onChange={(ev) => setTenant({ ...tenant, domain: ev.target.value })} /></Field>
              <Field label="Dedicated Instella employee"><Select value={tenant.primary_employee_id} onChange={(ev) => setTenant({ ...tenant, primary_employee_id: ev.target.value })}><option value="">Choose…</option>{team.data?.filter((t) => t.is_active).map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}</Select></Field>
            </div>
          </Dialog>
        )}
      </div>
    )}</Async>
  );
}

/* ------------------------------------------------------------------ universities */
export function UniversitiesPage() {
  const list = useApi<UniversitySummary[]>('/platform/universities');
  return (
    <div>
      <PageHeader title="Universities" lede="Every university on Instella. Each one is its own private workspace. Click a card to manage it."
        actions={<Link to="/platform/onboarding/new"><Button variant="primary" icon={<Plus size={15} />}>Onboard a university</Button></Link>} />
      <Async state={list}>{(rows) => <UniversityCards list={rows} showFilter />}</Async>
    </div>
  );
}

const STATUS_FILTERS = [['', 'All'], ['active', 'Live'], ['onboarding', 'Being set up'], ['suspended', 'Suspended']] as const;

/** Clickable university cards, with an optional status filter and search. */
function UniversityCards({ list, showFilter }: { list: UniversitySummary[]; showFilter?: boolean }) {
  const [status, setStatus] = useState('');
  const [q, setQ] = useState('');
  const rows = list.filter((u) => (!status || u.status === status) && (!q || `${u.name} ${u.location || ''}`.toLowerCase().includes(q.toLowerCase())));
  return (
    <div>
      {showFilter && (
        <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap gap-2">
            {STATUS_FILTERS.map(([k, l]) => {
              const n = k ? list.filter((u) => u.status === k).length : list.length;
              return (
                <button key={k} type="button" onClick={() => setStatus(k)} aria-pressed={status === k}
                  className={cx('rounded-full border px-3 py-1 text-[12.5px] font-medium transition-colors', status === k ? 'border-forest bg-forest text-on-forest' : 'border-line bg-surface text-muted hover:border-forest/40 hover:text-ink')}>
                  {l} <span className="tnum opacity-70">{n}</span>
                </button>
              );
            })}
          </div>
          <SearchInput value={q} onChange={setQ} placeholder="Search universities" className="w-full sm:w-64" />
        </div>
      )}
      {rows.length ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {rows.map((u, i) => (
            <Link key={u.id} to={`/platform/universities/${u.id}`} style={{ animationDelay: `${i * 50}ms` }}
              className="kp-rise group flex flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-card transition hover:-translate-y-1 hover:border-forest/40 hover:shadow-lift">
              <span className="h-1.5" style={{ background: u.brand_color }} aria-hidden />
              <span className="flex flex-1 flex-col p-4">
                <span className="flex items-start gap-3">
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-[14px] font-bold text-white shadow-card transition-transform group-hover:scale-105" style={{ background: u.brand_color }} aria-hidden>{u.short_name.slice(0, 2).toUpperCase()}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[14.5px] font-semibold text-ink group-hover:text-forest">{u.name}</span>
                    <span className="block truncate text-[12.5px] text-muted">{u.location || u.slug}</span>
                  </span>
                  <StatusBadge status={u.status} label={u.status === 'active' ? 'Live' : undefined} />
                </span>
                <span className="mt-4 block">
                  <span className="mb-1 flex justify-between text-[11.5px] text-muted"><span>Features</span><span className="tnum">{u.enabled_modules.length} of 6</span></span>
                  <span className="block h-1.5 overflow-hidden rounded-full bg-sunken"><span className="block h-full rounded-full bg-forest" style={{ width: `${(u.enabled_modules.length / 6) * 100}%` }} /></span>
                </span>
                <span className="mt-4 flex items-center justify-between border-t border-line pt-3 text-[12.5px]">
                  <span className="truncate text-muted">{u.primary_employee ? <>Contact <span className="font-medium text-ink">{u.primary_employee.full_name}</span></> : <span className="text-bronze">No contact yet</span>}</span>
                  <ArrowRight size={15} className="shrink-0 text-faint transition group-hover:translate-x-0.5 group-hover:text-forest" />
                </span>
              </span>
            </Link>
          ))}
        </div>
      ) : (
        <Panel><EmptyState title={list.length ? 'No match' : 'No universities yet'}>{list.length ? 'Try another filter or search.' : 'They appear once you onboard one.'}</EmptyState></Panel>
      )}
    </div>
  );
}

/** Next scheduled calls and reminders, straight from the calendar. */
function ComingUp() {
  const pad = (n: number) => String(n).padStart(2, '0');
  const k = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T00:00:00`;
  const [range] = useState(() => { const s = new Date(); const e = new Date(); e.setDate(e.getDate() + 14); return { start: k(s), end: k(e) }; });
  const ev = useApi<{ id: string; type: string; at: string; title: string; note?: string | null; link?: string | null }[]>('/platform/calendar', range);
  const items = (ev.data || []).filter((e) => e.type === 'meeting' || e.type === 'follow_up').slice(0, 5);
  return (
    <Panel title="Coming up" description="Calls and follow-ups in the next 2 weeks" padded={false}
      actions={<Link to="/platform/calendar"><Button size="sm" variant="ghost" icon={<CalendarDays size={14} />}>Calendar</Button></Link>}>
      {items.length ? (
        <ul className="divide-y divide-line">{items.map((e) => (
          <li key={e.id}>
            <Link to={e.link || '/platform/calendar'} className="flex items-center gap-3 px-5 py-2.5 transition-colors hover:bg-sunken/60">
              <span className="w-10 shrink-0 text-center leading-tight">
                <span className="block text-[10.5px] font-semibold uppercase text-bronze">{new Date(e.at.slice(0, 10) + 'T00:00:00').toLocaleDateString('en-IN', { month: 'short' })}</span>
                <span className="block text-[17px] font-semibold text-ink tnum">{Number(e.at.slice(8, 10))}</span>
              </span>
              <span className="min-w-0"><span className="block truncate text-[13px] font-semibold text-ink">{e.title}</span>
                <span className="block truncate text-[12px] text-muted">{e.type === 'meeting' ? 'Meeting' : 'Follow-up'} · {e.at.slice(11, 16)}{e.note ? ` · ${e.note}` : ''}</span></span>
            </Link>
          </li>
        ))}</ul>
      ) : <div className="px-5"><EmptyState title="Nothing scheduled" action={<Link to="/platform/calendar"><Button size="sm" icon={<CalendarDays size={14} />}>Plan a call</Button></Link>}>Schedule calls and reminders in the calendar.</EmptyState></div>}
    </Panel>
  );
}

export function UniversityDetailPage() {
  const { id } = useParams();
  const { me } = useAuth();
  const toast = useToast();
  const u = useApi<UniversityDetail>(`/platform/universities/${id}`);
  const team = useApi<PlatformEmployee[]>('/platform/employees');
  const [tab, setTab] = useState('setup');
  const isAdmin = me?.role === 'platform_admin';
  const run = async (fn: () => Promise<unknown>, msg: string) => { try { const r = await fn(); if (isUniversity(r)) u.setData(r); else u.reload(); toast(msg); return true; } catch (e) { toast(errorMessage(e), 'error'); return false; } };
  return (
    <Async state={u}>{(x) => (
      <div>
        <PageHeader meta={<span className="inline-flex items-center gap-2"><StatusBadge status={x.status} />{x.is_synthetic && <Badge>Synthetic demo data</Badge>}<span>{x.slug}</span></span>} title={x.name}
          lede={x.primary_employee ? `Dedicated Instella contact: ${x.primary_employee.full_name}` : 'No dedicated Instella contact assigned'}
          actions={isAdmin && <StatusActions x={x} run={run} />} />
        <Tabs value={tab} onChange={setTab} className="mb-5" tabs={[{ id: 'setup', label: 'Overview' }, { id: 'config', label: 'Settings' }, { id: 'team', label: 'Instella contact' }]} />
        {tab === 'setup' && <SetupTab x={x} run={run} />}
        {tab === 'config' && <ConfigTab x={x} run={run} />}
        {tab === 'team' && <TeamTab x={x} team={team.data || []} run={run} isAdmin={isAdmin} />}
      </div>
    )}</Async>
  );
}

function StatusActions({ x, run }: { x: UniversityDetail; run: RunAction }) {
  const [confirm, setConfirm] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const nav = useNavigate();
  return (
    <>
      {x.status !== 'active' && x.enquiry_id && <Link to={`/platform/onboarding/${x.enquiry_id}`}><Button icon={<Rocket size={14} />}>Onboarding steps</Button></Link>}
      {x.status !== 'active' && <Button variant="primary" disabled={!x.readiness?.ready} onClick={() => setConfirm('active')}>Go live</Button>}
      {x.status === 'active' && <Button onClick={() => setConfirm('suspended')}>Suspend</Button>}
      <Button variant="quiet" icon={<Trash2 size={14} />} onClick={() => setDeleting(true)}>Delete</Button>
      {deleting && <DeleteUniversityDialog university={x} hasEnquiry={!!x.enquiry_id} open onClose={() => setDeleting(false)} onDeleted={() => nav('/platform/universities')} />}
      <ConfirmDialog open={!!confirm} onClose={() => setConfirm(null)} danger={confirm !== 'active'} title={confirm === 'active' ? 'Activate this workspace?' : 'Suspend this workspace?'}
        confirmLabel={confirm === 'active' ? 'Activate' : 'Suspend workspace'} onConfirm={async () => { await run(() => api.post(`/platform/universities/${x.id}/status`, { status: confirm }), confirm === 'active' ? 'Workspace activated' : 'Workspace suspended'); setConfirm(null); }}>
        {confirm === 'active' ? 'All invited members of this university will be able to sign in.' : 'Every user at this university will be signed out and unable to sign in until it is reactivated.'}
      </ConfirmDialog>
    </>
  );
}

function SetupTab({ x, run }: { x: UniversityDetail; run: RunAction }) {
  const toast = useToast();
  const [admin, setAdmin] = useState({ email: '', full_name: '', title: '' });
  const [invite, setInvite] = useState<InviteLinkInfo | null>(null);
  const resend = async (a: { id: number; email: string }) => {
    try { const r = await api.post<{ message: string }>(`/platform/universities/${x.id}/admins/${a.id}/resend-invitation`); toast(r.message); setInvite(inviteFrom(a.email, r)); }
    catch (e) { toast(errorMessage(e), 'error'); }
  };
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1.2fr]">
      <InviteLinkDialog invite={invite} onClose={() => setInvite(null)} />
      <Panel title="Go-live checklist">
        <ul className="space-y-2.5">{x.readiness.checks.map((c) => (
          <li key={c.key} className="flex items-center gap-2.5 text-[13.5px]">
            <span className={cx('flex h-5 w-5 items-center justify-center rounded-full', c.done ? 'bg-ok-soft text-ok' : 'border border-line-strong text-faint')}>{c.done ? <Check size={12} /> : null}</span>
            <span className={c.done ? 'text-ink' : 'text-muted'}>{c.label}</span>
          </li>))}</ul>
        {x.enquiry_id && <Link className="link mt-4 inline-block text-[13px]" to={`/platform/enquiries/${x.enquiry_id}`}>View the originating enquiry</Link>}
      </Panel>
      <div className="space-y-6">
        <Panel title="University administrators" description="The initial administrator is invited on an approved domain and then manages their own users.">
          {x.admins.length ? <ul className="mb-4 divide-y divide-line">{x.admins.map((a) => (
            <li key={a.id} className="flex items-center justify-between py-2"><div><div className="font-medium">{a.full_name}</div><div className="text-[12px] text-muted">{a.email}</div></div><span className="flex items-center gap-2">{!a.is_verified && <Button size="sm" variant="ghost" onClick={() => resend(a)}>Get invite link</Button>}<StatusBadge status={a.is_verified ? 'active' : 'invited'} label={a.is_verified ? 'Signed in' : 'Invited'} /></span></li>
          ))}</ul> : null}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Full name"><Input value={admin.full_name} onChange={(e) => setAdmin({ ...admin, full_name: e.target.value })} /></Field>
            <Field label="Designation"><Input value={admin.title} onChange={(e) => setAdmin({ ...admin, title: e.target.value })} /></Field>
            <Field label="Institutional email" className="sm:col-span-2" hint={`Approved: ${x.domains.map((d) => d.domain).join(', ') || 'add a domain first'}`}><Input type="email" value={admin.email} onChange={(e) => setAdmin({ ...admin, email: e.target.value })} /></Field>
          </div>
          <Button className="mt-3" variant="primary" disabled={!admin.email || admin.full_name.length < 2}
            onClick={async () => { let res: unknown = null; const email = admin.email; if (await run(async () => { res = await api.post(`/platform/universities/${x.id}/admins`, admin); return res; }, 'Invitation sent to the administrator')) { setAdmin({ email: '', full_name: '', title: '' }); setInvite(inviteFrom(email, res)); } }}>Invite administrator</Button>
        </Panel>
        <Panel title="Accounts in this workspace" description="Counts only — Instella staff don’t see individual student records.">
          <div className="flex flex-wrap gap-x-8 gap-y-2">{['admin', 'faculty', 'mentor', 'placement_officer', 'student'].map((r) => <Stat key={r} label={titleCase(r)} value={x.user_counts?.[r] || 0} />)}</div>
        </Panel>
      </div>
    </div>
  );
}

function ConfigTab({ x, run }: { x: UniversityDetail; run: RunAction }) {
  const [f, setF] = useState({ name: x.name, short_name: x.short_name, official_website: x.official_website || '', location: x.location || '', brand_color: x.brand_color, tagline: x.tagline || '',
    enabled_modules: x.enabled_modules, enforce_email_domains: x.enforce_email_domains, student_email_mode: x.student_email_mode || 'existing',
    // Numeric inputs are edited as text and converted on save.
    att: String(x.academic_structure?.minimum_attendance_percent ?? 75), term: x.academic_structure?.term_label || 'Semester',
    terms: String(x.academic_structure?.terms_per_year ?? 2), cgpa: String(x.academic_structure?.cgpa_max ?? 10) });
  const [domain, setDomain] = useState('');
  const save = () => run(() => api.patch(`/platform/universities/${x.id}`, {
    name: f.name, short_name: f.short_name, official_website: f.official_website || null, location: f.location, brand_color: f.brand_color, tagline: f.tagline,
    enabled_modules: f.enabled_modules, enforce_email_domains: f.enforce_email_domains, student_email_mode: f.student_email_mode,
    academic_structure: { minimum_attendance_percent: Number(f.att), term_label: f.term, terms_per_year: Number(f.terms), cgpa_max: Number(f.cgpa) },
  }), 'Configuration saved');
  return (
    <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
      <div className="space-y-6">
        <Panel title="Identity & branding">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
            <Field label="Short name"><Input value={f.short_name} onChange={(e) => setF({ ...f, short_name: e.target.value })} /></Field>
            <Field label="Website"><Input value={f.official_website} onChange={(e) => setF({ ...f, official_website: e.target.value })} /></Field>
            <Field label="Location"><Input value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} /></Field>
            <Field label="Brand colour"><div className="flex gap-2"><input type="color" value={f.brand_color} onChange={(e) => setF({ ...f, brand_color: e.target.value })} className="h-9 w-12 rounded border border-line-strong bg-surface" aria-label="Brand colour" /><Input value={f.brand_color} onChange={(e) => setF({ ...f, brand_color: e.target.value })} /></div></Field>
            <Field label="Tagline"><Input value={f.tagline} onChange={(e) => setF({ ...f, tagline: e.target.value })} /></Field>
          </div>
        </Panel>
        <Panel title="Academic structure">
          <div className="grid gap-4 sm:grid-cols-4">
            <Field label="Term label"><Select value={f.term} onChange={(e) => setF({ ...f, term: e.target.value })}><option>Semester</option><option>Term</option><option>Trimester</option></Select></Field>
            <Field label="Terms per year"><Input type="number" min={1} max={4} value={f.terms} onChange={(e) => setF({ ...f, terms: e.target.value })} /></Field>
            <Field label="CGPA scale"><Input type="number" value={f.cgpa} onChange={(e) => setF({ ...f, cgpa: e.target.value })} /></Field>
            <Field label="Min. attendance %"><Input type="number" value={f.att} onChange={(e) => setF({ ...f, att: e.target.value })} /></Field>
          </div>
        </Panel>
        <Panel title="Enabled modules" description="Modules a university hasn’t agreed to are blocked server-side for all its users.">
          <div className="grid gap-3 sm:grid-cols-2">{Object.entries(MODULES).map(([k, m]) => (
            <Checkbox key={k} label={m.name} checked={f.enabled_modules.includes(k)} onChange={(c) => setF({ ...f, enabled_modules: c ? [...f.enabled_modules, k] : f.enabled_modules.filter((v) => v !== k) })} />
          ))}</div>
        </Panel>
        <div className="flex justify-end"><Button variant="primary" onClick={save}>Save configuration</Button></div>
      </div>
      <div className="space-y-6">
        <Panel title="Email domains" description="Invitations are only accepted on these domains. A domain never grants access by itself.">
          <ul className="mb-3 divide-y divide-line">{x.domains.map((d) => (
            <li key={d.id} className="flex items-center justify-between py-2"><span className="font-medium">{d.domain}{d.is_primary && <span className="ml-2 text-[12px] font-normal text-muted">primary</span>}</span>
              <Button size="sm" variant="quiet" aria-label={`Remove ${d.domain}`} onClick={() => run(() => api.del(`/platform/universities/${x.id}/domains/${d.id}`), 'Domain removed')}><X size={13} /></Button></li>
          ))}{!x.domains.length && <li className="py-2 text-[13px] text-muted">No domains yet.</li>}</ul>
          <div className="flex gap-2"><Input value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="university.edu.in" aria-label="New domain" /><Button disabled={!domain} onClick={async () => { if (await run(() => api.post(`/platform/universities/${x.id}/domains`, { domain }), 'Domain added')) setDomain(''); }}>Add</Button></div>
          <div className="mt-4"><Checkbox label="Require an approved domain for every invitation" checked={f.enforce_email_domains} onChange={(v) => setF({ ...f, enforce_email_domains: v })} /></div>
        </Panel>
        <Panel title="Student email accounts">
          <Select value={f.student_email_mode} onChange={(e) => setF({ ...f, student_email_mode: e.target.value })} aria-label="Student email mode"><option value="existing">University provides existing addresses</option><option value="rio_assisted">Instella-assisted creation (additional service)</option></Select>
        </Panel>
      </div>
    </div>
  );
}

function TeamTab({ x, team, run, isAdmin }: { x: UniversityDetail; team: PlatformEmployee[]; run: RunAction; isAdmin: boolean }) {
  const [emp, setEmp] = useState(''); const [notes, setNotes] = useState('');
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1.2fr]">
      <Panel title="Dedicated Instella employee" description="The university’s point of contact for onboarding, requirements and changes. Assignment grants configuration — never student-record — access.">
        {x.primary_employee ? <KeyValues cols={1} items={[['Name', x.primary_employee.full_name], ['Role', x.primary_employee.title], ['Email', x.primary_employee.email], ['Phone', x.primary_employee.phone]]} /> : <Notice tone="attention">No dedicated employee assigned.</Notice>}
        {isAdmin && (
          <div className="mt-5 space-y-3 border-t border-line pt-4">
            <Field label="Reassign to"><Select value={emp} onChange={(e) => setEmp(e.target.value)}><option value="">Choose…</option>{team.filter((t) => t.is_active && t.id !== x.primary_employee?.id).map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}</Select></Field>
            <Field label="Handover note"><Input value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <Button disabled={!emp} onClick={async () => { if (await run(() => api.post(`/platform/universities/${x.id}/primary-employee`, { employee_id: Number(emp), notes: notes || null }), 'Primary employee reassigned')) { setEmp(''); setNotes(''); } }}>Reassign</Button>
          </div>
        )}
      </Panel>
      <Panel title="Assignment history" padded={false}>
        <DataTable rows={x.assignments} columns={[
          { key: 'e', header: 'Employee', render: (a) => a.employee?.full_name }, { key: 'r', header: 'Role', render: (a) => titleCase(a.assignment_role) },
          { key: 'p', header: 'Period', render: (a) => `${fmtDate(a.started_at)} – ${a.ended_at ? fmtDate(a.ended_at) : 'present'}` },
          { key: 's', header: '', render: (a) => a.is_active ? <Badge tone="ok">Current</Badge> : null },
        ]} />
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ team */
export function TeamPage() {
  const { me } = useAuth();
  const toast = useToast();
  const team = useApi<PlatformEmployee[]>('/platform/employees');
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ email: '', full_name: '', title: '', phone: '', role: 'platform_employee', permissions: ['tenant.configure', 'tenant.coordinate'] });
  const isAdmin = me?.role === 'platform_admin';
  const [invite, setInvite] = useState<InviteLinkInfo | null>(null);
  const resend = async (t: PlatformEmployee) => { try { const r = await api.post<{ message: string }>(`/platform/employees/${t.id}/resend-invitation`); toast(r.message); setInvite(inviteFrom(t.email, r)); } catch (e) { toast(errorMessage(e), 'error'); } };
  const save = async () => { try { const r = await api.post('/platform/employees', f); toast(`Invitation sent to ${f.email}`); setOpen(false); team.reload(); setInvite(inviteFrom(f.email, r)); } catch (e) { toast(errorMessage(e), 'error'); } };
  const toggle = async (t: PlatformEmployee, perm: string) => {
    const perms = t.permissions.includes(perm) ? t.permissions.filter((p: string) => p !== perm) : [...t.permissions, perm];
    try { await api.patch(`/platform/employees/${t.id}`, { permissions: perms }); team.reload(); } catch (e) { toast(errorMessage(e), 'error'); }
  };
  return (
    <div>
      <PageHeader title="Instella team" lede="Internal staff and their permissions. Configuration and coordination are separate permissions; student-data access is never a standing permission."
        actions={isAdmin && <Button variant="primary" icon={<Plus size={14} />} onClick={() => setOpen(true)}>Invite team member</Button>} />
      <Panel padded={false}>
        <Async state={team}>{(rows) => <DataTable rows={rows} columns={[
          { key: 'n', header: 'Name', render: (t) => <div><div className="font-medium">{t.full_name}</div><div className="text-[12px] text-muted">{t.email} · {t.employee_code}</div></div> },
          { key: 'r', header: 'Role', render: (t) => t.role === 'platform_admin' ? 'Super administrator' : t.title || 'Employee' },
          { key: 'p', header: 'Permissions', render: (t) => t.role === 'platform_admin' ? <Badge tone="forest">All platform permissions</Badge> : (
            <div className="flex flex-wrap gap-1.5">{[['tenant.configure', 'Configure'], ['tenant.coordinate', 'Coordinate']].map(([k, l]) => (
              <button key={k} type="button" disabled={!isAdmin} onClick={() => toggle(t, k)} aria-pressed={t.permissions.includes(k)}
                className={cx('rounded border px-1.5 py-[1px] text-[12px]', t.permissions.includes(k) ? 'border-forest/40 bg-forest-soft text-forest' : 'border-line text-faint', !isAdmin && 'cursor-default')}>{l}</button>))}</div>) },
          { key: 'a', header: 'Universities', hideOnMobile: true, render: (t) => t.assignments.map((a) => a.university).join(', ') || '—' },
          { key: 's', header: 'Status', render: (t) => <StatusBadge status={!t.is_verified ? 'invited' : t.is_active ? 'active' : 'disabled'} /> },
          { key: 'x', header: '', align: 'right', render: (t) => isAdmin && !t.is_verified ? <Button size="sm" variant="ghost" onClick={() => resend(t)}>Get invite link</Button> : null },
        ]} />}</Async>
      </Panel>
      <InviteLinkDialog invite={invite} onClose={() => setInvite(null)} />
      <Dialog open={open} onClose={() => setOpen(false)} title="Invite an Instella team member" footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" disabled={!f.email || f.full_name.length < 2} onClick={save}>Send invitation</Button></>}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Full name" className="sm:col-span-2"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
          <Field label="Email" className="sm:col-span-2"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Job title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Phone"><Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
          <Field label="Role" className="sm:col-span-2"><Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="platform_employee">Employee</option><option value="platform_admin">Super administrator</option></Select></Field>
        </div>
      </Dialog>
    </div>
  );
}

/* ------------------------------------------------------------------ outbox */
export function OutboxPage() {
  const o = useApi<Outbox>('/platform/email-outbox');
  const [open, setOpen] = useState<OutboxMessage | null>(null);
  return (
    <div>
      <PageHeader title="Emails sent" lede="Every email Instella sends: invitations, password resets and replies to enquiries." />
      <Async state={o}>{(d) => (
        <>
          <div className="mb-5"><Notice tone={d.provider === 'log' ? 'attention' : 'info'} title={d.provider === 'log' ? 'Test mode: emails are saved here instead of being delivered' : `Delivered through ${d.provider.toUpperCase()}`}>
            {d.provider === 'log' ? 'Nobody receives a real email while testing. Open any message below to read it, including its sign-in links.' : 'Message bodies are hidden in production.'}</Notice></div>
          <Panel padded={false}><DataTable rows={d.items} onRowClick={d.bodies_visible ? (m) => setOpen(m) : undefined}
            empty={<EmptyState title="No emails yet">One appears here as soon as you invite a team member or university admin, someone resets a password, or a university sends an enquiry.</EmptyState>} columns={[
            { key: 't', header: 'To', render: (m) => m.to_email }, { key: 's', header: 'Subject', render: (m) => m.subject },
            { key: 'k', header: 'Type', hideOnMobile: true, render: (m) => titleCase(m.template) }, { key: 'st', header: 'Status', render: (m) => <StatusBadge status={m.status} /> },
            { key: 'd', header: 'When', hideOnMobile: true, render: (m) => relTime(m.created_at) },
          ]} /></Panel>
        </>
      )}</Async>
      <Dialog open={!!open} onClose={() => setOpen(null)} title={open?.subject} description={`To ${open?.to_email}`} wide>
        <pre className="whitespace-pre-wrap break-words font-sans text-[13px] leading-relaxed">{open?.body_text}</pre>
      </Dialog>
    </div>
  );
}
