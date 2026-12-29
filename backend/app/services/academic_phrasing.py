"""Local vocabulary and numeric predicates for academic cohort questions."""

import operator
import re

NUMBERS = dict(
    zip(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
            "twenty",
        ],
        range(21),
        strict=True,
    )
)
NUMBER_WORD = re.compile(r"\b(?:" + "|".join(NUMBERS) + r")\b")
ALIASES = {
    r"\b(?:slow|advanced) (?:learning|learner) (?:kids|pupils|candidates)\b": lambda m: m[0].split()[0] + " learners",
    r"\b(?:slow in (?:studies|learning|academics)|academically struggling|struggling with academics)\b": "slow learners",
    r"\b(?:academically advanced|advanced in (?:studies|learning|academics)|quick to learn)\b": "advanced learners",
    r"\b(?:slow|advanced) (?:learners?|learning) list\b": lambda m: m[0].split()[0] + " learners",
    r"\b(?:students?|mentees?) (?:who |that )?(?:are )?(slow|advanced|fast)\b(?=[?!.]*$)": lambda m: (
        "slow learners" if m[1] == "slow" else "advanced learners"
    ),
    r"\b(?:backlog count|number of backlogs)\b": "backlogs",
    r"\b(?:which|what) (?:of )?(?:my|the) (?:students|mentees)\b": "which students",
    r"\b(?:students|mentees) (?:having|with) (?:a )?backlog\b": "students with backlogs",
    r"\b(?:back[ -]?logs?|arrears?|back papers?|back subjects?)\b": "backlogs",
    r"\b(?:cumulative (?:grade point average|gpa)|c[. ]g[. ]p[. ]a)\b": "cgpa",
    r"\bsemester (?:grade point average|gpa)\b": "sgpa",
    r"\b(?:attendence|attendanc|attandance|attendance percentage|attendance rate)\b": "attendance",
    r"\b(?:pupils?|studnets?|studetns?)\b": "students",
    r"\b(?:slow|slower|weak|struggling|underperforming|low[ -]performing)[ -]+(?:learning[ -]+)?(?:learners?|students?|mentees?)\b": "slow learners",
    r"\b(?:advanced?|fast|quick|high[ -]performing|high[ -]achieving|gifted)[ -]+(?:learning[ -]+)?(?:learners?|students?|mentees?)\b": "advanced learners",
    r"\b(?:students?|mentees?|learners?) (?:who |that )?(?:are )?(?:learning slowly|learn slowly|performing poorly|weak in academics)\b": "slow learners",
    r"\b(?:students?|mentees?|learners?) (?:who |that )?(?:are )?(?:learn quickly|learning quickly|performing exceptionally well)\b": "advanced learners",
    r"\b(?:slow|advanced) ones\b": lambda m: m[0].split()[0] + " learners",
    r"\b(?:highest ranked|best performing|leading)\s+(?=students?|mentees?)": "top ",
    r"\b(?:highest|best) (?:academic )?performers?\b": "top students",
    r"\b(?:lowest|worst) (?:academic )?performers?\b": "bottom students",
    r"\btop performers?\b": "top students",
    r"\b(?:most|maximum) backlogs\b": "highest backlogs",
    r"\b(?:fewest|minimum) backlogs\b": "lowest backlogs",
    r"\b(?:maximum|greatest) (?=cgpa|sgpa|attendance|marks)": "highest ",
    r"\bminimum (?=cgpa|sgpa|attendance|marks)": "lowest ",
    r"\b(?:showed|made) (?:the )?(?:most|greatest) improvement\b": "improved the most",
    r"\b(?:show|give|tell) me (?:the )?names of those\b": "list students",
}
COMPARISONS = {
    ">=": (operator.ge, r"at least|no less than|not less than|greater than or equal to|>=|≥"),
    "<=": (operator.le, r"at most|no more than|not more than|less than or equal to|up to|<=|≤"),
    ">": (operator.gt, r"more than|higher than|greater than|above|over|exceeding|exceeds?|>"),
    "<": (operator.lt, r"less than|lower than|fewer than|under|below|<"),
    "=": (operator.eq, r"exactly|equal to|="),
}
SYMBOLS = {op: symbol for symbol, (_, phrases) in COMPARISONS.items() for op in phrases.split("|")}
NUM = r"\d{1,6}(?:\.\d{1,2})?"
PREFIX = re.compile(r"(?<![a-z])(" + "|".join(SYMBOLS) + r")\s*(" + NUM + r")(?!\d|\.\d)")
SUFFIX = re.compile(
    r"\b(" + NUM + r")\s*%?\s*(?:backlogs?\s+)?(\+|(?:and|or) (?:above|more|higher|below|less|lower)\b)"
)
METRIC = re.compile(r"\b(backlogs|cgpa|sgpa|attendance|marks|internal)\b")


def normalize(text):
    text = " ".join(text.lower().split())
    for pattern, replacement in ALIASES.items():
        text = re.sub(pattern, replacement, text)
    if METRIC.search(text) or re.search(r"\b(top|bottom|first|last)\b", text):
        text = NUMBER_WORD.sub(lambda m: str(NUMBERS[m[0]]), text)
    return text


def condition(text):
    """Return one explicit comparison. Reject ambiguity instead of dropping a filter."""
    metrics = set(METRIC.findall(text))
    if not metrics:
        return None
    tests = [(SYMBOLS[m[1]], float(m[2])) for m in PREFIX.finditer(text)]
    for m in SUFFIX.finditer(text):
        tests.append(("<=" if m[2].endswith(("below", "less", "lower")) else ">=", float(m[1])))
    if not tests and "backlogs" in metrics:
        if re.search(r"\b(?:between|except|excluding|not)\b|\d+\s*[-–]\s*\d+", text):
            return "clarify"
        if match := re.search(r"(?<![.\d])\b(\d{1,6}) (?:recorded )?backlogs\b", text):
            tests.append(("=", float(match[1])))
        elif re.search(r"\b(?:no|without|zero) backlogs\b", text):
            tests.append(("=", 0.0))
        elif re.search(r"\b(?:with|having|have|has|got|carrying) (?:any |some )?backlogs\b", text):
            tests.append((">", 0.0))
    if not tests:
        return None
    if len(tests) != 1 or len(metrics) != 1:
        return "clarify"
    symbol, value = tests[0]
    metric = next(iter(metrics))
    if (metric == "backlogs" and not value.is_integer()) or (metric in {"cgpa", "sgpa"} and value > 10):
        return "clarify"
    return metric, symbol, value
