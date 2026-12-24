"""What Instella Assistant knows about using Instella itself: short how-to answers, matched by keywords.

Each entry lists the roles it applies to ("*" = everyone). Keep answers short and point to the exact screen.
"""
from typing import Dict, List, Optional

GUIDE: List[Dict] = [
    {
        "id": "resolve_alert", "roles": ["admin", "mentor", "faculty"],
        "keywords": ["resolve", "close alert", "clear alert", "fix alert", "handle alert", "alert done", "dismiss"],
        "title": "How to resolve an alert",
        "answer": (
            "An alert closes in one of two ways:\n\n"
            "**1. Through a support case (recommended)**\n"
            "- Open **Alerts & support → Support cases** and click the student's case.\n"
            "- Click **Mark in progress**, add notes and schedule follow-ups as you work with the student.\n"
            "- When the issue is sorted, type the outcome and click **Mark resolved**. The linked alert is resolved "
            "automatically.\n\n"
            "**2. Directly on the alert**\n"
            "- Open **Alerts & support → Early alerts** and click the alert.\n"
            "- Click **Acknowledge** to show someone is looking at it, then write what was done and click **Resolve with note**.\n\n"
            "Resolved alerts stop counting towards 'Need support' straight away."
        ),
    },
    {
        "id": "support_case", "roles": ["admin", "mentor", "faculty"],
        "keywords": ["support case", "intervention", "case", "follow-up", "follow up", "mark in progress"],
        "title": "Support cases",
        "answer": (
            "A **support case** is the plan to help one student, usually opened from an alert.\n\n"
            "- Find them under **Alerts & support → Support cases** (mentors: **Interventions**).\n"
            "- Steps: **Open → In progress → Resolved**. Add notes after each conversation and schedule follow-ups "
            "with a date.\n"
            "- Resolving a case also resolves the alert it came from.\n"
            "- To start one, open an alert and click **Start intervention**, or use **New intervention** on the cases page."
        ),
    },
    {
        "id": "invite", "roles": ["admin"],
        "keywords": ["invite", "add user", "add student", "add faculty", "add mentor", "new account", "create account",
                     "add people", "add staff"],
        "title": "Adding people",
        "answer": (
            "Everyone is invited; there is no public sign-up.\n\n"
            "- **One person:** **People → Invite people**. Choose the role (student, faculty, mentor, placement "
            "officer, admin) and department, then **Send invitation**.\n"
            "- While testing, a box shows their **sign-in link**. Copy it and send it to them; they set their own "
            "password.\n"
            "- **Many students:** **People → Import students** and upload a CSV or Excel file.\n"
            "- Lost a link? Click **Get invite link** next to anyone marked *Invited*."
        ),
    },
    {
        "id": "assign_mentor", "roles": ["admin"],
        "keywords": ["assign mentor", "change mentor", "mentor assignment", "allocate mentor", "set mentor"],
        "title": "Assigning mentors",
        "answer": (
            "Go to **People → Mentor assignments**. Choose the mentor, tick the students and click **Assign**. The change shows "
            "immediately on the mentor's caseload and in my answers about who mentors whom."
        ),
    },
    {
        "id": "alert_rules", "roles": ["admin"],
        "keywords": ["alert rule", "rules", "threshold", "attendance rule", "early-warning rule", "75%"],
        "title": "Alert rules",
        "answer": (
            "Alerts come from clear rules (for example *attendance below 75%*). Change them under **Settings → Alert "
            "rules**: edit the threshold or severity, or switch a rule off. Click **Re-run rules** on the alerts page to "
            "apply changes to everyone."
        ),
    },
    {
        "id": "import", "roles": ["admin"],
        "keywords": ["import", "csv", "excel", "upload students", "upload teachers", "bulk", "set up", "setup",
                     "add departments", "add teachers", "add faculty", "department wise"],
        "title": "Setting up your university",
        "answer": (
            "Use **People → Set up university**. Drop all your files together (departments, subjects, teachers, "
            "students) as CSV or one Excel workbook, in any order. Instella:\n\n"
            "- recognises each file from its columns,\n"
            "- links everyone to the right department (\"CSE\", \"Computer Science\" or \"C.S.E.\" all work) and offers "
            "to create new departments,\n"
            "- creates teachers as faculty, mentor or both from a `role` column,\n"
            "- shares students evenly among the mentors of their own department.\n\n"
            "Click **Check my files** to preview, then **Import everything**. Uploading again updates people instead "
            "of duplicating them. Marks and attendance go in **People → Import marks & attendance**."
        ),
    },
    {
        "id": "navigation_admin", "roles": ["admin"],
        "keywords": ["where", "navigate", "menu", "sidebar", "find", "settings", "what can i do"],
        "title": "Finding your way",
        "answer": (
            "Your sidebar has six places:\n\n"
            "- **Home**: what needs attention today.\n"
            "- **Students**: everyone, with search and department filters.\n"
            "- **Alerts & support**: early alerts and support cases.\n"
            "- **People**: invite people, assign mentors, import students.\n"
            "- **Instella Assistant**: me.\n"
            "- **Settings**: university details, departments and subjects, alert rules, recommendations, knowledge "
            "base, reports and the activity log."
        ),
    },
    {
        "id": "navigation_mentor", "roles": ["mentor", "faculty"],
        "keywords": ["where", "navigate", "menu", "what can i do", "find"],
        "title": "Finding your way",
        "answer": (
            "- **Caseload / Overview**: your students and what's due.\n"
            "- **Mentees / My students**: the students you can see.\n"
            "- **Interventions**: support cases you're running.\n"
            "- **Early alerts**: alerts for your students.\n"
            "- **Instella Assistant**: ask me about any of your students."
        ),
    },
    {
        "id": "student_help", "roles": ["student"],
        "keywords": ["improve", "plan", "what should i do", "attendance low", "alert", "help", "mentor"],
        "title": "Getting back on track",
        "answer": (
            "- **Support & alerts** shows any alert about you and why it was raised.\n"
            "- **My plan** has step-by-step recommendations. Mark them done as you go.\n"
            "- Your mentor can see your alerts and will reach out. Ask me *who is my mentor?* to find them."
        ),
    },
    {
        "id": "onboarding", "roles": ["platform_admin", "platform_employee"],
        "keywords": ["onboard", "add university", "new university", "onboarding", "workspace", "go live"],
        "title": "Onboarding a university",
        "answer": (
            "**Onboarding → Onboard a university** walks you through five steps:\n\n"
            "1. University details\n2. Plan & agreement (tick their features)\n3. Create workspace\n"
            "4. Invite their admin (copy the sign-in link)\n5. Go live\n\n"
            "Progress saves after every step, so you can stop and continue later from the Onboarding list."
        ),
    },
    {
        "id": "delete_university", "roles": ["platform_admin"],
        "keywords": ["delete university", "remove university", "delete onboarding", "delete workspace"],
        "title": "Deleting a university",
        "answer": (
            "Open the university (or its onboarding) and click **Delete**. Type the university's name to confirm. "
            "Everything in that workspace is removed permanently; the activity log keeps a record."
        ),
    },
    {
        "id": "team", "roles": ["platform_admin"],
        "keywords": ["team member", "invite staff", "add employee", "kamppro team", "permission"],
        "title": "Instella team",
        "answer": (
            "**Team → Invite team member**, fill in their details and send. Copy the sign-in link from the box that "
            "appears. The **Configure** and **Coordinate** switches control what each person may do."
        ),
    },
    {
        "id": "calendar", "roles": ["platform_admin", "platform_employee"],
        "keywords": ["calendar", "meeting", "schedule", "reminder"],
        "title": "Calendar",
        "answer": (
            "**Calendar** shows meetings and follow-ups with universities, plus go-live dates and new enquiries. Click "
            "**Schedule** (or double-click a day) to add a meeting or reminder."
        ),
    },
    {
        "id": "password", "roles": ["*"],
        "keywords": ["password", "change password", "reset password", "forgot"],
        "title": "Passwords",
        "answer": (
            "Change it from your name (top right) → **Account & password**. Forgot it? Use **Forgot your password?** on "
            "the sign-in page."
        ),
    },
    {
        "id": "about", "roles": ["*"],
        "keywords": ["what is kamppro", "about kamppro", "what does kamppro do", "kamppro"],
        "title": "About Instella",
        "answer": (
            "Instella helps universities spot students who are falling behind and help them early. It brings marks and "
            "attendance together, raises clear alerts, lets mentors run support cases, and gives every student a plan."
        ),
    },
]


def match_guide(question: str, role: str) -> Optional[Dict]:
    """The best how-to entry for this question and role, or None."""
    import re
    q = question.lower()
    words = set(re.findall(r"[a-z0-9%-]+", q))
    stems = {w.rstrip("s") for w in words}

    def hit(k: str) -> bool:
        # "add student" matches "add a student" and "add students"
        return k in q or all(p in words or p.rstrip("s") in stems for p in re.findall(r"[a-z0-9%-]+", k))

    best, best_score = None, 0
    for g in GUIDE:
        if "*" not in g["roles"] and role not in g["roles"]:
            continue
        score = sum(len(k) for k in g["keywords"] if hit(k))
        if score > best_score:
            best, best_score = g, score
    return best if best_score >= 4 else None


def guide_for_role(role: str) -> str:
    """Compact text of every entry for this role, given to the language model as background."""
    rows = [g for g in GUIDE if "*" in g["roles"] or role in g["roles"]]
    return "\n\n".join(f"## {g['title']}\n{g['answer']}" for g in rows)
