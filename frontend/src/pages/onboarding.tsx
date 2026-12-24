/**
 * Guided onboarding: one place to take a university from first contact to a live workspace.
 *
 * The five steps map one-to-one onto backend records, and the server works out which step is next
 * (`GET /platform/onboarding`), so the wizard can be left and resumed at any point.
 */
import { ReactNode, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft, ArrowRight, Building2, Check, ClipboardCheck, Copy, ExternalLink, FileSignature, Mail, PartyPopper, Plus,
  Rocket, Trash2, UserPlus,
} from 'lucide-react';
import { api, errorMessage } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useApi } from '../lib/useApi';
import { MODULES, relTime } from '../lib/format';
import { PageHeader, SectionTabs } from '../components/shell';
import {
  Async, Badge, Button, Checkbox, ConfirmDialog, cx, Dialog, EmptyState, Field, Input, KeyValues, Notice, Panel, Select,
  StatusBadge, Textarea, useToast,
} from '../components/ui';
import type { EnquiryDetail, OnboardingItem, OnboardingStepKey, PlatformEmployee, UniversityDetail } from '../types/api';

const STEPS: { key: OnboardingStepKey; label: string; hint: string; icon: ReactNode }[] = [
  { key: 'details', label: 'University details', hint: 'Who they are, who to talk to', icon: <Building2 size={16} /> },
  { key: 'agreement', label: 'Plan & agreement', hint: 'Pick the features they bought', icon: <FileSignature size={16} /> },
  { key: 'workspace', label: 'Create workspace', hint: 'Their private space on Instella', icon: <ClipboardCheck size={16} /> },
  { key: 'admin', label: 'Invite their admin', hint: 'The person who runs it for them', icon: <UserPlus size={16} /> },
  { key: 'live', label: 'Go live', hint: 'Switch it on for everyone', icon: <Rocket size={16} /> },
];
const stepIndex = (k: string) => STEPS.findIndex((s) => s.key === k);
const stepLabel = (k: string) => (k === 'done' ? 'Live' : STEPS[stepIndex(k)]?.label || k);

const slugify = (s: string) => s.toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60);
const initialsOf = (s: string) => s.split(/\s+/).filter((w) => /^[A-Za-z]/.test(w) && !/^(of|and|the|for|&)$/i.test(w)).map((w) => w[0].toUpperCase()).join('').slice(0, 6);

/* ------------------------------------------------------------------ shared bits */
function Progress({ steps, size = 'md' }: { steps: OnboardingItem['steps']; size?: 'sm' | 'md' }) {
  return (
    <div className="flex gap-1" aria-label={`${steps.filter((s) => s.done).length} of ${steps.length} steps done`}>
      {steps.map((s) => (
        <span key={s.key} title={s.label} className={cx('flex-1 rounded-full', size === 'sm' ? 'h-1.5' : 'h-2', s.done ? 'bg-forest' : 'bg-sunken ring-1 ring-inset ring-line')} />
      ))}
    </div>
  );
}

/** Typed-name confirmation: deleting a workspace removes every record in it and cannot be undone. */
export function DeleteUniversityDialog({ university, hasEnquiry, open, onClose, onDeleted }: {
  university: { id: number; name: string }; hasEnquiry: boolean; open: boolean; onClose: () => void; onDeleted: () => void;
}) {
  const toast = useToast();
  const [typed, setTyped] = useState('');
  const [alsoEnquiry, setAlsoEnquiry] = useState(true);
  const [busy, setBusy] = useState(false);
  const matches = typed.trim().toLowerCase() === university.name.trim().toLowerCase();
  const del = async () => {
    setBusy(true);
    try {
      const r = await api.del<{ rows_deleted: number }>(`/platform/universities/${university.id}?confirm_name=${encodeURIComponent(typed.trim())}&delete_enquiry=${hasEnquiry && alsoEnquiry}`);
      toast(`${university.name} deleted (${r.rows_deleted.toLocaleString('en-IN')} records removed)`);
      onDeleted();
    } catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onClose={onClose} title={`Delete ${university.name}?`}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="danger" disabled={!matches} loading={busy} onClick={del} icon={<Trash2 size={14} />}>Delete permanently</Button></>}>
      <div className="space-y-4">
        <Notice tone="danger" title="This cannot be undone">
          The workspace and everything in it is removed: its users, students, records, alerts, documents and settings. Nobody at this university can sign in afterwards. The activity log keeps a record that it was deleted.
        </Notice>
        {hasEnquiry && <Checkbox checked={alsoEnquiry} onChange={setAlsoEnquiry} label="Also delete the enquiry and its history"
          description="Untick to keep the enquiry, so you can create a new workspace from it later." />}
        <Field label={`Type “${university.name}” to confirm`}>
          <Input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={university.name} autoComplete="off" />
        </Field>
      </div>
    </Dialog>
  );
}

/** Removes whatever the onboarding has created so far: just the enquiry, or the workspace too. */
function DeleteOnboarding({ item, open, onClose, onDeleted }: { item: OnboardingItem; open: boolean; onClose: () => void; onDeleted: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  if (item.university_id) {
    return <DeleteUniversityDialog university={{ id: item.university_id, name: item.name }} hasEnquiry={!!item.id} open={open} onClose={onClose} onDeleted={onDeleted} />;
  }
  return (
    <ConfirmDialog open={open} onClose={onClose} danger loading={busy} title={`Delete the onboarding for ${item.name}?`} confirmLabel="Delete"
      onConfirm={async () => {
        setBusy(true);
        try { await api.del(`/platform/enquiries/${item.id}`); toast('Onboarding deleted'); onDeleted(); }
        catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(false); }
      }}>
      No workspace has been created yet, so only the enquiry and its notes are removed. This cannot be undone.
    </ConfirmDialog>
  );
}

/* ------------------------------------------------------------------ list */
const FILTERS: { key: string; label: string }[] = [
  { key: '', label: 'All' }, { key: 'agreement', label: 'Needs agreement' }, { key: 'workspace', label: 'Needs workspace' },
  { key: 'admin', label: 'Needs admin' }, { key: 'live', label: 'Ready to go live' },
];

export function OnboardingListPage() {
  const { me } = useAuth();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const step = params.get('step') || '';
  const list = useApi<OnboardingItem[]>('/platform/onboarding');
  const [deleting, setDeleting] = useState<OnboardingItem | null>(null);
  const isAdmin = me?.role === 'platform_admin';
  const counts = useMemo(() => {
    const c: Record<string, number> = { '': list.data?.length || 0 };
    list.data?.forEach((i) => { c[i.current] = (c[i.current] || 0) + 1; });
    return c;
  }, [list.data]);
  const rows = (list.data || []).filter((i) => !step || i.current === step);
  const open = (i: OnboardingItem) => nav(i.id ? `/platform/onboarding/${i.id}` : `/platform/universities/${i.university_id}`);
  return (
    <div>
      <SectionTabs section="onboarding" />
      <PageHeader title="Onboarding" lede="Every university you're bringing onto Instella, and the one thing each needs next."
        actions={<Link to="/platform/onboarding/new"><Button variant="primary" icon={<Plus size={15} />}>Onboard a university</Button></Link>} />

      <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="Filter by next step">
        {FILTERS.map((f) => (
          <button key={f.key} type="button" role="tab" aria-selected={step === f.key}
            onClick={() => setParams(f.key ? { step: f.key } : {}, { replace: true })}
            className={cx('inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12.5px] font-medium transition-colors',
              step === f.key ? 'border-forest bg-forest text-on-forest' : 'border-line bg-surface text-muted hover:border-forest/40 hover:text-ink')}>
            {f.label}<span className={cx('tnum', step === f.key ? 'opacity-80' : 'text-faint')}>{counts[f.key] || 0}</span>
          </button>
        ))}
      </div>

      <Async state={list}>{() => rows.length ? (
        <ul className="space-y-3">
          {rows.map((i) => {
            const idx = stepIndex(i.current);
            return (
              <li key={`${i.id}-${i.university_id}`} className="group rounded-xl border border-line bg-surface p-4 shadow-card transition hover:border-forest/40 hover:shadow-lift">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
                  <button type="button" onClick={() => open(i)} className="flex min-w-0 flex-1 items-center gap-3 text-left">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-forest-soft text-[13px] font-semibold text-forest">{initialsOf(i.name).slice(0, 2) || '?'}</span>
                    <span className="min-w-0">
                      <span className="block truncate text-[14.5px] font-semibold text-ink">{i.name}</span>
                      <span className="block truncate text-[12.5px] text-muted">
                        {i.contact ? `${i.contact.name}${i.contact.designation ? `, ${i.contact.designation}` : ''}` : 'Created directly'}
                        {i.owner ? ` · handled by ${i.owner.full_name}` : ''}{i.updated_at ? ` · ${relTime(i.updated_at)}` : ''}
                      </span>
                    </span>
                  </button>
                  <div className="w-full sm:w-64">
                    <div className="mb-1.5 flex items-center justify-between text-[12px]">
                      <span className="font-semibold text-ink">Next: {stepLabel(i.current)}</span>
                      <span className="text-faint tnum">{i.completed}/5</span>
                    </div>
                    <Progress steps={i.steps} size="sm" />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button variant="primary" size="sm" onClick={() => open(i)} icon={idx >= 0 ? STEPS[idx].icon : <ArrowRight size={14} />}>Continue</Button>
                    {isAdmin && <Button variant="quiet" size="sm" aria-label={`Delete ${i.name}`} title="Delete" onClick={() => setDeleting(i)}><Trash2 size={14} /></Button>}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <Panel>
          <EmptyState title={step ? 'Nothing at this step' : 'No onboardings in progress'}
            action={<Link to="/platform/onboarding/new"><Button variant="primary" icon={<Plus size={15} />}>Onboard a university</Button></Link>}>
            {step ? 'Pick another filter above.' : 'Start one yourself, or open a website enquiry and continue it from there.'}
          </EmptyState>
        </Panel>
      )}</Async>

      {deleting && <DeleteOnboarding item={deleting} open onClose={() => setDeleting(null)} onDeleted={() => { setDeleting(null); list.reload(); }} />}
    </div>
  );
}

/* ------------------------------------------------------------------ wizard */
export function OnboardingWizardPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { me } = useAuth();
  const item = useApi<OnboardingItem>(id ? `/platform/onboarding/${id}` : null);
  const [viewing, setViewing] = useState<OnboardingStepKey | null>(null);
  const [deleting, setDeleting] = useState(false);
  const isAdmin = me?.role === 'platform_admin';

  const x = item.data;
  const steps = x?.steps || STEPS.map((s) => ({ key: s.key, label: s.label, done: false }));
  const current: OnboardingStepKey | 'done' = id ? (x?.current || 'details') : 'details';
  const shown: OnboardingStepKey | 'done' = viewing || current;
  const refresh = async () => { setViewing(null); await item.reload(); };

  return (
    <div>
      <Link to="/platform/onboarding" className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-forest"><ArrowLeft size={14} />All onboardings</Link>
      <PageHeader title={x ? x.name : 'Onboard a university'}
        lede={current === 'done' ? 'This university is live on Instella.' : `Step ${Math.min(stepIndex(current) + 1, 5)} of 5 · ${stepLabel(current)}. Your progress is saved after every step, so you can leave and come back.`}
        actions={x?.university_id ? <Link to={`/platform/universities/${x.university_id}`}><Button icon={<ExternalLink size={14} />}>Open university</Button></Link> : undefined} />

      {id && item.error ? <Notice tone="danger" title="This onboarding could not be loaded">{item.error}</Notice> : (
        <div className="grid items-start gap-6 lg:grid-cols-[270px_1fr]">
          <nav aria-label="Onboarding steps" className="rounded-xl border border-line bg-surface p-3 shadow-card lg:sticky lg:top-20">
            <div className="px-2 pb-3 pt-1"><Progress steps={steps} /></div>
            <ol className="space-y-1">
              {STEPS.map((s, i) => {
                const done = steps[i]?.done;
                const isCurrent = current === s.key;
                const reachable = done || isCurrent;
                const active = shown === s.key;
                return (
                  <li key={s.key}>
                    <button type="button" disabled={!reachable} onClick={() => setViewing(isCurrent ? null : s.key)} aria-current={active ? 'step' : undefined}
                      className={cx('flex w-full items-start gap-3 rounded-lg px-2.5 py-2.5 text-left transition-colors',
                        active ? 'bg-forest-soft' : reachable ? 'hover:bg-sunken' : 'cursor-default opacity-60')}>
                      <span className={cx('mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[12px] font-semibold',
                        done ? 'bg-forest text-on-forest' : isCurrent ? 'bg-bronze text-white' : 'bg-sunken text-faint ring-1 ring-inset ring-line')}>
                        {done ? <Check size={14} strokeWidth={3} /> : i + 1}
                      </span>
                      <span className="min-w-0">
                        <span className={cx('block text-[13.5px] font-semibold', active ? 'text-forest' : 'text-ink')}>{s.label}</span>
                        <span className="block text-[12px] leading-snug text-muted">{isCurrent ? 'You are here' : done ? 'Done · click to review' : s.hint}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </nav>

          <div className="min-w-0 space-y-6">
            {id && !x ? <Panel><Async state={item}>{() => null}</Async></Panel> : (
              <>
                {shown === 'details' && (x?.enquiry ? <DetailsSummary e={x.enquiry} /> : <DetailsForm onCreated={(eid) => nav(`/platform/onboarding/${eid}`, { replace: true })} />)}
                {shown === 'agreement' && x?.enquiry && (x.steps[1].done ? <AgreementSummary e={x.enquiry} /> : <AgreementForm e={x.enquiry} onDone={refresh} />)}
                {shown === 'workspace' && x?.enquiry && (x.university ? <WorkspaceSummary u={x.university} /> : <WorkspaceForm e={x.enquiry} isAdmin={isAdmin} onDone={refresh} />)}
                {shown === 'admin' && x?.university && <AdminStep u={x.university} e={x.enquiry} onDone={refresh} />}
                {shown === 'live' && x?.university && <GoLiveStep u={x.university} isAdmin={isAdmin} onDone={refresh} />}
                {shown === 'done' && x && <LivePanel x={x} />}
              </>
            )}

            {x && isAdmin && (
              <section className="flex flex-col gap-3 rounded-xl border border-danger/25 bg-danger-soft/40 p-4 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <h2 className="text-[13.5px] font-semibold text-ink">Delete this onboarding</h2>
                  <p className="text-[12.5px] text-muted">{x.university_id ? 'Removes the workspace and everything in it, and optionally the enquiry.' : 'Removes the enquiry and its notes. Nothing else has been created yet.'}</p>
                </div>
                <Button variant="danger" size="sm" icon={<Trash2 size={14} />} onClick={() => setDeleting(true)}>Delete</Button>
              </section>
            )}
          </div>
        </div>
      )}
      {x && deleting && <DeleteOnboarding item={x} open onClose={() => setDeleting(false)} onDeleted={() => nav('/platform/onboarding')} />}
    </div>
  );
}

function StepCard({ title, lede, children, footer }: { title: string; lede: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <section className="rounded-xl border border-line bg-surface shadow-card">
      <header className="border-b border-line px-6 py-4">
        <h2 className="text-[17px] font-semibold text-ink">{title}</h2>
        <p className="mt-0.5 text-[13px] text-muted">{lede}</p>
      </header>
      <div className="px-6 py-5">{children}</div>
      {footer && <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-sunken/40 px-6 py-3.5">{footer}</footer>}
    </section>
  );
}
const SectionLabel = ({ children }: { children: ReactNode }) => <h3 className="mb-3 text-[12px] font-semibold uppercase tracking-wide text-faint">{children}</h3>;

/* ---- step 1 */
function DetailsForm({ onCreated }: { onCreated: (id: number) => void }) {
  const toast = useToast();
  const opts = useApi<{ institution_types: string[]; population_bands: string[] }>('/public/enquiry-options');
  const [f, setF] = useState({ university_name: '', institution_type: '', student_population: '', location: '', official_website: '',
    contact_name: '', contact_designation: '', contact_email: '', contact_phone: '', additional_information: '' });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const ready = f.university_name.trim().length >= 3 && f.institution_type && f.student_population && f.location.trim().length >= 2
    && f.contact_name.trim().length >= 2 && f.contact_designation.trim().length >= 2 && /\S+@\S+\.\S+/.test(f.contact_email);
  const save = async () => {
    setBusy(true);
    try {
      const body = Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v.trim() || null]));
      const e = await api.post<EnquiryDetail>('/platform/enquiries', body);
      toast('Saved. Now choose their plan.');
      onCreated(e.id);
    } catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(false); }
  };
  return (
    <StepCard title="Who is joining?" lede="The basics about the university and the person you're dealing with. You can change these later."
      footer={<Button variant="primary" disabled={!ready} loading={busy} onClick={save} icon={<ArrowRight size={14} />}>Save and continue</Button>}>
      <SectionLabel>University</SectionLabel>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="University name" required className="sm:col-span-2"><Input value={f.university_name} onChange={set('university_name')} placeholder="e.g. Coastal University of Science" /></Field>
        <Field label="Type" required><Select value={f.institution_type} onChange={set('institution_type')}><option value="">Choose…</option>{opts.data?.institution_types.map((t) => <option key={t}>{t}</option>)}</Select></Field>
        <Field label="Number of students" required><Select value={f.student_population} onChange={set('student_population')}><option value="">Choose…</option>{opts.data?.population_bands.map((t) => <option key={t}>{t}</option>)}</Select></Field>
        <Field label="City and state" required><Input value={f.location} onChange={set('location')} placeholder="e.g. Mangaluru, Karnataka" /></Field>
        <Field label="Website"><Input value={f.official_website} onChange={set('official_website')} placeholder="https://" /></Field>
      </div>
      <div className="my-6 border-t border-line" />
      <SectionLabel>Main contact</SectionLabel>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name" required><Input value={f.contact_name} onChange={set('contact_name')} /></Field>
        <Field label="Designation" required><Input value={f.contact_designation} onChange={set('contact_designation')} placeholder="e.g. Registrar" /></Field>
        <Field label="Official email" required hint="We use its domain for their workspace later."><Input type="email" value={f.contact_email} onChange={set('contact_email')} placeholder="name@university.edu.in" /></Field>
        <Field label="Phone"><Input value={f.contact_phone} onChange={set('contact_phone')} /></Field>
        <Field label="Notes" className="sm:col-span-2"><Textarea value={f.additional_information} onChange={set('additional_information')} placeholder="Anything worth remembering (optional)" className="min-h-[64px]" /></Field>
      </div>
    </StepCard>
  );
}
function DetailsSummary({ e }: { e: EnquiryDetail }) {
  return (
    <StepCard title="University details" lede={<>Reference {e.reference} · added {relTime(e.created_at)}. <Link className="link" to={`/platform/enquiries/${e.id}`}>Open full enquiry & notes</Link></>}>
      <KeyValues items={[['University', e.university_name], ['Type', e.institution_type], ['Students', e.student_population], ['Location', e.location],
        ['Contact', `${e.contact_name}, ${e.contact_designation}`], ['Email', e.contact_email], ['Phone', e.contact_phone || '—'], ['Website', e.official_website || '—']]} />
    </StepCard>
  );
}

/* ---- step 2 */
function ModulePicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="grid gap-2.5 sm:grid-cols-2">
      {Object.entries(MODULES).map(([k, m]) => {
        const on = value.includes(k);
        return (
          <button key={k} type="button" aria-pressed={on} onClick={() => onChange(on ? value.filter((v) => v !== k) : [...value, k])}
            className={cx('flex items-start gap-3 rounded-lg border p-3 text-left transition', on ? 'border-forest bg-forest-soft/60' : 'border-line hover:border-forest/40')}>
            <span className={cx('mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md border', on ? 'border-forest bg-forest text-on-forest' : 'border-line-strong bg-surface')}>{on && <Check size={12} strokeWidth={3} />}</span>
            <span><span className="block text-[13.5px] font-semibold text-ink">{m.short}</span><span className="block text-[12px] leading-snug text-muted">{m.summary}</span></span>
          </button>
        );
      })}
    </div>
  );
}
function AgreementForm({ e, onDone }: { e: EnquiryDetail; onDone: () => void }) {
  const toast = useToast();
  const [mods, setMods] = useState<string[]>(e.agreed_modules?.length ? e.agreed_modules : e.requested_modules?.length ? e.requested_modules : Object.keys(MODULES));
  const [ref, setRef] = useState(e.agreement_reference || '');
  const [notes, setNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api.post(`/platform/enquiries/${e.id}/approve`, { reference: ref || null, agreed_modules: mods, notes: notes || null }); toast('Plan approved'); onDone(); }
    catch (er) { toast(errorMessage(er), 'error'); } finally { setBusy(false); }
  };
  return (
    <StepCard title="What did they sign up for?" lede="Tick the features in their agreement. Only these will be switched on in their workspace."
      footer={<><span className="mr-auto text-[12.5px] text-muted">{mods.length} of 6 selected</span><Button variant="primary" disabled={!mods.length} loading={busy} onClick={save} icon={<Check size={14} />}>Approve and continue</Button></>}>
      <ModulePicker value={mods} onChange={setMods} />
      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <Field label="Agreement reference" hint="Leave empty and we'll create one, e.g. Instella-SA-2026-0007."><Input value={ref} onChange={(ev) => setRef(ev.target.value)} placeholder="Optional" /></Field>
        <Field label="Notes"><Input value={notes} onChange={(ev) => setNotes(ev.target.value)} placeholder="e.g. 1-year contract, starts July" /></Field>
      </div>
    </StepCard>
  );
}
function AgreementSummary({ e }: { e: EnquiryDetail }) {
  return (
    <StepCard title="Plan & agreement" lede={`Approved · reference ${e.agreement_reference || '—'}`}>
      <div className="flex flex-wrap gap-1.5">{e.agreed_modules.map((m) => <Badge key={m} tone="forest">{MODULES[m]?.short || m}</Badge>)}</div>
    </StepCard>
  );
}

/* ---- step 3 */
function WorkspaceForm({ e, isAdmin, onDone }: { e: EnquiryDetail; isAdmin: boolean; onDone: () => void }) {
  const toast = useToast();
  const { me } = useAuth();
  const team = useApi<PlatformEmployee[]>('/platform/employees');
  const [f, setF] = useState({ short_name: initialsOf(e.university_name), slug: slugify(e.university_name), domain: e.contact_email.split('@')[1] || '', employee: '' });
  const [busy, setBusy] = useState(false);
  const active = team.data?.filter((t) => t.is_active) || [];
  const employee = f.employee || String(active.find((t) => t.id === me?.id)?.id || active[0]?.id || '');
  const ready = f.short_name.trim().length >= 2 && /^[a-z0-9][a-z0-9-]{1,78}$/.test(f.slug) && employee;
  if (!isAdmin) return (
    <StepCard title="Create their workspace" lede="This step needs a super administrator.">
      <Notice tone="attention" title="Ask a super administrator to continue">The plan is approved. A super administrator creates the workspace from this page.</Notice>
    </StepCard>
  );
  const save = async () => {
    setBusy(true);
    try {
      await api.post(`/platform/enquiries/${e.id}/create-tenant`, { short_name: f.short_name.trim(), slug: f.slug, domains: f.domain ? [f.domain.trim()] : [], primary_employee_id: Number(employee) });
      toast('Workspace created'); onDone();
    } catch (er) { toast(errorMessage(er), 'error'); } finally { setBusy(false); }
  };
  return (
    <StepCard title="Create their workspace" lede="Their own private space on Instella. We've filled this in from what you entered, so just check it."
      footer={<Button variant="primary" disabled={!ready} loading={busy} onClick={save} icon={<Building2 size={14} />}>Create workspace</Button>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Short name" hint="Shown in their sidebar, e.g. REVA."><Input value={f.short_name} onChange={(ev) => setF({ ...f, short_name: ev.target.value })} /></Field>
        <Field label="Workspace ID" hint="Lowercase letters, numbers and hyphens. Must be unique."><Input value={f.slug} onChange={(ev) => setF({ ...f, slug: slugify(ev.target.value) })} /></Field>
        <Field label="Email domain" hint="Only people with this email ending can be invited."><Input value={f.domain} onChange={(ev) => setF({ ...f, domain: ev.target.value })} placeholder="university.edu.in" /></Field>
        <Field label="Their Instella contact" hint="Your team member who looks after them."><Select value={employee} onChange={(ev) => setF({ ...f, employee: ev.target.value })}>{active.map((t) => <option key={t.id} value={t.id}>{t.full_name}{t.id === me?.id ? ' (you)' : ''}</option>)}</Select></Field>
      </div>
      <div className="mt-5 rounded-lg bg-sunken/60 p-3.5 text-[12.5px] text-muted">
        We also set up sensible defaults for them: early-warning rules, a recommendations catalogue and a 75% attendance rule. They can change all of it.
      </div>
    </StepCard>
  );
}
function WorkspaceSummary({ u }: { u: UniversityDetail }) {
  return (
    <StepCard title="Workspace" lede={<>Created {relTime(u.created_at)}. <Link className="link" to={`/platform/universities/${u.id}`}>Open its settings</Link></>}>
      <KeyValues items={[['Name', u.name], ['Short name', u.short_name], ['Workspace ID', u.slug], ['Email domain', u.domains.map((d) => d.domain).join(', ') || '—'],
        ['Instella contact', u.primary_employee?.full_name || '—'], ['Status', <StatusBadge status={u.status} />]]} />
    </StepCard>
  );
}

/* ---- step 4 */
function AdminStep({ u, e, onDone }: { u: UniversityDetail; e: EnquiryDetail | null; onDone: () => void }) {
  const toast = useToast();
  const domain = u.domains[0]?.domain;
  const contactFits = !!e && (!domain || e.contact_email.toLowerCase().endsWith(`@${domain}`));
  const [f, setF] = useState({ full_name: contactFits ? e!.contact_name : '', title: contactFits ? e!.contact_designation || '' : '', email: contactFits ? e!.contact_email : '' });
  const [busy, setBusy] = useState(false);
  const [invite, setInvite] = useState<{ email: string; link: string } | null>(null);
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.post<UniversityDetail & { invite_link?: string }>(`/platform/universities/${u.id}/admins`, f);
      toast(`Invitation sent to ${f.email}`);
      setF({ full_name: '', title: '', email: '' });
      // Keep the link on screen until they move on; refreshing now would jump to the next step and lose it.
      if (r.invite_link) setInvite({ email: f.email, link: r.invite_link }); else onDone();
    } catch (er) { toast(errorMessage(er), 'error'); } finally { setBusy(false); }
  };
  if (invite) return <InviteLink invite={invite} onDone={() => { setInvite(null); onDone(); }} />;
  return (
    <StepCard title="Invite their administrator" lede="This person signs in first and then adds their own staff and students. They get an email with a link to set a password."
      footer={<Button variant="primary" disabled={f.full_name.trim().length < 2 || !/\S+@\S+\.\S+/.test(f.email)} loading={busy} onClick={save} icon={<Mail size={14} />}>Send invitation</Button>}>
      {u.admins.length > 0 && (
        <ul className="mb-5 divide-y divide-line rounded-lg border border-line">{u.admins.map((a) => (
          <li key={a.id} className="flex items-center justify-between px-3.5 py-2.5"><span><span className="block font-medium">{a.full_name}</span><span className="text-[12px] text-muted">{a.email}</span></span>
            <StatusBadge status={a.is_verified ? 'active' : 'invited'} label={a.is_verified ? 'Signed in' : 'Invited'} /></li>
        ))}</ul>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name"><Input value={f.full_name} onChange={(ev) => setF({ ...f, full_name: ev.target.value })} /></Field>
        <Field label="Designation"><Input value={f.title} onChange={(ev) => setF({ ...f, title: ev.target.value })} placeholder="e.g. Dean of Academics" /></Field>
        <Field label="Official email" className="sm:col-span-2" hint={domain ? `Must end in @${domain}` : 'Add an email domain to the workspace first.'}><Input type="email" value={f.email} onChange={(ev) => setF({ ...f, email: ev.target.value })} /></Field>
      </div>
    </StepCard>
  );
}

/** Test mode sends no real email, so the one-time sign-in link is shown here to copy and share. */
function InviteLink({ invite, onDone }: { invite: { email: string; link: string }; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(invite.link); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { /* clipboard blocked: the link is selectable below */ }
  };
  return (
    <StepCard title="Invitation ready" lede={`Send this sign-in link to ${invite.email}. They open it, set a password and they're in.`}
      footer={<Button variant="primary" onClick={onDone} icon={<ArrowRight size={14} />}>Continue to Go live</Button>}>
      <div className="flex flex-col gap-2 sm:flex-row">
        <Input readOnly value={invite.link} onFocus={(e) => e.currentTarget.select()} aria-label="Invitation link" className="font-mono text-[12px]" />
        <Button onClick={copy} icon={copied ? <Check size={14} /> : <Copy size={14} />}>{copied ? 'Copied' : 'Copy link'}</Button>
      </div>
      <Notice tone="info" title="Test mode">No real email is sent while testing, so this is the only copy of the link. It works once and expires after a few days. With email set up, it goes straight to their inbox instead.</Notice>
    </StepCard>
  );
}

/* ---- step 5 */
function GoLiveStep({ u, isAdmin, onDone }: { u: UniversityDetail; isAdmin: boolean; onDone: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try { await api.post(`/platform/universities/${u.id}/status`, { status: 'active' }); toast(`${u.name} is live`); onDone(); }
    catch (er) { toast(errorMessage(er), 'error'); } finally { setBusy(false); }
  };
  return (
    <StepCard title="Ready to go live?" lede="Going live lets everyone invited at this university sign in. You can suspend it later if needed."
      footer={isAdmin ? <Button variant="primary" disabled={!u.readiness.ready} loading={busy} onClick={go} icon={<Rocket size={14} />}>Go live now</Button> : <span className="text-[12.5px] text-muted">A super administrator switches the workspace on.</span>}>
      <ul className="space-y-2.5">{u.readiness.checks.map((c) => (
        <li key={c.key} className="flex items-center gap-3 rounded-lg border border-line px-3.5 py-2.5 text-[13.5px]">
          <span className={cx('flex h-6 w-6 items-center justify-center rounded-full', c.done ? 'bg-forest text-on-forest' : 'bg-bronze-soft text-bronze')}>{c.done ? <Check size={13} strokeWidth={3} /> : '!'}</span>
          <span className={c.done ? 'text-ink' : 'font-medium text-bronze'}>{c.label}</span>
        </li>))}</ul>
    </StepCard>
  );
}

function LivePanel({ x }: { x: OnboardingItem }) {
  return (
    <section className="rounded-xl border border-forest/30 bg-forest-soft/50 p-8 text-center shadow-card">
      <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-forest text-on-forest"><PartyPopper size={26} /></span>
      <h2 className="mt-4 text-[20px] font-semibold text-ink">{x.name} is live</h2>
      <p className="mx-auto mt-1 max-w-md text-[13.5px] text-muted">Their administrator signs in with their invitation link and starts adding staff and students.</p>
      <div className="mt-5 flex flex-wrap justify-center gap-2">
        {x.university_id && <Link to={`/platform/universities/${x.university_id}`}><Button variant="primary" icon={<Building2 size={14} />}>Open university</Button></Link>}
        <Link to="/platform/onboarding/new"><Button variant="ghost" icon={<Plus size={14} />}>Onboard another</Button></Link>
      </div>
    </section>
  );
}
