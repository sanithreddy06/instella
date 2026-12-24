"""Career readiness for students: choose a path, declare skills, see live jobs and what to learn next.

Where the data comes from (nothing here is a fixed list in code):
* **Career paths** are the university's career roles (``career_roles`` / ``role_skills``, managed by the placement
  team). Which paths suit which department is the university's ``academic_structure["career_paths"]`` setting
  (department code -> role codes); without it every active role is offered.
* **Skills** are the role's required skills; the student ticks what they know and picks a level. Self-reported
  skills count half until faculty verify them (the existing readiness engine).
* **Live jobs** come from public job APIs: Adzuna (India, needs a free key: ADZUNA_APP_ID / ADZUNA_APP_KEY) and
  Remotive (no key, remote roles). Results are cached so the providers are not hammered, and every job links back
  to its source. LinkedIn and Naukri have no public jobs API and forbid scraping, so they are not used.
* **Market demand** is measured from those live listings: how many of them ask for each skill.
"""
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.department import Department
from app.models.placement import CareerRole, RoleSkill
from app.models.platform import University
from app.models.profile import Student
from app.models.recommendation import RecommendationCatalogue
from app.models.student_intelligence import Skill, StudentSkill
from app.services.career_ranking import lexical_job_key, rank_jobs
from app.services.career_roadmap import build_roadmap, catalogue_resources
from app.services.job_requirements import description_text, extract_requirements
from app.services.skill_normalization import catalogue_patterns

LEVELS = ["Beginner", "Intermediate", "Advanced", "Expert"]
LEVEL_RANK = {lv.lower(): i + 1 for i, lv in enumerate(LEVELS)}
_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]], str]] = {}
CACHE_SECONDS = 6 * 3600  # job boards ask clients not to poll; listings change slowly


# ------------------------------------------------------------------ skill matching in free text
def skill_patterns(name: str) -> List[str]:
    """Ways a skill is written in job ads: 'Node.js' -> node.js|nodejs|node; 'REST APIs' -> rest api|restful."""
    n = name.lower().strip()
    pats = {re.escape(n)}
    base = re.sub(r"\b(apis?|collaboration|fundamentals|basics|programming|development)\b", "", n).strip()
    if base and base != n and len(base) > 2:
        pats.add(re.escape(base))
    if n.endswith(".js"):
        pats.update({re.escape(n.replace(".js", "js")), re.escape(n[:-3])})
    if n in ("rest apis", "rest api", "rest"):
        pats.update({r"rest(ful)?\s*apis?", "restful"})
    if n == "postgresql":
        pats.add("postgres")
    if n in ("machine learning", "ml"):
        pats.add(r"\bml\b")
    if n == "ci/cd":
        pats.update({"ci/cd", r"continuous integration"})
    return list(pats)


def mentions(text: str, skill: str) -> bool:
    t = text.lower()
    return any(re.search(rf"(?<![a-z0-9]){p}(?![a-z0-9])", t) for p in skill_patterns(skill))


def strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


# ------------------------------------------------------------------ job providers
def _adzuna(query: str, where: Optional[str]) -> List[Dict[str, Any]]:
    if not (settings.ADZUNA_APP_ID and settings.ADZUNA_APP_KEY):
        return []
    params = {"app_id": settings.ADZUNA_APP_ID, "app_key": settings.ADZUNA_APP_KEY, "what": query,
              "results_per_page": 30, "content-type": "application/json"}
    if where:
        params["where"] = where
    r = httpx.get("https://api.adzuna.com/v1/api/jobs/in/search/1", params=params, timeout=10)
    r.raise_for_status()
    out = []
    for j in r.json().get("results", []):
        sal = None
        if j.get("salary_min"):
            sal = f"₹{int(j['salary_min']):,}" + (f" – ₹{int(j['salary_max']):,}" if j.get("salary_max") else "") + " a year"
        out.append({"id": f"adzuna-{j.get('id')}", "title": j.get("title", ""), "company": (j.get("company") or {}).get("display_name", ""),
                    "location": (j.get("location") or {}).get("display_name", "India"), "salary": sal,
                    "posted": j.get("created"), "url": j.get("redirect_url"), "source": "Adzuna",
                    "description": description_text(j.get("description", "")),
                    "text": strip_html(j.get("title", "") + " " + j.get("description", ""))})
    return out


def _remotive(query: str) -> List[Dict[str, Any]]:
    r = httpx.get("https://remotive.com/api/remote-jobs", params={"search": query, "limit": 40}, timeout=10,
                  headers={"User-Agent": "Instella career readiness"})
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        out.append({"id": f"remotive-{j.get('id')}", "title": j.get("title", ""), "company": j.get("company_name", ""),
                    "location": j.get("candidate_required_location") or "Remote", "salary": j.get("salary") or None,
                    "posted": j.get("publication_date"), "url": j.get("url"), "source": "Remotive",
                    "description": description_text(j.get("description", "")),
                    "text": strip_html(" ".join([j.get("title", ""), " ".join(j.get("tags") or []), j.get("description", "")]))[:6000]})
    return out


def fetch_jobs(role_title: str, fallback_query: Optional[str], where: Optional[str]) -> Tuple[List[Dict[str, Any]], str, bool]:
    """Live listings for a role. Returns (jobs, source label, served_from_cache)."""
    key = f"{role_title}|{fallback_query}|{where}".lower()
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1], hit[2], True
    jobs: List[Dict[str, Any]] = []
    sources = []
    for name, fn in (("Adzuna India", lambda: _adzuna(role_title, where)), ("Remotive", lambda: _remotive(role_title))):
        try:
            got = fn()
        except Exception:  # noqa: BLE001 — one feed failure must not stop the other feed
            got = []
        if got:
            jobs += got
            sources.append(name)
        if len(jobs) >= 25:
            break
    if len(jobs) < 5 and fallback_query:  # very specific titles: widen with the role's top skill
        try:
            extra = _remotive(fallback_query)
            jobs += [j for j in extra if j["id"] not in {x["id"] for x in jobs}]
            if extra and "Remotive" not in sources:
                sources.append("Remotive")
        except Exception:  # noqa: BLE001 — retain listings already collected
            pass
    label = " + ".join(sources) or "unavailable"
    if jobs:
        _CACHE[key] = (time.time(), jobs, label)
    return jobs, label, False


# ------------------------------------------------------------------ the service
class CareerService:
    def __init__(self, db: Session, student: Student):
        self.db = db
        self.student = student
        self.uni = db.query(University).filter(University.id == student.university_id).first()

    # career paths ------------------------------------------------------------
    def dept(self) -> Optional[Department]:
        return self.db.query(Department).filter(Department.id == self.student.department_id).first()

    def roles(self) -> List[CareerRole]:
        return self.db.query(CareerRole).filter(CareerRole.is_active.is_(True)).order_by(CareerRole.title).all()

    def suggested_codes(self) -> List[str]:
        paths = ((self.uni.academic_structure or {}) if self.uni else {}).get("career_paths") or {}
        d = self.dept()
        return list(paths.get(d.code, [])) if d else []

    def selected_titles(self) -> List[str]:
        return [g for g in (self.student.career_goals or []) if isinstance(g, str)]

    def options(self) -> Dict[str, Any]:
        roles = self.roles()
        sugg = self.suggested_codes()
        selected = self.selected_titles()
        skill_count = {r.id: self.db.query(RoleSkill).filter(RoleSkill.role_id == r.id).count() for r in roles}
        d = self.dept()
        items = [{
            "id": r.id, "code": r.code, "title": r.title, "description": r.description,
            "salary": r.average_salary_range, "demand": r.industry_demand, "skills": skill_count.get(r.id, 0),
            "suggested": r.code in sugg, "selected": r.title in selected,
            "rank": selected.index(r.title) if r.title in selected else None,
        } for r in roles]
        items.sort(key=lambda x: (x["rank"] if x["rank"] is not None else 99, not x["suggested"], x["title"]))
        return {"department": d.name if d else None, "department_code": d.code if d else None,
                "has_department_paths": bool(sugg), "roles": items, "selected": selected}

    def set_goals(self, role_ids: List[int]) -> Dict[str, Any]:
        if not 1 <= len(role_ids) <= 3:
            raise HTTPException(status_code=422, detail="Choose between one and three career paths.")
        by_id = {r.id: r for r in self.roles()}
        missing = [i for i in role_ids if i not in by_id]
        if missing:
            raise HTTPException(status_code=422, detail="One of those career paths is not available.")
        self.student.career_goals = [by_id[i].title for i in role_ids]  # first one drives readiness
        self.db.commit()
        return self.options()

    def role(self, role_id: Optional[int]) -> CareerRole:
        roles = self.roles()
        if role_id:
            r = next((x for x in roles if x.id == role_id), None)
        else:
            goals = self.selected_titles()
            r = next((x for x in roles if goals and x.title == goals[0]), None)
        if not r:
            raise HTTPException(status_code=404, detail="Choose a career path first.")
        return r

    # skills ------------------------------------------------------------------
    def my_skills(self) -> Dict[int, StudentSkill]:
        return {s.skill_id: s for s in self.db.query(StudentSkill).filter(StudentSkill.student_id == self.student.id).all()}

    def role_skills(self, role: CareerRole) -> List[Dict[str, Any]]:
        mine = self.my_skills()
        rows = (self.db.query(RoleSkill, Skill).join(Skill, Skill.id == RoleSkill.skill_id)
                .filter(RoleSkill.role_id == role.id).all())
        out = []
        for rs, sk in rows:
            m = mine.get(sk.id)
            have = LEVEL_RANK.get((m.proficiency_level or "").lower(), 0) if m else 0
            need = LEVEL_RANK.get((rs.min_proficiency or "intermediate").lower(), 2)
            out.append({"skill_id": sk.id, "name": sk.name, "category": sk.category, "required": rs.min_proficiency,
                        "importance": rs.importance, "core": bool(rs.is_mandatory), "weight": rs.importance_weight,
                        "level": m.proficiency_level if m else None, "verified": bool(m and m.is_verified),
                        "meets": have >= need})
        out.sort(key=lambda x: (not x["core"], -(x["weight"] or 0), x["name"]))
        return out

    def save_skills(self, items: List[Dict[str, Any]]) -> None:
        mine = self.my_skills()
        valid = {s.id for s in self.db.query(Skill.id).all()}
        for it in items:
            sid, level = int(it["skill_id"]), it.get("level")
            if sid not in valid:
                continue
            cur = mine.get(sid)
            if cur and cur.is_verified:
                continue  # faculty-verified levels are not overwritten by self-report
            if not level:
                if cur:
                    self.db.delete(cur)
                continue
            if level not in LEVELS:
                raise HTTPException(status_code=422, detail=f"Unknown level '{level}'.")
            if cur:
                cur.proficiency_level = level
            else:
                self.db.add(StudentSkill(student_id=self.student.id, skill_id=sid, proficiency_level=level, is_verified=False))
        self.db.commit()

    # live jobs + market demand ----------------------------------------------
    def jobs(self, role: CareerRole, where: Optional[str] = None) -> Dict[str, Any]:
        t0 = time.perf_counter()
        skills = self.role_skills(role)
        top = next((s["name"] for s in skills if s["core"]), skills[0]["name"] if skills else None)
        raw, source, cached = fetch_jobs(role.title, top, where)
        catalogue = catalogue_patterns(self.db.query(Skill).filter(Skill.university_id == self.student.university_id).all())
        evidence = self.my_skills()
        have = {s["name"] for s in skills if s["level"]}
        demand = {s["name"]: 0 for s in skills}
        generic = {"engineer", "developer", "analyst", "solutions", "specialist", "associate", "senior", "junior"}
        key_words = [w for w in re.findall(r"[a-z0-9+#]+", role.title.lower().replace("/", " ")) if w not in generic]
        jobs = []
        for j in raw:
            title = j["title"].lower().replace("-", " ").replace("fullstack", "full stack")
            title_fit = bool(key_words) and all(w in title for w in key_words) \
                or any(mentions(j["title"], s["name"]) for s in skills if s["core"])
            asked = [s["name"] for s in skills if mentions(j["text"], s["name"])]
            for n in asked:
                demand[n] += 1
            matched = [n for n in asked if n in have]
            missing = [n for n in asked if n not in have]
            relevant = title_fit or len(asked) >= 2
            # Match = share of the role's skills this job asks for that the student already has.
            score = round(100 * len(matched) / len(asked)) if len(asked) >= 2 or (asked and title_fit) else None
            jobs.append({k: j[k] for k in ("id", "title", "company", "location", "salary", "posted", "url", "source")}
                        | {"matched": matched, "missing": missing, "match": score, "relevant": relevant, "title_fit": title_fit,
                           "requirements": extract_requirements(j.get("description", ""), catalogue, evidence)})
        jobs.sort(key=lexical_job_key)
        eligible = [job for job in jobs if job["relevant"]] or jobs
        owned = [
            (skill.name, "institution_verified" if evidence[skill.id].is_verified else "student_declared")
            for skill, _ in catalogue.values() if skill.id in evidence
        ]
        ranked, ranking = rank_jobs(eligible, owned, settings.CAREER_RELATIONSHIP_RANKING)
        n = len(raw) or 1
        market = sorted([{"skill": k, "jobs": v, "share": round(100 * v / n), "you_have": k in have}
                         for k, v in demand.items()], key=lambda x: -x["jobs"])
        return {"role": role.title, "source": source, "cached": cached, "total": len(raw),
                "jobs": ranked[:20], "market": market, "ranking": ranking,
                "took_ms": int((time.perf_counter() - t0) * 1000)}

    def roadmap(self, role: CareerRole, where: Optional[str] = None, job_id: Optional[str] = None) -> Dict[str, Any]:
        skills = self.role_skills(role)
        target = {"type": "role", "id": role.id, "title": role.title}
        if job_id is not None:
            job = next((item for item in self.jobs(role, where)["jobs"] if item["id"] == job_id), None)
            if job is None:
                raise HTTPException(status_code=404, detail="Job is unavailable in this career feed.")
            target = {"type": "job", **{key: job[key] for key in ("id", "title", "source", "posted")}}
            requirements = job["requirements"]
        else:
            requirements = {"required": [], "preferred": [], "unknown": []}
            for skill in skills:
                group = "required" if skill["core"] else "preferred"
                requirements[group].append({
                    "name": skill["name"], "skill_id": skill["skill_id"],
                    "evidence": ("institution_verified" if skill["verified"] else "student_declared")
                    if skill["level"] else None,
                })
        evidence = self.my_skills()
        catalogue = catalogue_patterns(self.db.query(Skill).filter(Skill.university_id == self.student.university_id).all())
        owned = [
            (skill.name, "institution_verified" if evidence[skill.id].is_verified else "student_declared")
            for skill, _ in catalogue.values() if skill.id in evidence
        ]
        entries = self.db.query(RecommendationCatalogue).filter(
            RecommendationCatalogue.university_id == self.student.university_id,
            RecommendationCatalogue.status == "Active",
            RecommendationCatalogue.required_skill.is_not(None),
        ).order_by(RecommendationCatalogue.id).all()
        return {"target": target, **build_roadmap(requirements, owned, skills if job_id is None else [],
                                                   catalogue_resources(entries))}

    # AI career coach ---------------------------------------------------------
    @staticmethod
    def coach_provider_origin() -> Optional[str]:
        if not (settings.CAREER_COACH_ALLOW_EGRESS and settings.LLM_PROVIDER == "openai_compatible"
                and settings.LLM_API_KEY and settings.ASSISTANT_LLM_MODELS.strip()):
            return None
        try:
            url = urlsplit(settings.LLM_BASE_URL or "")
            if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
                return None
            return f"https://{url.netloc}"
        except ValueError:
            return None

    def coach(self, role: CareerRole, where: Optional[str] = None,
              *, approved_provider: Optional[str] = None) -> Dict[str, Any]:
        from app.services.placement_service import PlacementService  # existing readiness engine
        t0 = time.perf_counter()
        skills = self.role_skills(role)
        live = self.jobs(role, where)
        gaps = [m for m in live["market"] if not m["you_have"] and m["jobs"]]
        # Skills whose addition would make the most listings fully matched ("unlock")
        unlock = {}
        for j in live["jobs"]:
            if len(j["missing"]) == 1:
                unlock[j["missing"][0]] = unlock.get(j["missing"][0], 0) + 1
        learn = sorted(gaps, key=lambda g: (-(unlock.get(g["skill"], 0) * 3 + g["jobs"])))[:3]
        try:  # the same score the readiness table shows (self-reported skills count half until verified)
            score = PlacementService.calculate_placement_readiness(self.db, self.student.id, role.id).readiness_score
        except Exception:  # noqa: BLE001 — keep the existing readiness fallback
            score = None
        if score is None:
            core = [s for s in skills if s["core"]] or skills
            score = round(100 * sum(1 for s in core if s["meets"]) / max(1, len(core)))
        steps = [{"skill": g["skill"], "share": g["share"], "unlocks": unlock.get(g["skill"], 0),
                  "why": (f"Asked for in {g['share']}% of live {role.title} jobs"
                          + (f"; learning it fully matches {unlock[g['skill']]} more listings." if unlock.get(g["skill"]) else "."))}
                 for g in learn]
        strong = [m["skill"] for m in live["market"] if m["you_have"] and m["jobs"]][:3]
        text = (f"You're {round(score)}% ready for {role.title}. "
                + (f"Your {', '.join(strong)} {'is' if len(strong) == 1 else 'are'} in demand. " if strong else "")
                + (f"Learn {steps[0]['skill']} next: it appears in {steps[0]['share']}% of the {live['total']} live jobs we found." if steps
                   else "You cover the skills these listings ask for. Start applying and get your skills verified."))
        kind = "template"
        origin = self.coach_provider_origin()
        if origin and origin == approved_provider:
            facts = {"role": role.title, "readiness_percent": round(score), "skills_you_have": sorted(s["name"] for s in skills if s["level"]),
                     "jobs_found": live["total"], "learn_next": steps}
            prompt = ("You are a friendly career coach for a university student in India. Using ONLY these facts, write 2-3 "
                      "short sentences: how ready they are, what is already strong, and the single most valuable skill to "
                      "learn next and why (cite the % of live jobs). No bullet points, no invented numbers.\n\n" + json.dumps(facts))
            base = (settings.LLM_BASE_URL or "").rstrip("/")
            for model in [m.strip() for m in settings.ASSISTANT_LLM_MODELS.split(",") if m.strip()]:
                try:
                    r = httpx.post(f"{base}/chat/completions", timeout=settings.ASSISTANT_LLM_TIMEOUT_SECONDS,
                                   trust_env=False, follow_redirects=False,
                                   headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"},
                                   json={"model": model, "temperature": 0.4, "max_tokens": 220,
                                         "messages": [{"role": "user", "content": prompt}]})
                    if r.status_code == 200:
                        out = (r.json()["choices"][0]["message"].get("content") or "").strip()
                        if out:
                            text, kind = out, "ai"
                            break
                except Exception:  # noqa: BLE001 — try the next configured coach model
                    continue
        return {"role": role.title, "readiness": round(score), "summary": text, "kind": kind, "learn_next": steps,
                "strengths": strong, "jobs_found": live["total"], "source": live["source"],
                "took_ms": int((time.perf_counter() - t0) * 1000)}
