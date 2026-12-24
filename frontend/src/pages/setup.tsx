/**
 * Smart Setup (university admin): drop departments, subjects, teachers and students in one go.
 * `/imports/smart-setup/preview` recognises each file and plans everything without saving; `/execute` saves it all
 * in one transaction. Departments are matched by code, name or acronym; mentors are allocated per department.
 */
import { DragEvent, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Building2, CheckCircle2, Download, FileSpreadsheet, GraduationCap, HeartHandshake, Plus, Upload, Users, Wand2, X } from 'lucide-react';
import { api, errorMessage } from '../lib/api';
import { PageHeader } from '../components/shell';
import { Badge, Button, Checkbox, cx, Panel, useToast } from '../components/ui';

interface Plan {
  files: { source: string; detected: 'students' | 'teachers' | 'subjects' | 'departments' | null; rows: number }[];
  unrecognised: string[];
  departments: { matched: string[]; create: { code: string; name: string }[] };
  subjects: { create: number; update: number };
  teachers: { create: number; update: number; mentors: number; faculty: number };
  students: { create: number; update: number };
  mentors: { assigned: number; unassigned: number; departments: { department: string; students: number; assigned: number; unassigned: number; mentors: number; per_mentor: { name: string; mentees: number }[] }[] };
  errors: { source: string; row: number; message: string }[];
  error_count: number;
  ready: boolean;
}

const KIND: Record<string, { label: string; icon: JSX.Element; cls: string }> = {
  departments: { label: 'Departments', icon: <Building2 size={13} />, cls: 'bg-violet-soft text-violet' },
  subjects: { label: 'Subjects', icon: <FileSpreadsheet size={13} />, cls: 'bg-info-soft text-info' },
  teachers: { label: 'Teachers', icon: <Users size={13} />, cls: 'bg-bronze-soft text-bronze' },
  students: { label: 'Students', icon: <GraduationCap size={13} />, cls: 'bg-forest-soft text-forest' },
};

function Count({ icon, label, n, sub, tone }: { icon: JSX.Element; label: string; n: number; sub: string; tone: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4 shadow-card">
      <span className={cx('flex h-9 w-9 items-center justify-center rounded-lg', tone)}>{icon}</span>
      <div className="mt-3 text-[26px] font-semibold leading-none text-ink tnum">{n}</div>
      <div className="mt-1.5 text-[13.5px] font-semibold text-ink">{label}</div>
      <div className="text-[12px] text-muted">{sub}</div>
    </div>
  );
}

export function SmartSetupPage() {
  const toast = useToast();
  const [files, setFiles] = useState<File[]>([]);
  const [createDepts, setCreateDepts] = useState(true);
  const [allocate, setAllocate] = useState(true);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [done, setDone] = useState<Plan | null>(null);
  const [busy, setBusy] = useState<'preview' | 'execute' | null>(null);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const add = (list: FileList | null) => {
    if (!list) return;
    const ok = Array.from(list).filter((f) => /\.(csv|xlsx|xlsm|json)$/i.test(f.name));
    if (ok.length < list.length) toast('Only CSV, Excel (.xlsx) and JSON files are supported', 'error');
    setFiles((cur) => [...cur.filter((c) => !ok.some((o) => o.name === c.name)), ...ok].slice(0, 10));
    setPlan(null); setDone(null);
  };
  const form = () => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    fd.append('create_departments', String(createDepts));
    fd.append('allocate_mentors', String(allocate));
    return fd;
  };
  const preview = async () => {
    setBusy('preview');
    try { setPlan(await api.post<Plan>('/imports/smart-setup/preview', form())); }
    catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(null); }
  };
  const execute = async () => {
    setBusy('execute');
    try { const r = await api.post<Plan>('/imports/smart-setup/execute', form()); setDone(r); setPlan(null); toast('Everything is imported'); }
    catch (e) { toast(errorMessage(e), 'error'); } finally { setBusy(null); }
  };
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); };

  return (
    <div>
      <PageHeader title="Set up your university" lede="Upload departments, subjects, teachers and students together. Instella recognises each file, links everyone to the right department and assigns mentors. You check everything before it's saved."
        actions={<Button icon={<Download size={14} />} onClick={() => api.download('/imports/smart-setup/template', 'instella_setup_template.xlsx')}>Download template</Button>} />

      {done ? (
        <section className="rounded-2xl border border-forest/30 bg-forest-soft/40 p-8 text-center shadow-card">
          <CheckCircle2 size={44} className="mx-auto text-forest" />
          <h2 className="mt-3 text-[20px] font-semibold text-ink">Your university is set up</h2>
          <p className="mx-auto mt-1 max-w-lg text-[13.5px] text-muted">
            {done.departments.create.length} new department{done.departments.create.length === 1 ? '' : 's'} · {done.subjects.create + done.subjects.update} subjects ·{' '}
            {done.teachers.create} new and {done.teachers.update} updated teachers · {done.students.create} new and {done.students.update} updated students · {done.mentors.assigned} mentor assignments.
          </p>
          <p className="mx-auto mt-2 max-w-lg text-[12.5px] text-muted">Teachers were sent invitations. Students can be sent theirs from People (Get invite link).</p>
          <div className="mt-5 flex flex-wrap justify-center gap-2">
            <Link to="/app/people"><Button variant="primary" icon={<Users size={14} />}>See people</Button></Link>
            <Link to="/app/students"><Button icon={<GraduationCap size={14} />}>See students</Button></Link>
            <Button variant="ghost" icon={<Plus size={14} />} onClick={() => { setDone(null); setFiles([]); }}>Upload more</Button>
          </div>
        </section>
      ) : (
        <div className="space-y-6">
          {/* 1. files */}
          <section className="rounded-2xl border border-line bg-surface p-5 shadow-card">
            <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={onDrop}
              onClick={() => input.current?.click()} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') input.current?.click(); }}
              className={cx('flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition',
                drag ? 'border-forest bg-forest-soft/50' : 'border-line-strong hover:border-forest/50 hover:bg-sunken/40')}>
              <Upload size={30} className="text-forest" />
              <p className="mt-2 text-[15px] font-semibold text-ink">Drop your files here, or click to choose</p>
              <p className="mt-1 max-w-lg text-[12.5px] text-muted">CSV, Excel (.xlsx, every sheet is read) or JSON. Any order, any number of files up to 10. Column names can be your own; common ones like "Emp ID", "Branch" or "Sem" are understood.</p>
              <input ref={input} type="file" multiple accept=".csv,.xlsx,.xlsm,.json" className="hidden" onChange={(e) => { add(e.target.files); e.target.value = ''; }} />
            </div>
            {!!files.length && (
              <div className="mt-4 flex flex-wrap gap-2">
                {files.map((f) => {
                  const det = plan?.files.filter((x) => x.source === f.name || x.source.startsWith(`${f.name} ›`));
                  return (
                    <span key={f.name} className="inline-flex items-center gap-2 rounded-full border border-line bg-paper py-1 pl-3 pr-1.5 text-[12.5px] text-ink">
                      <FileSpreadsheet size={14} className="text-muted" />{f.name}
                      {det?.map((d) => d.detected
                        ? <span key={d.source} className={cx('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold', KIND[d.detected].cls)}>{KIND[d.detected].icon}{KIND[d.detected].label} · {d.rows}</span>
                        : <span key={d.source} className="rounded-full bg-danger-soft px-2 py-0.5 text-[11px] font-semibold text-danger">Not recognised</span>)}
                      <button type="button" aria-label={`Remove ${f.name}`} onClick={() => { setFiles((c) => c.filter((x) => x !== f)); setPlan(null); }} className="rounded-full p-0.5 text-faint hover:bg-sunken hover:text-ink"><X size={13} /></button>
                    </span>
                  );
                })}
              </div>
            )}
            <div className="mt-4 flex flex-col gap-3 border-t border-line pt-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-wrap gap-x-6 gap-y-2">
                <Checkbox checked={createDepts} onChange={(v) => { setCreateDepts(v); setPlan(null); }} label="Create departments that don't exist yet" />
                <Checkbox checked={allocate} onChange={(v) => { setAllocate(v); setPlan(null); }} label="Assign mentors automatically" description="Within each student's own department, shared evenly" />
              </div>
              <Button variant="primary" disabled={!files.length} loading={busy === 'preview'} onClick={preview} icon={<Wand2 size={15} />}>Check my files</Button>
            </div>
          </section>

          {/* 2. preview */}
          {plan && (
            <div className="kp-rise space-y-6">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Count icon={<Building2 size={18} />} tone="bg-violet-soft text-violet" label="Departments" n={plan.departments.matched.length + plan.departments.create.length}
                  sub={`${plan.departments.matched.length} matched · ${plan.departments.create.length} new`} />
                <Count icon={<FileSpreadsheet size={18} />} tone="bg-info-soft text-info" label="Subjects" n={plan.subjects.create + plan.subjects.update} sub={`${plan.subjects.create} new · ${plan.subjects.update} updated`} />
                <Count icon={<Users size={18} />} tone="bg-bronze-soft text-bronze" label="Teachers" n={plan.teachers.create + plan.teachers.update} sub={`${plan.teachers.mentors} mentors · ${plan.teachers.faculty} faculty`} />
                <Count icon={<GraduationCap size={18} />} tone="bg-forest-soft text-forest" label="Students" n={plan.students.create + plan.students.update} sub={`${plan.students.create} new · ${plan.students.update} updated`} />
              </div>

              <div className="grid items-start gap-6 lg:grid-cols-2">
                <Panel title="Departments" description="How the department names in your files were understood">
                  {plan.departments.create.length > 0 && (
                    <div className="mb-3">
                      <p className="mb-1.5 text-[12px] font-semibold uppercase tracking-wide text-faint">Will be created</p>
                      <div className="flex flex-wrap gap-1.5">{plan.departments.create.map((d) => <Badge key={d.code} tone="bronze">+ {d.name} ({d.code})</Badge>)}</div>
                    </div>
                  )}
                  <p className="mb-1.5 text-[12px] font-semibold uppercase tracking-wide text-faint">Matched to existing</p>
                  <div className="flex flex-wrap gap-1.5">{plan.departments.matched.length ? plan.departments.matched.map((d) => <Badge key={d} tone="forest">✓ {d}</Badge>) : <span className="text-[12.5px] text-muted">None</span>}</div>
                </Panel>
                <Panel title={<span className="flex items-center gap-2"><HeartHandshake size={16} className="text-forest" />Mentor allocation</span>}
                  description={allocate ? `${plan.mentors.assigned} students will get a mentor${plan.mentors.unassigned ? `, ${plan.mentors.unassigned} need a mentor in their department first` : ''}.` : 'Turned off'} padded={false}>
                  {allocate && plan.mentors.departments.length ? (
                    <ul className="divide-y divide-line">{plan.mentors.departments.map((d) => (
                      <li key={d.department} className="px-5 py-3">
                        <div className="flex justify-between text-[13.5px]"><span className="font-semibold text-ink">{d.department}</span>
                          <span className={d.unassigned ? 'font-medium text-bronze' : 'text-muted'}>{d.assigned} assigned{d.unassigned ? ` · ${d.unassigned} without mentor` : ''}</span></div>
                        <div className="mt-1.5 flex flex-wrap gap-1.5">{d.per_mentor.map((m) => <span key={m.name} className="rounded-full bg-sunken px-2 py-0.5 text-[11.5px] text-muted">{m.name} · {m.mentees}</span>)}
                          {!d.mentors && <span className="text-[12px] text-bronze">No mentors in this department yet. Add teachers with role "mentor".</span>}</div>
                      </li>
                    ))}</ul>
                  ) : <p className="px-5 py-4 text-[13px] text-muted">{allocate ? 'No students to assign.' : 'Students keep their current mentors.'}</p>}
                </Panel>
              </div>

              {plan.error_count > 0 && (
                <Panel title={<span className="flex items-center gap-2"><AlertTriangle size={16} className="text-bronze" />{plan.error_count} row{plan.error_count === 1 ? '' : 's'} will be skipped</span>}
                  description="Everything else can still be imported. Fix these rows and upload again any time; existing records are updated, not duplicated." padded={false}>
                  <ul className="max-h-64 divide-y divide-line overflow-y-auto">{plan.errors.map((e, i) => (
                    <li key={i} className="flex gap-3 px-5 py-2 text-[13px]"><span className="w-40 shrink-0 truncate text-muted">{e.source}{e.row ? ` · row ${e.row}` : ''}</span><span className="text-ink">{e.message}</span></li>
                  ))}</ul>
                </Panel>
              )}
              {plan.unrecognised.length > 0 && <p className="text-[12.5px] text-bronze">Not recognised: {plan.unrecognised.join(', ')}. Use the template's column names (e.g. usn, employee_id, course_code).</p>}

              <div className="flex flex-col items-center gap-2 rounded-2xl border border-line bg-surface p-5 text-center shadow-card sm:flex-row sm:justify-between sm:text-left">
                <p className="text-[13.5px] text-muted">Nothing has been saved yet. Importing saves everything at once, or nothing if something goes wrong.</p>
                <Button variant="primary" disabled={!plan.ready} loading={busy === 'execute'} onClick={execute} icon={<CheckCircle2 size={15} />}>Import everything</Button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
