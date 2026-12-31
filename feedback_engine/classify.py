"""Decide what a piece of feedback is about, whether it needs action, and how urgent it is.

Everything here is rules, so each result can be explained: `reasons` lists what moved the score.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .safety import check_safety

HERE = Path(__file__).parent
PRIORITIES = {1: "Urgent", 2: "High", 3: "Normal", 4: "Low"}
KINDS = {
    "problem": "Problem",
    "request": "Suggestion",
    "question": "Question",
    "praise": "Praise",
    "unclear": "Needs a look",
}

# Safety check results -> the category that owns them. Hygiene and conduct are serious but not always urgent.
SAFETY_CATEGORY = {
    "physical_safety": "safety_hazard",
    "allergens": "food_product_safety",
    "hygiene": "cleanliness",
    "staff_misconduct": "staff_conduct",
}
SAFETY_FLOOR = {"physical_safety": 88, "allergens": 86, "hygiene": 66, "staff_misconduct": 82}
SAFETY_REASON = {
    "physical_safety": "Someone could get hurt",
    "allergens": "Allergy or illness risk",
    "hygiene": "Hygiene risk",
    "staff_misconduct": "Serious conduct report",
}


@dataclass
class Result:
    kind: str
    category: str
    team: str
    score: int
    priority: int
    safety: bool = False
    reasons: list[str] = field(default_factory=list)

    @property
    def needs_task(self) -> bool:
        return self.kind in ("problem", "request", "question")


def priority_for(score: float) -> int:
    return 1 if score >= 80 else 2 if score >= 55 else 3 if score >= 30 else 4


_WORD = r"0-9A-Za-z_\u0900-\u0DFF"


def _compile(phrases: list[str]) -> re.Pattern[str] | None:
    if not phrases:
        return None
    parts = []
    for phrase in sorted(phrases, key=len, reverse=True):
        body = re.escape(phrase.rstrip("*").lower()).replace(r"\ ", r"\s+")
        parts.append(body + (rf"[{_WORD}]*" if phrase.endswith("*") else ""))
    return re.compile(rf"(?<![{_WORD}])(?:{'|'.join(parts)})(?![{_WORD}])")


@dataclass
class _Rules:
    categories: dict[str, dict[str, Any]]
    patterns: dict[str, tuple[re.Pattern[str] | None, re.Pattern[str] | None]]
    complaint: re.Pattern[str]
    praise: re.Pattern[str]
    request: re.Pattern[str]
    question: re.Pattern[str]
    boosts: list[tuple[int, str, re.Pattern[str]]]
    safety: dict[str, Any]


@lru_cache(maxsize=1)
def rules() -> _Rules:
    raw = yaml.safe_load((HERE / "categories.yaml").read_text(encoding="utf-8"))
    return _Rules(
        categories=raw["categories"],
        patterns={k: (_compile(c["problem"]), _compile(c["topic"])) for k, c in raw["categories"].items()},
        complaint=_compile(raw["complaint_words"]),
        praise=_compile(raw["praise_words"]),
        request=_compile(raw["request_words"]),
        question=_compile(raw["question_words"]),
        boosts=[(b["points"], b["reason"], _compile(b["words"])) for b in raw["boosts"]],
        safety=yaml.safe_load((HERE / "safety.yaml").read_text(encoding="utf-8")),
    )


def categories() -> dict[str, dict[str, Any]]:
    return rules().categories


def teams() -> list[str]:
    return list(dict.fromkeys(c["team"] for c in categories().values()))


_NEGATED = re.compile(r"\b(?:no|not|never|without|any|zero|koi)\s+(?:\w+\s+){0,2}$")
# "not working" and similar must survive the negation test, so it only looks at words before the match.


def _hits(pattern: re.Pattern[str] | None, text: str, negatable: bool = True) -> list[str]:
    if pattern is None:
        return []
    found = []
    for match in pattern.finditer(text):
        if negatable and _NEGATED.search(text[max(0, match.start() - 30) : match.start()]):
            continue
        found.append(match.group(0))
    return found


_SPOILED = re.compile(r"expired|rotten|spoil|worm|maggot|fung|mould|mold|contaminat|keeda|keede|sada hua|baasi")


def classify(text: str, rating: float | None = None) -> Result:
    r = rules()
    low = " ".join(text.lower().replace("’", "'").split())
    safety = check_safety(text, r.safety)

    best, best_weight, strong = "other", 0.0, False
    for name, (problem, topic) in r.patterns.items():
        problems = _hits(problem, low)
        weight = 3.0 * len(set(problems)) + 1.0 * len(set(_hits(topic, low, False)))
        if problems and r.categories[name]["base"] >= 80:
            weight += 100  # a serious report wins over everyday ones in the same message
        if weight > best_weight:
            best, best_weight = name, weight
        strong = strong or bool(problems)

    complaints = _hits(r.complaint, low)
    praises = _hits(r.praise, low)
    request = r.request.search(low) is not None
    question = r.question.search(low) is not None or low.endswith("?")
    bad_rating = rating is not None and rating <= 2
    good_rating = rating is not None and rating >= 4

    mostly_praise = good_rating and len(praises) >= len(complaints)
    hazard = safety.flagged and not safety.hypothetical
    if hazard or strong or bad_rating or (complaints and not mostly_praise):
        kind = "problem"
    elif request:
        kind = "request"
    elif question:
        kind = "question"
    elif praises or good_rating:
        kind = "praise"
    else:
        kind = "unclear"

    reasons: list[str] = []
    if kind != "problem":
        score = {"request": 20, "question": 30, "praise": 0, "unclear": 10}[kind]
        category = best if best_weight else "other"
        info = r.categories[category]
        if kind == "question":
            reasons.append("Someone is waiting for an answer")
        return Result(kind, category, info["team"], score, priority_for(score), False, reasons)

    score = float(r.categories[best]["base"])
    category = best
    if hazard:
        domain = max(safety.domains, key=lambda d: SAFETY_FLOOR.get(d, 0))
        floor = SAFETY_FLOOR.get(domain, 60)
        if floor > score:
            score, category = float(floor), SAFETY_CATEGORY.get(domain, category)
            if domain == "hygiene" and _SPOILED.search(low):
                category = "food_product_safety"
        reasons.append(SAFETY_REASON.get(domain, "Safety risk"))
    reasons.append(f"{r.categories[category]['label']} starts at {PRIORITIES[priority_for(score)].lower()}")

    for points, reason, pattern in r.boosts:
        if pattern.search(low):
            score += points
            reasons.append(reason)
    if rating is not None and rating <= 1:
        score += 8
        reasons.append("Lowest rating")
    elif rating is not None and rating <= 2:
        score += 4
        reasons.append("Low rating")
    elif good_rating:
        score -= 8
        reasons.append("Good rating overall")

    # Wording alone can't make an everyday issue urgent; that needs a serious category or a work stoppage.
    stopped = "Work or sales have stopped" in reasons
    if r.categories[category]["base"] < 50 and not hazard and not stopped:
        score = min(score, 79)
    score = int(max(5, min(100, score)))
    return Result(kind, category, r.categories[category]["team"], score, priority_for(score), hazard, reasons)


_STOP = frozenset(
    """
    the a an and or but to of in on at is are was were be been it its this that these those i we you he she
    they my our your his her their me us them for with from by as so very too not no have has had do does did
    will would can could there here when then than after before again please sir madam hai hain tha thi ka ki
    ke ko se mein main aur bhi nahi still since again yet ho gaya raha rahi kar store shop branch customer
    customers one two
    """.split()
)


_NOT_A_NAME = frozenset(
    """
    for from about around over under after before than past last next every only paid charged waited took wait
    until till gave rated least almost nearly within january february march april may june july august
    september october november december jan feb mar apr jun jul aug sep oct nov dec
    """.split()
)


def tokens(text: str) -> set[str]:
    """Meaningful words, lightly stemmed, used to tell whether two reports describe the same thing."""
    out = set()
    for word in re.findall(rf"[{_WORD}]+", text.lower()):
        if len(word) < 3 or word in _STOP:
            continue
        for ending in ("ing", "ed", "es", "s"):
            if word.isascii() and word.endswith(ending) and len(word) - len(ending) >= 4:
                word = word[: -len(ending)]
                break
        out.add(word)
    # "freezer 2" and "order 1042" name one particular thing, so keep the number with its noun
    for noun, number in re.findall(rf"([{_WORD}]{{3,}})\s+(?:no\.?\s*|number\s+|#)?(\d{{1,8}})\b", text.lower()):
        if noun not in _STOP and noun not in _NOT_A_NAME:
            out.add(f"{noun}#{number}")
    return out


def names_differ(a: set[str], b: set[str]) -> bool:
    """True when two reports name different numbered things, such as freezer 2 and freezer 4."""

    def named(words: set[str]) -> dict[str, set[str]]:
        found: dict[str, set[str]] = {}
        for word in words:
            if "#" in word:
                noun, number = word.split("#")
                found.setdefault(noun, set()).add(number)
        return found

    left, right = named(a), named(b)
    return any(not left[noun] & right[noun] for noun in left.keys() & right.keys())


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_NUMBER = re.compile(r"(?<!\w)(?:\+?\d[\d -]{7,}\d)(?!\w)")


def mask(text: str) -> str:
    """Hide email addresses, phone numbers and other long numbers in titles, lists and exports."""
    return _NUMBER.sub("[number]", _EMAIL.sub("[email]", text))


def make_title(text: str, limit: int = 90) -> str:
    """The sentence that says most clearly what is wrong, cut at a word."""
    r = rules()
    parts = [p.strip(" -–•") for p in re.split(r"(?<=[.!?।])\s+|\n+", mask(text)) if p.strip(" -–•.")] or [text]

    def strength(part: str) -> int:
        low = part.lower().replace("’", "'")
        points = 4 * any(p and p.search(low) for p, _ in r.patterns.values()) + 4 * check_safety(part, r.safety).flagged
        return max(points, int(bool(r.complaint.search(low)))) - 2 * (points == 0 and len(part.split()) < 3)

    pick = max(parts[:12], key=strength)  # the first of equals wins
    pick = " ".join(pick.split()).rstrip(".")
    pick = pick[:1].upper() + pick[1:]
    return pick if len(pick) <= limit else pick[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
