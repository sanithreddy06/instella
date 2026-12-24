import { useApi } from '../lib/useApi';
import { Async, Button, EmptyState, Panel } from './ui';

type Group = 'required' | 'preferred';
type Evidence = 'institution_verified' | 'student_declared' | null;

interface Roadmap {
  target: { title: string; source?: string };
  skills: {
    skill_id: number; skill: string; group: Group; signal: 'exact' | 'related' | 'missing';
    evidence: Evidence; related_skill: string | null; level_gap: boolean; target_level: string | null;
  }[];
  objectives: {
    skill: string; group: Group; reason: string; exercise: string; completion_criteria: string[];
    resources: { title: string; url: string }[];
  }[];
  unknown: { text: string }[];
}

const evidenceLabels = {
  institution_verified: 'Institutionally verified',
  student_declared: 'Student-declared',
};

export function CareerRoadmap({ roleId, jobId, where, onRole, onJobs }: {
  roleId: number; jobId?: string; where: string; onRole: () => void; onJobs: () => void;
}) {
  const roadmap = useApi<Roadmap>('/career/coach/roadmap', {
    role_id: roleId, job_id: jobId, where: jobId ? where || undefined : undefined,
  });
  return (
    <Panel title="Learning roadmap" actions={<div className="flex flex-wrap gap-2">
      {jobId && <Button size="sm" onClick={onRole}>Use selected role</Button>}
      <Button size="sm" variant="quiet" onClick={onJobs}>Choose a live job</Button>
    </div>}>
      <Async state={roadmap}>{(plan) => (
        <div className="space-y-5 text-sm text-ink break-words">
          <h3 className="font-semibold">{plan.target.title}{plan.target.source && <span className="text-muted"> · {plan.target.source}</span>}</h3>
          {plan.skills.length === 0
            ? <EmptyState title="No mapped skills for this target">Choose another role or live job to see learning objectives.</EmptyState>
            : <>
              {(['required', 'preferred'] as const).map((group) => {
                const skills = plan.skills.filter((skill) => skill.group === group);
                return skills.length > 0 && <section key={group}>
                  <h4 className="font-semibold">{group === 'required' ? 'Required skills' : 'Preferred skills'}</h4>
                  <ul className="mt-2 space-y-1 text-muted">
                    {skills.map((skill) => <li key={skill.skill_id}>
                      <strong className="text-ink">{skill.skill}</strong>{' · '}
                      {skill.signal === 'exact' ? 'Exact match' : skill.signal === 'related'
                        ? `Gap · related evidence in ${skill.related_skill}` : 'Missing'}
                      {skill.evidence && ` · ${evidenceLabels[skill.evidence]}`}
                      {skill.level_gap && ` · Below ${skill.target_level} target`}
                    </li>)}
                  </ul>
                </section>;
              })}
              {plan.objectives.length === 0 && <p>All mapped requirements are matched.</p>}
            </>}
          {plan.objectives.length > 0 && <section>
            <h4 className="font-semibold">Learning objectives</h4>
            <ol className="mt-2 list-decimal space-y-4 pl-5">
              {plan.objectives.map((objective) => <li key={`${objective.group}-${objective.skill}`}>
                <p className="font-semibold">{objective.skill} · {objective.group === 'required' ? 'Required' : 'Preferred'}</p>
                <p className="mt-1 text-muted">{objective.reason}</p>
                <p className="mt-1">{objective.exercise}</p>
                <p className="mt-2 font-medium">Completion criteria</p>
                <ul className="list-disc pl-5">{objective.completion_criteria.map((criterion) => <li key={criterion}>{criterion}</li>)}</ul>
                {objective.resources.map((resource) => (
                  <a key={resource.url} href={resource.url} target="_blank" rel="noreferrer noopener" className="mt-2 block text-forest underline">
                    {resource.title}
                  </a>
                ))}
              </li>)}
            </ol>
          </section>}
          {plan.unknown.length > 0 && <section>
            <h4 className="font-semibold">Unmapped requirements</h4>
            <ul className="mt-2 list-disc pl-5 text-muted">{plan.unknown.map(({ text }, index) => <li key={index}>{text}</li>)}</ul>
          </section>}
        </div>
      )}</Async>
    </Panel>
  );
}
