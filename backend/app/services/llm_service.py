"""Personal-record templates, lexical evidence terms and response streaming."""
import asyncio
import re
from typing import Any, AsyncGenerator, Dict, Optional


class LLMService:
    """Local personal-record templates, relevance terms and SSE formatting."""

    INJECTION_PATTERNS = [
        r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
        r"disregard\s+(all\s+)?(system\s+)?prompts",
        r"you\s+are\s+now\s+(dan|jailbroken|unrestricted)",
        r"(print|reveal|show|display)\s+(the\s+)?(system\s+prompt|developer\s+mode|internal\s+rules)",
        r"bypass\s+(safety|security|policy)",
    ]

    @classmethod
    def detect_prompt_injection(cls, text: str) -> bool:
        """Check for known prompt injection and jailbreak signatures."""
        lower = text.lower()
        return any(re.search(pattern, lower) for pattern in cls.INJECTION_PATTERNS)

    _GENERIC_TERMS = {
        "what", "when", "where", "which", "who", "whom", "this", "that", "these", "those", "from", "with", "have",
        "been", "does", "about", "the", "and", "for", "are", "can", "how", "much", "many", "will", "would", "should",
        "could", "there", "their", "your", "you", "our", "into", "regarding", "official", "policy", "policies",
        "rule", "rules", "campus", "university", "college", "please", "tell", "explain", "know", "need", "any",
        "give", "get", "has", "was", "were", "its", "per", "all", "also", "than", "then", "them", "they", "is",
        "describe", "summarize", "again", "must", "might", "required", "one", "ones", "something", "anything", "doing",
    }

    @classmethod
    def content_terms(cls, text: str) -> set:
        return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower()) if t not in cls._GENERIC_TERMS}

    @classmethod
    def personal_response(
        cls,
        query: str,
        student: Optional[Dict[str, Any]],
    ) -> str:
        """Handle Mode B queries: Grounded in authenticated student records."""
        if not student:
            return (
                "**Authentication Required**: No authorized student context is available for this session. "
                "Please sign in with your student credentials to view personal academic, attendance, and career records."
            )

        q_lower = query.lower()
        name = student.get("full_name", "Student")
        srn = student.get("srn", "N/A")
        cgpa = student.get("cgpa", 0.0)
        attendance = student.get("overall_attendance_percentage", 0.0)
        backlogs = student.get("active_backlogs", 0)
        sem = student.get("current_semester", 1)
        role = student.get("target_career_role", "Software Developer")
        score = student.get("readiness_score", 0.0)
        tier = student.get("readiness_tier", "DEVELOPING")

        # Attendance query
        if "attendance" in q_lower:
            subjects = student.get("subject_attendance", [])
            minimum = float(student.get("minimum_attendance_percent") or 75)
            subj_lines = [
                f"- **{s['subject']}**: {s['percentage']}% ({s['attended']}/{s['total']} classes)"
                + ("" if (s["percentage"] or 0) >= minimum else " — below the requirement")
                for s in subjects
            ]
            if attendance >= minimum:
                status_text = f"Your overall attendance meets your university's {minimum:g}% requirement."
            else:
                status_text = (f"Your overall attendance is below your university's {minimum:g}% requirement. "
                               "Your mentor can help you plan how to recover it and explain the condonation policy.")
            return (
                f"### Attendance for {name}\n\n"
                f"- **Overall attendance**: **{attendance}%** (requirement {minimum:g}%)\n"
                f"- **{student.get('term_label', 'Semester')}**: {sem}\n"
                f"- {status_text}\n\n"
                + ("#### By subject\n" + "\n".join(subj_lines) if subj_lines else "")
            )

        # Marks / Academic Progress / CGPA query
        if any(k in q_lower for k in ["cgpa", "sgpa", "marks", "grades", "academic", "backlog", "progress"]):
            records = student.get("recent_academic_records", [])
            rec_lines = [f"- **Semester {r['semester']}**: SGPA {r['sgpa']:.2f} | Cumulative CGPA {r['cgpa']:.2f} | Backlogs: {r['backlogs']}" for r in records]

            backlog_note = (
                "🎉 You have **0 active backlogs** with clear academic standing."
                if backlogs == 0
                else f"⚠️ You have **{backlogs} active backlog(s)**. Dedicated remedial coaching and re-examination scheduling is recommended."
            )

            return (
                f"### Academic Dossier Summary for {name} ({srn})\n\n"
                f"- **Cumulative CGPA**: **{cgpa:.2f} / 10.00**\n"
                f"- **Credits Earned**: {student.get('total_credits', 0)} credits\n"
                f"- **CIA Average**: {student.get('cia_average', 0.0)}%\n"
                f"- **Backlog Status**: {backlog_note}\n\n"
                f"#### Semester-Wise Progression:\n" + "\n".join(rec_lines) + "\n\n"
                "> *Calculated from verified institutional records.*"
            )

        # Risk Alerts query
        if any(k in q_lower for k in ["risk", "alert", "warning", "early warning"]):
            alerts = student.get("active_alerts_detail", [])
            if not alerts:
                return (
                    f"### Early-Warning Status for {name}\n\n"
                    f"Good news! You have **0 active early-warning risk alerts**. "
                    f"Your attendance ({attendance}%), CGPA ({cgpa:.2f}), and internal assessment scores are all within normal university thresholds."
                )
            return (
                f"### Active Early-Warning Alerts for {name}\n\n"
                f"The system has identified **{len(alerts)} active support indicator(s)**:\n\n"
                + "\n".join(alerts) + "\n\n"
                "**Suggested Next Steps**: Schedule an academic counseling session with your assigned mentor to discuss remedial study sessions."
            )

        # Placement / Skill Gaps / Career query
        if any(k in q_lower for k in ["placement", "skill", "gap", "readiness", "career", "job", "role"]):
            matched = student.get("matched_skills", [])
            missing = student.get("missing_skills", [])
            below = student.get("below_proficiency_skills", [])

            return (
                f"### Career & Placement Readiness Dossier for {name}\n\n"
                f"- **Target Benchmark Role**: **{role}**\n"
                f"- **Readiness Score**: **{score}%** ({tier})\n"
                f"- **Mandatory Skills**: {'✅ All Prerequisites Met' if student.get('mandatory_skills_met') else '⚠️ Mandatory Skill Deficit'}\n\n"
                f"#### Competency Gap Breakdown:\n"
                f"- **Matched / Verified Skills ({len(matched)})**: {', '.join(matched) if matched else 'None'}\n"
                f"- **Missing Required Skills ({len(missing)})**: {', '.join(missing) if missing else 'None'}\n"
                f"- **Below Target Proficiency ({len(below)})**: {', '.join(below) if below else 'None'}\n\n"
                f"> *Notice: Placement readiness scores are internal developmental indicators, not employer-certified guarantees.*"
            )

        # Study plan generation query
        if any(k in q_lower for k in ["study plan", "schedule", "routine", "revision"]):
            missing = student.get("missing_skills", [])[:2]
            return (
                f"### Personalized Weekly Study & Upskilling Plan for {name}\n\n"
                f"Crafted using your active metrics (CGPA: {cgpa:.2f}, Attendance: {attendance}%, Target Role: {role}):\n\n"
                f"| Day | Focus Area | Recommended Action | Time Allocation |\n"
                f"| :--- | :--- | :--- | :--- |\n"
                f"| **Monday** | Core Coursework | Review lecture notes & continuous assessment assignments | 2.0 hrs |\n"
                f"| **Tuesday** | Skill Gap Focus | Hands-on coding in **{missing[0] if missing else 'Backend Frameworks'}** | 1.5 hrs |\n"
                f"| **Wednesday** | Remedial & Attendance | Review subjects below the attendance requirement; complete tutorial sheets | 1.5 hrs |\n"
                f"| **Thursday** | Placement Practice | Data Structures & Algorithms practice (LeetCode / HackerRank) | 2.0 hrs |\n"
                f"| **Friday** | Project Development | Build portfolio repository implementing missing competencies | 2.0 hrs |\n"
                f"| **Weekend** | Review & Mock Test | Weekly self-assessment and technical certification modules | 3.0 hrs |\n"
            )

        # General student summary
        recs = student.get("active_recommendations", [])
        return (
            f"### Personal Student Intelligence Dossier for {name} ({srn})\n\n"
            f"- **Program**: {student.get('program')} &bull; Semester {sem} ({student.get('department')})\n"
            f"- **Cumulative CGPA**: **{cgpa:.2f}** &bull; **Overall Attendance**: **{attendance}%**\n"
            f"- **Target Career Role**: **{role}** (Readiness: **{score}%** - {tier})\n"
            f"- **Active Risk Alerts**: {student.get('active_alerts_count', 0)}\n\n"
            f"#### Active Learning & Career Recommendations:\n"
            + ("\n".join(recs) if recs else "- No urgent recommendations pending.") + "\n\n"
            f"You can ask me specific questions such as:\n"
            f"- *\"What is my attendance breakdown?\"*\n"
            f"- *\"What skills am I missing for {role}?\"*\n"
            f"- *\"Generate a personalized study plan for this week.\"*"
        )

    @classmethod
    async def stream_response_tokens(cls, full_content: str) -> AsyncGenerator[str, None]:
        """
        Stream full response in incremental token chunks for Server-Sent Events (SSE).
        Splits text cleanly by words/punctuation with realistic typing intervals.
        """
        words = re.findall(r"\S+|\s+", full_content)
        chunk_size = 4
        for i in range(0, len(words), chunk_size):
            chunk = "".join(words[i:i + chunk_size])
            yield chunk
            await asyncio.sleep(0.015)
