"""Saathi: a warm, private wellbeing companion for students.

Design rules (deliberately conservative, because this is about how a student feels):
* **Safety first, without the model.** Messages that suggest self-harm or suicide are caught by plain pattern
  matching and answered with care plus Indian crisis lines, every time, whether or not a language model is set up.
* **Not a therapist.** Saathi listens, encourages, asks one gentle follow-up question and offers short evidence-based
  self-help exercises (breathing, grounding, reframing). It suggests talking to a counsellor or someone they trust when things
  feel heavy, and never diagnoses.
* **Private, students only.** Conversations are not stored on the server, not written to the audit log and never
  shared with mentors or staff.
* **Works offline.** Without a model (or if it is slow), Saathi answers from warm templates matched to the mood.
"""
import json
import re
import time
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import settings

# ------------------------------------------------------------------ crisis safety (checked before anything else)
CRISIS = re.compile(
    r"\b(kill(ing)? myself|suicid\w*|end (my|it all|my life)|want to die|wanna die|don'?t want to (live|be alive|exist)"
    r"|no reason to live|better off (dead|without me)|self[- ]?harm\w*|hurt(ing)? myself|cut(ting)? myself"
    r"|take my (own )?life|can'?t go on|not worth living)\b", re.I)

HELPLINES = [
    {"name": "Tele-MANAS (Government of India, 24×7, free)", "phone": "14416", "alt": "1-800-891-4416"},
    {"name": "iCall (TISS counsellors)", "phone": "9152987821", "alt": "Mon–Sat, 10am–8pm"},
    {"name": "Emergency", "phone": "112", "alt": "If you are in immediate danger"},
]

CRISIS_REPLY = (
    "I'm really glad you told me, and I'm so sorry you're carrying this much right now. You matter, and you don't "
    "have to get through this alone.\n\n"
    "Please talk to someone who can be with you right now:\n"
    "- **Tele-MANAS: call 14416** (free, 24×7, in your language)\n"
    "- **iCall: 9152987821**\n"
    "- **If you might act on these thoughts, call 112** or go to the nearest hospital.\n\n"
    "If you can, reach out to a friend, family member or someone you trust and tell them how you're feeling. "
    "I'm still here with you. Would you like to tell me a little about what's been happening?"
)

# ------------------------------------------------------------------ moods and exercises
MOODS = {
    "exam_stress": r"\b(exam|test|marks?|grades?|cgpa|backlog|fail(ed|ing)?|results?|study|studies|revision)\b",
    "career": r"\b(career|job|placement|intern(ship)?|interview|future|resume|cv|rejected|offer)\b",
    "anxious": r"\b(anxious|anxiety|panic|nervous|worried|worry|overthink\w*|scared|afraid|tense)\b",
    "low": r"\b(sad|down|low|depress\w*|demotivat\w*|unmotivat\w*|hopeless|empty|numb|crying|cry|useless|worthless|lost)\b",
    "lonely": r"\b(lonely|alone|no friends|isolated|left out|homesick|nobody)\b",
    "tired": r"\b(tired|exhausted|burn(ed|t)? ?out|sleep|insomnia|can'?t sleep|drained|no energy)\b",
    "angry": r"\b(angry|frustrat\w*|irritat\w*|annoyed|unfair)\b",
    "good": r"\b(good|great|happy|better|fine|okay|excited|proud|relieved)\b",
}

EXERCISES = [
    {"id": "box_breathing", "title": "Box breathing", "minutes": 2, "for": ["anxious", "exam_stress", "angry", "low"],
     "why": "Slows your heart rate and calms the body's stress response.",
     "steps": ["Breathe in through your nose for 4", "Hold for 4", "Breathe out slowly for 4", "Hold for 4"], "kind": "breathing"},
    {"id": "grounding_54321", "title": "5-4-3-2-1 grounding", "minutes": 3, "for": ["anxious", "low", "lonely"],
     "why": "Pulls your attention out of worry and back into the present moment.",
     "steps": ["Name 5 things you can see", "4 things you can touch", "3 things you can hear", "2 things you can smell",
               "1 thing you can taste, or one kind thing about yourself"], "kind": "steps"},
    {"id": "tiny_step", "title": "One tiny step", "minutes": 3, "for": ["career", "exam_stress", "low", "tired"],
     "why": "Big goals feel heavy. One small win rebuilds momentum.",
     "steps": ["Write the one thing worrying you most", "Shrink it to a task that takes under 10 minutes",
               "Do just that, then tick it off", "Notice: you moved forward today"], "kind": "steps"},
    {"id": "reframe", "title": "Flip the thought", "minutes": 4, "for": ["low", "career", "exam_stress", "angry"],
     "why": "Our harshest thoughts often aren't the full story. This helps you see a kinder, truer version.",
     "steps": ["Write the thought that's bothering you (e.g. 'I'm behind everyone')",
               "Ask: what evidence do I have for and against it?",
               "What would I say to a friend who thought this?",
               "Write a fairer version (e.g. 'I'm learning at my own pace, and I've already learned X')"], "kind": "steps"},
    {"id": "three_good", "title": "Three good things", "minutes": 3, "for": ["low", "lonely", "tired", "good"],
     "why": "Training attention on what went right lifts mood over time.",
     "steps": ["Think of 3 things that went okay today, however small", "For each, ask: why did it happen?",
               "Notice how you feel now compared with before"], "kind": "steps"},
    {"id": "body_reset", "title": "2-minute body reset", "minutes": 2, "for": ["tired", "exam_stress", "anxious"],
     "why": "Moving and stretching releases physical tension that builds while studying.",
     "steps": ["Stand up and roll your shoulders back 5 times", "Stretch your arms up and breathe in deeply",
               "Drop your arms and breathe out slowly", "Drink a glass of water", "Look away from the screen for 20 seconds"], "kind": "steps"},
]
EX_BY_ID = {e["id"]: e for e in EXERCISES}

TEMPLATES = {
    "career": ("Career worries can feel so heavy, especially when it seems like everyone else has it figured out. "
               "They usually don't. Feeling demotivated doesn't mean you're failing; it often means you care a lot. "
               "{strength}What part of it is weighing on you most right now?"),
    "exam_stress": ("Exams and marks can make everything feel urgent at once. That pressure is real, and it makes sense "
                    "you're feeling it. You don't have to fix everything today. What's the subject or deadline worrying "
                    "you most?"),
    "anxious": ("That sounds really uncomfortable. Anxiety has a way of making everything feel bigger. Let's slow down "
                "for a moment together. Would you like to try a short breathing exercise, or tell me what's on your mind?"),
    "low": ("I'm sorry you're feeling this way. It takes courage to say it out loud. You don't have to feel better right "
            "away; it's okay to just be here for a bit. What's been making things feel hard lately?"),
    "lonely": ("Feeling alone is one of the hardest feelings, and you're not wrong to want connection. Many students feel "
               "this, especially away from home. Is there someone, even one person, you've felt comfortable with before?"),
    "tired": ("It sounds like you've been running on empty. Rest isn't laziness; your mind needs it to work well. How have "
              "you been sleeping lately?"),
    "angry": ("That sounds really frustrating. Your feelings make sense. Do you want to tell me what happened?"),
    "good": ("That's lovely to hear! What's been going well? Noticing good moments helps them stick."),
    "default": ("I'm here for you, and I'm listening. Tell me a bit more about how you've been feeling?"),
}


def detect_mood(text: str) -> str:
    t = text.lower()
    # "not good", "not okay", "never happy" are low, not good
    t = re.sub(r"\b(not|n'?t|never|no longer)\s+(\w+\s+)?(good|great|happy|fine|okay|ok|better|excited)\b", " low ", t)
    hits = [(m, len(re.findall(p, t))) for m, p in MOODS.items()]
    hits = [h for h in hits if h[1]]
    if not hits:
        return "default"
    # A low mood outranks a topic: "demotivated about my career" is first of all "low", with career context
    order = ["low", "anxious", "lonely", "angry", "tired", "career", "exam_stress", "good"]
    return sorted(hits, key=lambda h: (order.index(h[0]), -h[1]))[0][0]


def pick_exercise(mood: str) -> Optional[Dict[str, Any]]:
    for e in EXERCISES:
        if mood in e["for"]:
            return e
    return None


SYSTEM = (
    "You are Saathi, a warm, caring friend inside Instella, a university app in India. You talk with students who feel "
    "stressed, low, demotivated or anxious. Speak like a kind, grounded friend: short (3 to 5 sentences), simple words, "
    "no lectures, no lists unless asked. First reflect what they feel in your own words, then offer gentle "
    "encouragement that is specific and believable, then ask ONE open follow-up question. You may suggest the exercise "
    "named in CONTEXT if it fits. Never diagnose, never give medical advice, never mention marks or numbers unless the "
    "student brings them up. If they seem to be struggling a lot, gently encourage talking to a counsellor or "
    "someone they trust. If they mention self-harm or suicide, tell them to call Tele-MANAS on 14416 or 112 "
    "in an emergency. Use the student's first name sometimes."
)


class Saathi:
    def __init__(self, first_name: str, context: Optional[Dict[str, Any]] = None):
        self.first = first_name or "friend"
        self.context = context or {}

    def reply(self, message: str, history: List[Dict[str, str]]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        if CRISIS.search(message):
            return {"reply": CRISIS_REPLY, "mood": "crisis", "crisis": True, "helplines": HELPLINES, "exercise": None,
                    "kind": "safety", "took_ms": int((time.perf_counter() - t0) * 1000)}
        mood = detect_mood(message)
        ex = pick_exercise(mood)
        text, kind = None, "template"
        if settings.LLM_PROVIDER == "openai_compatible" and settings.LLM_API_KEY:
            ctx = {"first_name": self.first, "detected_mood": mood, "suggested_exercise": ex["title"] if ex else None,
                   **{k: v for k, v in self.context.items() if v}}
            msgs = [{"role": "system", "content": SYSTEM + "\n\nCONTEXT: " + json.dumps(ctx)}]
            msgs += [{"role": m["role"], "content": m["content"][:1200]} for m in history[-8:] if m.get("role") in ("user", "assistant")]
            msgs.append({"role": "user", "content": message})
            base = (settings.LLM_BASE_URL or "").rstrip("/")
            for model in [m.strip() for m in settings.ASSISTANT_LLM_MODELS.split(",") if m.strip()]:
                try:
                    r = httpx.post(f"{base}/chat/completions", timeout=settings.ASSISTANT_LLM_TIMEOUT_SECONDS,
                                   trust_env=False, follow_redirects=False,
                                   headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"},
                                   json={"model": model, "temperature": 0.7, "max_tokens": 320, "messages": msgs})
                    if r.status_code == 200:
                        out = (r.json()["choices"][0]["message"].get("content") or "").strip()
                        if out:
                            text, kind = out, "ai"
                            break
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                    continue
        if not text:
            strengths = self.context.get("strengths") or []
            strength = (f"And remember, you've already built real skills, like {', '.join(strengths[:2])}. "
                        if mood == "career" and strengths else "")
            text = TEMPLATES.get(mood, TEMPLATES["default"]).format(strength=strength)
            if mood == "default" and history:
                text = "Thank you for sharing that with me. How are you feeling about it right now?"
        return {"reply": text, "mood": mood, "crisis": False, "helplines": [], "exercise": ex, "kind": kind,
                "took_ms": int((time.perf_counter() - t0) * 1000)}
