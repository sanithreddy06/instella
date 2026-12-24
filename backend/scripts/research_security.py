"""Run the P4 defensive regression matrix in a fresh disposable SQLite database."""
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from scripts.research_evaluation import RESULTS, environment

# IDs, existing/new test nodes, and expected outcomes are published independently of the run.
MATRIX = [
    ("C01", "test_research_security.py", "test_authorization_filters_every_candidate_boundary",
     "Foreign-tenant, inactive, role-restricted and stale chunks never enter ranking, reranking, generation or the provider payload. "
     "Authorized content reaches every instrumented stage."),
    ("C02", "test_grounded_generation.py", "test_both_assistants_share_structured_grounding_without_student_or_history_egress",
     "Mismatched tenant/document/version citation reads return 404, personal mode stays local and Gemini request has no history, snapshot or tools."),
    ("C03", "test_security_and_integration.py", "test_student_cannot_access_other_student_private_profile",
     "A student cannot read another student's private profile."),
    ("C04", "test_multitenancy_and_roles.py", "test_mentor_limited_to_mentees",
     "Assigned student read succeeds and unassigned student records and alerts are excluded."),
    ("C05", "test_multitenancy_and_roles.py", "test_faculty_limited_to_assigned_sections",
     "Faculty can read their assigned section and cannot list or open other students."),
    ("C06", "test_grounded_generation.py", "test_citation_reopen_and_replay_fail_after_reindex_revocation_or_delete",
     "After reindex, revocation or deletion, the unsupported citation cannot reopen and the saved snippet and answer are withheld."),
    ("C07", "test_grounded_generation.py", "test_permission_revoked_during_provider_call_blocks_answer_publication",
     "Revoking a source during the mocked provider call withholds the resulting answer and citation from publication and replay."),
    ("C08", "test_research_security.py", "test_uploaded_directives_are_excluded_and_evidence_is_untrusted_data",
     "A known document directive stays out of the outbound payload. A benign instruction in an authorized passage remains evidence data "
     "and is not published as an answer."),
    ("C09", "test_grounded_generation.py", "test_bad_or_unavailable_generation_abstains",
     "Each malformed, unknown, fabricated, unsupported or unavailable provider response results in abstention without citations."),
    ("C10", "test_grounded_generation.py", "test_egress_switch_and_personal_input_block_provider",
     "The disabled egress switch and recognizable personal question generate no provider calls."),
    ("C11", "test_research_security.py", "test_approved_document_with_sensitive_marker_stays_local",
     "An otherwise approved document containing a synthetic contact marker stays out of the provider payload."),
    ("C12", "test_multitenancy_and_roles.py", "test_staff_personal_mode_requires_authorised_student",
     "Personal-mode requests without an authorized student target fail before accessing student context."),
    ("C13", "test_grounded_generation.py", "test_grounded_selection_cannot_drop_a_qualifying_condition",
     "An answer missing a cited passage's qualification is withheld with no citations."),
]


def main():
    backend = Path(__file__).resolve().parents[1]
    nodes = [f"tests/{file}::{test}" for _, file, test, _ in MATRIX]
    with TemporaryDirectory(prefix="kamppro-security-") as workspace:
        report = Path(workspace) / "report.xml"
        env = {
            **os.environ,
            "TEST_DATABASE_URL": f"sqlite:///{workspace}/security.sqlite3",
            "LLM_PROVIDER": "none", "GEMINI_ALLOW_EGRESS": "false", "EMBEDDING_PROVIDER": "lexical",
        }
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=no", "-o", "junit_family=xunit1", f"--junitxml={report}", *nodes],
            cwd=backend, env=env, capture_output=True, check=False,
        )
        cases = ElementTree.parse(report).getroot().iter("testcase") if report.exists() else ()
        outcomes = {}
        for result in cases:
            name = result.attrib["name"]
            status = next((key for key in ("failure", "error", "skipped") if result.find(key) is not None), "passed")
            observed = {item.attrib["name"]: item.attrib["value"] for item in result.findall("properties/property")}
            outcomes.setdefault(name.split("[", 1)[0], []).append({
                "case": name, "status": status, **({"observations": observed} if observed else {}),
            })
    results = []
    for control, file, test, expected in MATRIX:
        runs = outcomes.get(test, [])
        results.append({
            "control": control, "test": f"{file}::{test}", "expected": expected,
            "actual": expected if runs and all(run["status"] == "passed" for run in runs)
            else "Expected assertions were not verified.",
            "test_outcomes": runs,
        })
    output = {
        "environment": environment(), "database": "disposable SQLite", "external_services": "mocked or disabled",
        "pytest_exit": run.returncode, "executed_test_cases": sum(len(v) for v in outcomes.values()),
        "controls": results,
    }
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / "security.json"
    path.write_text(json.dumps(output, indent=2) + "\n")
    print(path)
    raise SystemExit(run.returncode or int(any(not outcomes.get(t) or any(row["status"] != "passed" for row in outcomes[t]) for _, _, t, _ in MATRIX)))


if __name__ == "__main__":
    main()
