import json
import re
from pathlib import Path
from typing import cast

from application.resume_profile_builder import _load_taxonomy
from domain.job import Job
from domain.salary_range import SalaryRange

FEEDBACK_WEIGHT: float = 0.5
_FEEDBACK_PATH: Path = Path("feedback.json")  # relative to CWD (project root)
_THRESHOLD: int = 3

# What each reason on the feedback page is about. Adding one here also needs a case
# in tests/test_feedback_bias_service.py.
# A vote doesn't record a job's industry, so "interesting domain" follows the company.
_COMPANY_REASONS: frozenset[str] = frozenset({"good company", "bad company", "interesting domain"})
_LEVEL_REASONS: frozenset[str] = frozenset({"right level", "too senior", "too junior"})
_TECH_REASONS: frozenset[str] = frozenset({"great tech stack", "wrong tech stack"})
_TITLE_REASONS: frozenset[str] = frozenset({"not relevant title"})
_LOCATION_REASONS: frozenset[str] = frozenset({"wrong location"})
_CONTRACT_REASONS: frozenset[str] = frozenset({"contract/not permanent"})
_PAY_REASONS: frozenset[str] = frozenset({"great pay"})
BUILT_IN_REASONS: frozenset[str] = (
    _COMPANY_REASONS | _LEVEL_REASONS | _TECH_REASONS | _TITLE_REASONS
    | _LOCATION_REASONS | _CONTRACT_REASONS | _PAY_REASONS
)

_CONTRACT_SIGNAL: str = "contract:yes"
_CONTRACT_TITLE: re.Pattern[str] = re.compile(r"(?<!smart )\b(?:contract|contractor|temporary)\b")
_CONTRACT_TEXT: re.Pattern[str] = re.compile(
    r"(?<!not a )\bcontract (?:position|role|opportunity|assignment)\b"
    r"|\bcontract[- ]to[- ]hire\b"
    r"|\b\d+[- ](?:month|year)s? contract\b"
)
_MIN_ANNUAL_PAY: int = 10_000  # smaller figures are hourly or monthly, so not comparable

_LEVEL_WORDS: dict[str, str] = {
    "intern": "intern", "entry": "entry", "entry-level": "entry",
    "junior": "junior", "jr": "junior", "associate": "associate",
    "mid": "mid", "mid-level": "mid", "senior": "senior", "sr": "senior",
    "staff": "staff", "principal": "principal", "lead": "lead",
    "i": "i", "ii": "ii", "iii": "iii", "iv": "iv",
}


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def _title_words(title: str) -> set[str]:
    return {w.strip(".-") for w in re.findall(r"[a-z0-9+#.-]+", title.lower())}


def _company_signals(company: str) -> set[str]:
    name: str = _normalize(company)
    return {f"company:{name}"} if name else set()


def _level_signals(title: str) -> set[str]:
    return {f"level:{_LEVEL_WORDS[w]}" for w in _title_words(title) if w in _LEVEL_WORDS}


def _tech_signals(title: str, taxonomy: frozenset[str]) -> set[str]:
    return {f"tech:{w}" for w in _title_words(title) if w in taxonomy}


def _title_signals(title: str) -> set[str]:
    name: str = _normalize(title)
    return {f"title:{name}"} if name else set()


def _location_signals(location: str) -> set[str]:
    """The city, or the whole text for remote jobs so 'Remote, Canada' isn't 'Remote, US'."""
    full: str = _normalize(location)
    city: str = full.split(",")[0].strip()
    if not city or re.fullmatch(r"\d+ locations", city):
        return set()
    return {f"location:{full if city == 'remote' else city}"}


def _is_contract(job: Job) -> bool:
    return (
        "contract" in (job.employment_type or "").lower()
        or _CONTRACT_TITLE.search(job.title.lower()) is not None
        or _CONTRACT_TEXT.search(job.description.lower()) is not None
    )


def _annual_pay(salary: str | None) -> int | None:
    top: int | None = SalaryRange.from_raw(salary).maximum
    return top if top is not None and top >= _MIN_ANNUAL_PAY else None


def unrecognized_reasons(reasons: list[str]) -> list[str]:
    """Configured reasons that only count when a job's text contains the same words."""
    return [r for r in reasons if _normalize(r) not in BUILT_IN_REASONS]


class FeedbackBiasService:

    def __init__(self) -> None:
        self._taxonomy: frozenset[str] = _load_taxonomy()
        self._pay_votes: list[tuple[int, int]] = []  # (annual pay, vote)
        self._bias_map: dict[str, int] = self._load_bias_map()

    def _reason_signals(self, reason: str, title: str, company: str, location: str) -> set[str]:
        """What a reason tag says about the voted job, as comparable signals."""
        if reason in _COMPANY_REASONS:
            return _company_signals(company)
        if reason in _LEVEL_REASONS:
            return _level_signals(title)
        if reason in _TECH_REASONS:
            return _tech_signals(title, self._taxonomy)
        if reason in _TITLE_REASONS:
            return _title_signals(title)
        if reason in _LOCATION_REASONS:
            return _location_signals(location)
        if reason in _CONTRACT_REASONS:
            return {_CONTRACT_SIGNAL}
        if not reason or reason in _PAY_REASONS:  # pay is compared, not matched
            return set()
        return {f"text:{reason}"}  # custom tag: match it literally in the job text

    def _job_signals(self, job: Job) -> set[str]:
        return (
            _company_signals(job.company)
            | _level_signals(job.title)
            | _tech_signals(job.title, self._taxonomy)
            | _title_signals(job.title)
            | _location_signals(job.location)
            | ({_CONTRACT_SIGNAL} if _is_contract(job) else set())
        )

    def _load_bias_map(self) -> dict[str, int]:
        if not _FEEDBACK_PATH.exists():
            return {}
        try:
            with open(_FEEDBACK_PATH, "r", encoding="utf-8") as f:
                votes: list[dict[str, object]] = json.load(f)
            bias: dict[str, int] = {}
            for entry in votes:
                vote_raw: object = entry.get("vote", 0)
                vote: int
                if str(vote_raw) in ("+1", "1"):
                    vote = 1
                elif str(vote_raw) in ("-1",):
                    vote = -1
                else:
                    try:
                        numeric: float = float(str(vote_raw))
                        int_val: int = int(numeric)
                        vote = 1 if int_val > 0 else -1
                    except (ValueError, TypeError):
                        continue
                reasons_raw: list[object] = cast(list[object], entry.get("reasons", []))
                title: str = str(entry.get("title") or "")
                company: str = str(entry.get("company") or "")
                location: str = str(entry.get("location") or "")
                pay: int | None = _annual_pay(str(entry.get("salary", "")))
                reasons: set[str] = {_normalize(str(r)) for r in reasons_raw}
                signals: set[str] = set()
                for reason in reasons:
                    signals |= self._reason_signals(reason, title, company, location)
                if pay is not None and reasons & _PAY_REASONS:
                    self._pay_votes.append((pay, vote))
                for signal in signals:
                    bias[signal] = bias.get(signal, 0) + vote
            return bias
        except Exception:
            return {}

    def apply(
        self,
        base_score: int,
        job_content: str,
        base_breakdown: dict[str, int],
        job: Job | None = None,
    ) -> tuple[int, dict[str, int], float]:
        """Apply feedback bias multiplier. Returns (final_score, breakdown, clamped_multiplier)."""
        if not self._bias_map and not self._pay_votes:
            return base_score, base_breakdown, 1.0

        multiplier: float = 1.0
        content_lower: str = job_content.lower()
        job_signals: set[str] = self._job_signals(job) if job is not None else set()
        for signal, net_votes in self._bias_map.items():
            if abs(net_votes) < _THRESHOLD:
                continue
            kind, _, term = signal.partition(":")
            if signal in job_signals or (
                kind == "text" and re.search(r"\b" + re.escape(term) + r"\b", content_lower)
            ):
                adjustment: float = net_votes * FEEDBACK_WEIGHT
                multiplier += adjustment

        pay: int | None = _annual_pay(job.salary) if job is not None else None
        if pay is not None:
            pay_votes: int = sum(vote for amount, vote in self._pay_votes if pay >= amount)
            if abs(pay_votes) >= _THRESHOLD:
                multiplier += pay_votes * FEEDBACK_WEIGHT

        clamped: float = max(0.5, min(2.0, multiplier))
        final_score: int = round(base_score * clamped)
        breakdown: dict[str, int] = dict(base_breakdown)
        breakdown["feedback_score_delta"] = final_score - base_score
        return final_score, breakdown, clamped
