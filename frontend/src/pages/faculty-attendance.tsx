import { useState } from 'react';
import { Button, Dialog, Field, Input, Select } from '../components/ui';
import { api, errorMessage } from '../lib/api';
import { useApi } from '../lib/useApi';

type Assignment = { id: number; subject: string; code: string; section: string; semester: string; start_date: string | null; end_date: string | null };
type Status = 'PRESENT' | 'ABSENT';
type Register = { version: number; editable: boolean; editable_until: string; students: { id: number; name: string; identifier: string; status: Status | null }[] };
type Session = { class_date: string; slot: string; version: number };

export default function FacultyAttendancePage() {
  const assignments = useApi<{ today: string; assignments: Assignment[] }>('/academics/attendance/assignments');
  const [assignment, setAssignment] = useState('');
  return <div className="space-y-5">
    <header><h1 className="text-2xl font-semibold">Attendance</h1><p className="mt-1 text-sm text-muted">Manage attendance for your assigned classes. Dates and editing deadlines use UTC.</p></header>
    {assignments.loading && <p role="status">Loading teaching assignments…</p>}
    {assignments.error && <p role="alert" className="text-danger">{assignments.error} <Button onClick={assignments.reload}>Retry</Button></p>}
    {assignments.data && <>
      {!assignments.data.assignments.length ? <p>No teaching assignments are available. Contact your university administrator.</p> : <Field label="Assigned class">
        <Select value={assignment} onChange={(e) => setAssignment(e.target.value)}><option value="">Choose a subject, section and semester…</option>
          {assignments.data.assignments.map((a) => <option key={a.id} value={a.id}>{a.code} · {a.subject} · Section {a.section} · {a.semester}</option>)}
        </Select>
      </Field>}
      {assignment && <ClassAttendance key={assignment} assignment={assignments.data.assignments.find((a) => String(a.id) === assignment)!} today={assignments.data.today} />}
    </>}
  </div>;
}

function ClassAttendance({ assignment, today }: { assignment: Assignment; today: string }) {
  const [date, setDate] = useState(today);
  const [slot, setSlot] = useState('1');
  const [target, setTarget] = useState<{ date: string; slot: string } | null>(null);
  const history = useApi<Session[]>(`/academics/attendance/${assignment.id}/sessions`);
  return <>
    <form className="grid gap-3 rounded-lg border border-line bg-surface p-4 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); setTarget({ date, slot: slot.trim().toUpperCase() }); }}>
      <Field label="Class date"><Input type="date" required min={assignment.start_date ?? undefined} max={assignment.end_date && assignment.end_date < today ? assignment.end_date : today} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
      <Field label="Session" hint="Use the same session identifier when reopening a class."><Input required maxLength={32} pattern="[A-Za-z0-9 _-]+" value={slot} onChange={(e) => setSlot(e.target.value)} /></Field>
      <Button type="submit" className="self-center" disabled={!slot.trim()}>Load register</Button>
    </form>
    {history.loading && <p role="status">Loading submitted sessions…</p>}
    {history.error && <p role="alert">{history.error} <Button onClick={history.reload}>Retry history</Button></p>}
    {history.data && <Field label="Previously submitted sessions (latest 100)"><Select value="" onChange={(e) => {
      const session = history.data?.[Number(e.target.value)];
      if (session) { setDate(session.class_date); setSlot(session.slot); setTarget({ date: session.class_date, slot: session.slot }); }
    }}><option value="">{history.data.length ? 'Choose a saved session…' : 'No submitted sessions yet'}</option>{history.data.map((s, i) => <option key={`${s.class_date}-${s.slot}`} value={i}>{s.class_date} · Session {s.slot}</option>)}</Select></Field>}
    {target && <AttendanceRegister key={`${target.date}-${target.slot}`} assignment={assignment} date={target.date} slot={target.slot} onSaved={history.reload} />}
  </>;
}

function AttendanceRegister({ assignment, date, slot, onSaved }: { assignment: Assignment; date: string; slot: string; onSaved: () => Promise<void> }) {
  const register = useApi<Register>(`/academics/attendance/${assignment.id}`, { class_date: date, slot });
  const [draft, setDraft] = useState<Record<number, Status>>({});
  const [search, setSearch] = useState('');
  const [review, setReview] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [failure, setFailure] = useState('');
  const data = register.data;
  const status = (student: Register['students'][number]) => draft[student.id] ?? student.status;
  const present = data?.students.filter((s) => status(s) === 'PRESENT').length ?? 0;
  const absent = data?.students.filter((s) => status(s) === 'ABSENT').length ?? 0;
  const complete = !!data?.students.length && present + absent === data.students.length;
  const bulk = (value: Status) => { setDraft(Object.fromEntries(data!.students.map((s) => [s.id, value]))); setMessage(''); };
  async function save() {
    if (!data) return;
    setBusy(true); setFailure('');
    try {
      const saved = await api.put<Register>(`/academics/attendance/${assignment.id}`, { class_date: date, slot, version: data.version, reason,
        marks: data.students.map((s) => ({ student_id: s.id, status: status(s) })) });
      register.setData(saved); setDraft({}); setReason(''); setReview(false); setMessage('Attendance saved. Changes are recorded in the audit history.'); await onSaved();
    } catch (e) { setFailure(errorMessage(e)); }
    finally { setBusy(false); }
  }
  if (register.loading) return <p role="status">Loading register…</p>;
  if (register.error) return <p role="alert" className="text-danger">{register.error} <Button onClick={register.reload}>Reload register</Button></p>;
  if (!data) return null;
  return <section className="space-y-4 rounded-lg border border-line bg-surface p-4">
    <h2 className="text-lg font-semibold">{assignment.code} · {date} · Session {slot}</h2>
    <p className="text-sm text-muted">{data.version ? `Saved version ${data.version}.` : 'New session.'} Editing deadline: {new Date(data.editable_until).toLocaleString()}.</p>
    {!data.editable && <p role="status">Editing is unavailable. Administrator approval is required for historical corrections; correction requests are not supported here.</p>}
    {message && <p role="status" className="text-forest">{message}</p>}
    {failure && !review && <p role="alert" className="text-danger">{failure}</p>}
    {!data.students.length ? <p>No active students are enrolled in this class.</p> : <>
      <div className="flex flex-wrap items-center gap-2"><Button disabled={!data.editable || busy} onClick={() => bulk('PRESENT')}>Present All</Button><Button disabled={!data.editable || busy} onClick={() => bulk('ABSENT')}>Absent All</Button><span className="text-sm">{present} present · {absent} absent · {data.students.length - present - absent} unmarked</span></div>
      <Field label="Find a student"><Input type="search" placeholder="Name or student identifier" value={search} onChange={(e) => setSearch(e.target.value)} /></Field>
      <div className="max-h-[55vh] overflow-auto"><table className="w-full text-left text-sm"><thead><tr><th className="p-2">Student</th><th className="p-2">Attendance</th></tr></thead><tbody>
        {data.students.filter((s) => `${s.name} ${s.identifier}`.toLowerCase().includes(search.toLowerCase())).map((s) => <tr key={s.id} className="border-t border-line"><td className="p-2">{s.name}<span className="block text-xs text-muted">{s.identifier}</span></td><td className="min-w-32 p-2"><Select aria-label={`Attendance for ${s.name}`} disabled={!data.editable || busy} value={status(s) ?? ''} onChange={(e) => { setDraft({ ...draft, [s.id]: e.target.value as Status }); setMessage(''); }}><option value="" disabled>Unmarked</option><option value="PRESENT">Present</option><option value="ABSENT">Absent</option></Select></td></tr>)}
      </tbody></table></div>
      <Button variant="primary" disabled={!data.editable || !complete || busy} onClick={() => { setFailure(''); setReview(true); }}>Review attendance</Button>
    </>}
    <Dialog open={review} onClose={() => { if (!busy) setReview(false); }} title="Review attendance" description={`${assignment.subject} · Section ${assignment.section} · ${date} · Session ${slot}`} footer={<><Button disabled={busy} onClick={() => setReview(false)}>Back</Button><Button variant="primary" loading={busy} disabled={!complete || (data.version > 0 && reason.trim().length < 5)} onClick={save}>Confirm submission</Button></>}>
      <p>{present} present and {absent} absent out of {data.students.length} students. Confirm the class, session and marks before submitting.</p>
      {data.version > 0 && <Field label="Reason for correction" hint="Required when changing saved attendance (at least five characters)."><Input maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
      {failure && <p role="alert" className="mt-3 text-danger">{failure}</p>}
    </Dialog>
  </section>;
}
