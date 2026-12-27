"""Student read-tool selection: local fast path plus optional Gemini intent classification.

The classifier sees only words from a static vocabulary, and never account identities,
names of subjects, marks, attendance values, identifiers, arbitrary history or DB results.
It cannot run SQL, select a student, or execute a tool; the caller validates the label.
"""
import json
import logging
import re

import httpx

from app.core.config import settings
from app.services.general_chat import general_chat_configured
from app.services.llm_service import LLMService

logger = logging.getLogger(__name__)

TOOLS = ("subject_list", "subject_performance", "subject_attendance", "subject_marks", "overall_attendance",
         "marks", "semester_results", "overview", "credits", "mentor", "calendar", "attendance_plan", "clarify")
ACADEMIC = re.compile(r"\b(subjects?|courses?|modules?|academics?|attendance|marks?|grades?|scores?|assessments?|results?|"
                      r"sgpa|cgpa|gpa|credits?|backlogs?|semester|term|mentor|timetable|lectures?|classes?|performance|study|studies|progress)\b")
SELF = re.compile(r"\b(i|i'm|me|my|mine|myself)\b")
FOLLOWUP = re.compile(
    r"^(?:and\b|what about\b|how about\b|which (?:one|ones|of them)\b|why\b|how so\b|(?:list|show|"
    r"name|explain) (?:them|those|it)\b|(?:what|how) (?:else|so)\b|what should i (?:do|focus on)\b)"
)
DIFFICULTY = re.compile(r"\b(struggl\w*|weak\w*|difficult\w*|hardest|trouble|challeng\w*|problem\w*|"
                        r"lagg\w*|falling behind|underperform\w*|poor\w*|worst|lowest|low|strong\w*|best|highest|"
                        r"need(?:s)? attention|focus on|prioriti[sz]\w*|improv\w*)\b")
LIST = re.compile(r"\b(list|name|count|how many|which|what|show|all|tell|enumerate)\b")
SUBJECT = re.compile(r"\b(subjects?|courses?|modules?)\b")
MARK = re.compile(r"\b(marks?|grades?|scores?|assessments?|exams?|cia)\b")
PEERS = re.compile(r"\b(classmates?|peers?|other students?|my friend|their|his|her|someone else|rank(?:ing|ed)?|leaderboard)\b")

# Static vocabulary only. Unknown tokens (including every digit, identifier, subject title or name)
# are discarded; even the original spelling of known words is not preserved.
_VOCABULARY = (
        "i me my mine myself am is are was were have has had do does did can could should would will what which one ones "
        "where when why how many much who whose the a an of in on with at for from to about and or not this that these those "
        "all each every any current now today semester term academic academics subject subjects course courses module modules "
        "class classes lecture lectures attendance marks mark grades grade scores score assessment assessments exam exams results "
        "result cia sgpa cgpa gpa credits credit registered earned backlog backlogs study studies studying performance progress "
        "doing going good bad better worse best worst weak weakest stronger strongest lowest highest low high struggling struggle "
        "difficulty difficult hardest hard trouble challenging challenge problems problem "
        "attention focus focuson prioritize priority holding back limiting deserves "
        "improve improvement underperforming behind failing failed need needs help support recover recovery reach goal target increase "
        "calculate possible miss skip left remaining more days weeks hours end finish timetable date calendar mentor teacher adviser "
        "show display list name count tell explain compare review overall average total per individual specific them it those "
        "think deserves deserve work revise practice subjectwise breakdown safe risk "
)
_WORDS = set(_VOCABULARY.split())


def projection(question: str) -> str:
    return " ".join(word for word in re.findall(r"[a-z]+", question.lower()) if word in _WORDS)[:500]


def contextual_question(question: str, previous: str = "", *, named: bool = False) -> bool:
    if PEERS.search(question) or LLMService.detect_prompt_injection(question):
        return False
    if ACADEMIC.search(question) and (SELF.search(question) or SUBJECT.search(question) and DIFFICULTY.search(question) or named):
        return True
    if (
        SELF.search(question)
        and DIFFICULTY.search(question)
        and (ACADEMIC.search(previous) or re.search(r"\b(academically|studies|schoolwork|coursework)\b", question))
    ):
        return True
    if previous and ACADEMIC.search(previous) and SELF.search(previous) and not PEERS.search(previous) and FOLLOWUP.search(question):
        return True
    return bool(re.fullmatch(r"(?:how am i doing|how am i performing|how is my progress|how are my studies going)[?! .]*", question))


def local_choice(question: str, previous: str = "", *, named: bool = False) -> str | None:
    """High-confidence fast paths; vague wording is left for the classifier."""
    followup = bool(FOLLOWUP.search(question) and previous and ACADEMIC.search(previous) and SELF.search(previous) and not PEERS.search(previous))
    topic = f"{previous} {question}" if followup else question
    if DIFFICULTY.search(question) and (
        SUBJECT.search(topic)
        or named
        or re.search(r"\b(academically|studies|performance|marks|grades|scores|attendance)\b", topic)
    ):
        return "subject_performance"
    if followup and re.fullmatch(r"(?:why|why is that|how so|what should i do|how can i improve)[?! .]*", question) and DIFFICULTY.search(previous):
        return "subject_performance"
    if named and re.search(r"\battendance\b", question):
        return "subject_attendance"
    if named and MARK.search(question):
        return "subject_marks"
    if named and (SELF.search(question) or followup):
        return "subject_performance"
    if re.search(r"\b(backlogs?|failed|failing)\b", question):
        return "semester_results"
    if SUBJECT.search(question) and LIST.search(question) and not MARK.search(question) and "attendance" not in question:
        return "subject_list"
    if followup and re.fullmatch(r"(?:list|show|name) (?:them|those|all of them)[?! .]*", question) and SUBJECT.search(previous):
        return "subject_list"
    if re.search(r"\battendance\b", question):
        if re.search(r"\b(recover\w*|plan|miss|skip|bunk|target|reach|increase|improve)\b", question):
            return "attendance_plan"
        if SUBJECT.search(question) or re.search(r"\b(by subject|breakdown|subjectwise|subject-wise)\b", question):
            return "subject_attendance"
        return "overall_attendance"
    if re.search(r"\b(sgpa|semester results?|semester grades?|backlogs?)\b", question):
        return "semester_results"
    if MARK.search(question):
        return "marks"
    if "credits" in question:
        return "credits"
    if re.search(r"\bmentor\b", question):
        return "mentor"
    if re.search(r"\b(cgpa|gpa|overview|academic progress|academic performance)\b", question):
        return "overview"
    if re.fullmatch(r"(?:how am i doing|how am i performing|how is my progress|how are my studies going)[?! .]*", question):
        return "overview"
    return None


def model_choice(question: str, previous: str = "", *, named: bool = False) -> str | None:
    if not general_chat_configured() or LLMService.detect_prompt_injection(question):
        return None
    projected = projection(question)
    if not projected:
        return None
    payload = {"utterance_words": projected, "previous_user_topic_words": projection(previous),
               "known_subject_mentioned": bool(named)}
    instruction = (
        "Select a read-only tool for a student's own academic data, using the projected vocabulary only. "
        "This is intent classification, not answering the question. No data, values, identifiers or names are supplied. "
        "subject_performance means weak/strong subject, progress, difficulty, focus, advice based on marks and attendance. "
        "subject_list means list or count enrolled recorded subjects; subject_attendance or subject_marks means individual subject metrics. "
        "overall_attendance means cumulative attendance; marks means current assessment scores; semester_results means SGPA or backlogs; "
        "overview means overall academic record; credits means earned/registered credits; mentor means assigned mentor; "
        "calendar means term dates or remaining teaching time; attendance_plan means recovery or skipping calculations. "
        "Use prior topic only for referential follow-ups. Return clarify for unclear, unrelated, policy or unsupported requests. "
        "Never request a different student's records, and never fabricate tool arguments."
    )
    return _select(payload, instruction, TOOLS)


def ranking_choice(question: str) -> str | None:
    if not general_chat_configured() or LLMService.detect_prompt_injection(question):
        return None
    vocabulary = {"who", "students", "student", "mentees", "performance", "academic", "academically", "shine",
                  "shining", "standout", "outperform", "outperforming", "lagging", "thriving", "struggling"}
    words = [word for word in re.findall(r"[a-z]+", question) if word in vocabulary]
    label = _select({"words": words}, "Classify cohort performance as high, low or unclear.", ("high", "low", "unclear"))
    return {"high": "cgpa", "low": "low"}.get(label)


def _select(payload, instruction, choices):
    try:
        with httpx.Client(timeout=min(8.0, settings.GEMINI_TIMEOUT_SECONDS), trust_env=False, follow_redirects=False) as client:
            response = client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent",
                headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                json={
                    "systemInstruction": {"parts": [{"text": instruction}]},
                    "contents": [{"role": "user", "parts": [{"text": json.dumps(payload)}]}],
                    "generationConfig": {
                        "temperature": 0,
                        "maxOutputTokens": 200,
                        "responseMimeType": "application/json",
                        "responseJsonSchema": {
                            "type": "object",
                            "properties": {"tool": {"type": "string", "enum": list(choices)}},
                            "required": ["tool"],
                        },
                    },
                },
            )
            response.raise_for_status()
            candidate = response.json()["candidates"][0]
            if candidate.get("finishReason") != "STOP":
                return None
            text = "".join(part["text"] for part in candidate["content"]["parts"] if not part.get("thought"))
            result = json.loads(text)
            if isinstance(result, dict) and set(result) == {"tool"} and result["tool"] in choices:
                return result["tool"]
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        logger.warning("student_intent_model_unavailable")
    return None
