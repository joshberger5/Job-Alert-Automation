import json
import re
from pathlib import Path
from typing import cast

from application.resume_profile_builder import _load_taxonomy

FEEDBACK_WEIGHT: float = 0.5
_FEEDBACK_PATH: Path = Path("feedback.json")  # relative to CWD (project root)
_THRESHOLD: int = 3

# A vote stores only the job's title, company and reason tags, so each tag is
# mapped to the part of the job it is about. Tags must match candidate_profile.yaml.
_COMPANY_REASONS: frozenset[str] = frozenset({"good company", "bad company"})
_LEVEL_REASONS: frozenset[str] = frozenset({"right level", "too senior", "too junior"})
_TECH_REASONS: frozenset[str] = frozenset({"great tech stack", "wrong tech stack"})
_TITLE_REASONS: frozenset[str] = frozenset({"not relevant title"})
# Nothing in a vote record says what these refer to, so they don't affect scores.
_UNSCORED_REASONS: frozenset[str] = frozenset({
    "contract/not permanent", "wrong location", "interesting domain", "great pay",
})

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


class FeedbackBiasService:

    def __init__(self) -> None:
        self._taxonomy: frozenset[str] = _load_taxonomy()
        self._bias_map: dict[str, int] = self._load_bias_map()

    def _reason_signals(self, reason: str, title: str, company: str) -> set[str]:
        """What a reason tag says about the voted job, as comparable signals."""
        if reason in _COMPANY_REASONS:
            return _company_signals(company)
        if reason in _LEVEL_REASONS:
            return _level_signals(title)
        if reason in _TECH_REASONS:
            return _tech_signals(title, self._taxonomy)
        if reason in _TITLE_REASONS:
            return _title_signals(title)
        if not reason or reason in _UNSCORED_REASONS:
            return set()
        return {f"text:{reason}"}  # custom tag: match it literally in the job text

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
                title: str = str(entry.get("title", ""))
                company: str = str(entry.get("company", ""))
                signals: set[str] = set()
                for raw_reason in reasons_raw:
                    signals |= self._reason_signals(_normalize(str(raw_reason)), title, company)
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
        title: str = "",
        company: str = "",
    ) -> tuple[int, dict[str, int], float]:
        """Apply feedback bias multiplier. Returns (final_score, breakdown, clamped_multiplier)."""
        if not self._bias_map:
            return base_score, base_breakdown, 1.0

        multiplier: float = 1.0
        content_lower: str = job_content.lower()
        job_signals: set[str] = (
            _company_signals(company)
            | _level_signals(title)
            | _tech_signals(title, self._taxonomy)
            | _title_signals(title)
        )
        for signal, net_votes in self._bias_map.items():
            if abs(net_votes) < _THRESHOLD:
                continue
            kind, _, term = signal.partition(":")
            if signal in job_signals or (
                kind == "text" and re.search(r"\b" + re.escape(term) + r"\b", content_lower)
            ):
                adjustment: float = net_votes * FEEDBACK_WEIGHT
                multiplier += adjustment

        clamped: float = max(0.5, min(2.0, multiplier))
        final_score: int = round(base_score * clamped)
        breakdown: dict[str, int] = dict(base_breakdown)
        breakdown["feedback_score_delta"] = final_score - base_score
        return final_score, breakdown, clamped
