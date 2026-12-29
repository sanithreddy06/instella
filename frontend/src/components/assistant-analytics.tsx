import { Link } from 'react-router-dom';
import { fmtDate } from '../lib/format';
import { Badge } from './ui';

export interface Ranking {
  operation: 'ranking' | 'subjects';
  summary: string;
  comparison?: { code: string; name: string; value: number | null }[];
  metric: string;
  methodology: string;
  limitations: string[];
  items: { student_id: number; name: string; profile_path: string; rank: number; value: number; detail: string }[];
}

export type LiveAnalysis = Ranking | AttentionAnalysis;

interface AttentionAnalysis {
  operation: string;
  methodology: string;
  generated_at?: string;
  limitations: string[];
  counts?: Record<string, number>;
  items: {
    student_id: number; name: string; identifier: string; score: number | null;
    category: string; profile_path: string; recommendation: string; last_updated: string | null;
    indicators: { attendance: number | null; attendance_change?: number | null; cgpa: number | null; sgpa_change: number | null;
      backlogs: number | null; open_alerts: number; open_interventions: number };
    contributions: { factor: string; points: number }[];
    evidence: { factor: string; detail: string; source: string }[];
    limitations: string[];
  }[];
}

export function AnalyticsResults({ analysis }: { analysis: LiveAnalysis }) {
  if ('metric' in analysis) {
    const percent = ['attendance', 'internal'].includes(analysis.metric);
    return <section aria-label="Academic ranking" className="mt-3 space-y-3 text-[13px]">
      <p className="text-muted">{analysis.methodology}</p>
      {analysis.comparison && <dl className="grid gap-2 sm:grid-cols-2">
        {analysis.comparison.map(subject => <div key={subject.code} className="rounded-lg bg-sunken p-3">
          <dt>{subject.code} · {subject.name}</dt>
          <dd className="font-semibold tnum">{subject.value === null ? 'Unavailable' : subject.value.toFixed(2) + (percent ? '%' : '')}</dd>
        </div>)}
      </dl>}
      {!!analysis.items.length && <ol className="max-h-96 divide-y divide-line overflow-auto rounded-lg border border-line">
        {analysis.items.map(row => <li key={row.student_id} className="flex items-center gap-3 p-3">
          <span className="tnum text-muted">#{row.rank}</span>
          <div className="min-w-0 flex-1">
            <Link to={row.profile_path} className="font-semibold text-forest hover:underline">{row.name}</Link>
            <p className="text-xs text-muted">{row.detail}</p>
          </div>
          <strong className="tnum">{row.value.toFixed(analysis.metric === 'backlogs' ? 0 : 2)}{percent && '%'}</strong>
        </li>)}
      </ol>}
      <p className="text-xs text-muted">{analysis.limitations.join(' ')}</p>
    </section>;
  }
  return <section aria-label="Live student analysis" className="mt-3 space-y-3 text-[12.5px]">
    {analysis.operation === 'department' && analysis.counts && <dl className="grid grid-cols-2 gap-2 rounded-lg bg-sunken p-3">
      {Object.entries(analysis.counts).map(([key, value]) => <div key={key}>
        <dt className="text-muted">{key.replace(/_/g, ' ')}</dt><dd className="font-semibold tnum">{value}</dd>
      </div>)}
    </dl>}
    <ol className="space-y-3">
      {analysis.items.map((student, index) => <li key={student.student_id} className="rounded-lg border border-line p-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <Link to={student.profile_path} className="font-semibold text-forest hover:underline">{index + 1}. {student.name}</Link>
            <p className="text-muted">{student.identifier}</p>
          </div>
          <Badge tone={student.category === 'urgent' || student.category === 'high' ? 'danger' : 'neutral'}>
            {student.score === null ? 'Insufficient evidence' : `${student.score}/10 · ${student.category}`}
          </Badge>
        </div>
        <dl className="mt-2 grid grid-cols-2 gap-2 text-muted sm:grid-cols-3">
          <div><dt>Attendance</dt><dd>{student.indicators.attendance === null ? 'Unavailable' : `${student.indicators.attendance}%`}</dd></div>
          <div><dt>Attendance change vs prior term</dt><dd>{student.indicators.attendance_change == null ? 'Unavailable' : `${student.indicators.attendance_change} percentage points`}</dd></div>
          <div><dt>Current CGPA</dt><dd>{student.indicators.cgpa ?? 'Unavailable'}</dd></div>
          <div><dt>SGPA change</dt><dd>{student.indicators.sgpa_change ?? 'Unavailable'}</dd></div>
          <div><dt>Backlogs</dt><dd>{student.indicators.backlogs ?? 'Unavailable'}</dd></div>
          <div><dt>Open alerts</dt><dd>{student.indicators.open_alerts}</dd></div>
          <div><dt>Open interventions</dt><dd>{student.indicators.open_interventions}</dd></div>
        </dl>
        <p className="mt-2 text-ink">{student.recommendation}</p>
        <details className="mt-2">
          <summary className="cursor-pointer font-medium text-forest">Evidence and limitations</summary>
          <ul className="mt-1 list-disc space-y-1 pl-4 text-muted">
            {student.evidence.map((row, i) => <li key={i}>{row.detail}</li>)}
            {student.contributions.map((row) => <li key={row.factor}>{row.factor.replace(/_/g, ' ')} · +{row.points} points</li>)}
            {student.limitations.map((message) => <li key={message}>{message}</li>)}
          </ul>
          <p className="mt-2 text-faint">Latest recorded update {student.last_updated ? fmtDate(student.last_updated, true) : 'unavailable'}</p>
        </details>
      </li>)}
    </ol>
    <details>
      <summary className="cursor-pointer font-medium text-forest">Scoring method and scope</summary>
      <p className="mt-1 text-muted">{analysis.methodology}</p>
      <ul className="mt-1 list-disc pl-4 text-muted">{analysis.limitations.map((message) => <li key={message}>{message}</li>)}</ul>
    </details>
    {analysis.generated_at && <p className="text-faint">Calculated {fmtDate(analysis.generated_at, true)} from authorized records.</p>}
  </section>;
}
