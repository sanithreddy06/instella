"""P5A synthetic longitudinal academic snapshots, generated without student records."""
import hashlib
import json
import math
import random
from dataclasses import asdict, dataclass

from app.models.academic import StudentAssessment, StudentSemesterRecord, SubjectAttendance
from app.models.profile import Student
from app.services.risk_advisory import AcademicSnapshot

SEED = 58231
COHORTS = {
    "train": {"lab01": 600, "lab02": 600, "lab03": 600, "lab04": 600, "lab05": 600},
    "validation": {"lab06": 450, "lab07": 450},
    "test": {"lab08": 400, "lab09": 400, "lab10": 400},
}


@dataclass(frozen=True)
class Example:
    split: str
    cohort: str
    recording_regime: str
    snapshot: AcademicSnapshot
    future_course_failure: int


def bounded(value, low, high):
    return min(high, max(low, value))


def generate(seed: int = SEED) -> list[Example]:
    rng = random.Random(seed)
    examples = []
    for split, cohorts in COHORTS.items():
        for cohort, size in cohorts.items():
            grading_shift = rng.uniform(-0.3, 0.3)
            attendance_shift = rng.uniform(-0.03, 0.03)
            for _ in range(size):
                sparse = rng.random() < 0.31
                preparedness = rng.gauss(0, 1)
                engagement = rng.gauss(0, 1)
                temporary_pressure = rng.gauss(0, 1)
                attendance = []
                if rng.random() >= (0.24 if sparse else 0.04):
                    for _subject in range(3):
                        held = rng.randint(12, 28)
                        proportion = bounded(
                            0.84 + attendance_shift + 0.07 * engagement - 0.035 * temporary_pressure
                            + rng.gauss(0, 0.055), 0.36, 1,
                        )
                        attendance.append((held, round(held * proportion)))
                assessments = []
                if rng.random() >= (0.29 if sparse else 0.05):
                    for _assessment in range(3):
                        marks = bounded(
                            66 + 10 * preparedness + 4 * engagement - 5 * temporary_pressure + rng.gauss(0, 9),
                            8, 100,
                        )
                        assessments.append((100, round(marks, 2)))
                earlier_gpa = bounded(7.1 + 0.72 * preparedness + rng.gauss(0, 0.75), 2, 10)
                later_gpa = bounded(earlier_gpa + 0.32 * preparedness - 0.38 * temporary_pressure
                                    + rng.gauss(0, 0.52), 1, 10)
                backlogs = round(bounded(0.25 - 0.48 * preparedness + rng.gauss(0, 0.55), 0, 4))
                prior = []
                if rng.random() >= (0.32 if sparse else 0.07):
                    prior.append((1, round(earlier_gpa, 2), 0))
                if rng.random() >= (0.22 if sparse else 0.04):
                    prior.append((2, round(later_gpa, 2), backlogs))
                else:
                    prior.append((2, None, None))

                # Generate a separate future outcome from latent drivers and a fresh event.
                # Observed rows, missingness and the legacy alert output never define the label.
                shock = rng.gauss(0, 0.75)
                log_odds = (-1.55 + grading_shift - 0.91 * preparedness - 0.54 * engagement
                            + 0.52 * temporary_pressure + shock
                            + 0.65 * (preparedness < -0.45 and engagement < -0.25))
                failed = int(rng.random() < 1 / (1 + math.exp(-log_odds)))
                examples.append(Example(
                    split, cohort, "sparse" if sparse else "regular", AcademicSnapshot(attendance, assessments, prior), failed,
                ))
    return examples


def digest(examples: list[Example]) -> str:
    content = "\n".join(json.dumps(asdict(example), sort_keys=True, separators=(",", ":")) for example in examples)
    return hashlib.sha256(content.encode()).hexdigest()


def legacy_student(snapshot: AcademicSnapshot) -> Student:
    """Transient ORM fixture for the existing default rules, with no database writes."""
    return Student(
        status="Active", current_semester=3, roll_number="synthetic",
        attendance_percentage=100.0,  # existing model default when no subject rows were recorded
        attendance_records=[SubjectAttendance(total_classes=held, attended_classes=attended)
                            for held, attended in snapshot.attendance],
        assessments=[StudentAssessment(max_marks=maximum, marks_obtained=obtained)
                     for maximum, obtained in snapshot.assessments],
        semester_records=[StudentSemesterRecord(semester_number=term, sgpa=gpa or 0, backlogs_count=backlogs or 0)
                          for term, gpa, backlogs in snapshot.prior_terms if gpa is not None],
        subject_results=[],
    )
