"""Tests for TitleFilterService — the keyword stage followed by the optional LLM stage."""
from application.job_record import JobRecord
from application.title_filter_service import TitleFilterService
from domain.candidate_profile import CandidateProfile

_PROFILE: CandidateProfile = CandidateProfile(
    preferred_locations=[],
    remote_allowed=True,
    ideal_max_experience_years=2,
    core_skills={"java": 4},
    secondary_skills={},
)


class _FakeFilter:
    """Approves a fixed set of IDs and records which jobs it was asked about."""

    def __init__(self, approved: set[str]) -> None:
        self._approved: set[str] = approved
        self.calls: list[list[str]] = []

    def filter_by_title(self, records: list[JobRecord], profile: CandidateProfile) -> set[str]:
        self.calls.append([r["id"] for r in records])
        return {r["id"] for r in records} & self._approved


def _records(**results: str) -> list[JobRecord]:
    return [JobRecord(id=job_id, title=job_id, result=result) for job_id, result in results.items()]


def _results(records: list[JobRecord]) -> dict[str, str]:
    return {r["id"]: r["result"] for r in records}


def test_keyword_rejection_only_changes_qualified_jobs() -> None:
    records: list[JobRecord] = _records(
        good="qualified", bad="qualified", low="scored_out", dup="duplicate", gone="filtered_out"
    )
    keyword: _FakeFilter = _FakeFilter({"good"})
    returned: list[JobRecord] = TitleFilterService(keyword).apply(records, _PROFILE)

    assert keyword.calls == [["good", "bad", "low"]]
    assert _results(returned) == {
        "good": "qualified", "bad": "llm_filtered", "low": "scored_out",
        "dup": "duplicate", "gone": "filtered_out",
    }
    assert not any("llm_relevant" in r for r in returned)


def test_llm_only_sees_keyword_approved_jobs() -> None:
    records: list[JobRecord] = _records(
        good="qualified", bad="qualified", low="scored_out", low_bad="scored_out", dup="duplicate"
    )
    llm: _FakeFilter = _FakeFilter({"good", "low"})
    TitleFilterService(_FakeFilter({"good", "low"}), llm).apply(records, _PROFILE)
    assert llm.calls == [["good", "low"]]


def test_llm_rejects_qualified_and_flags_relevant_scored_out() -> None:
    records: list[JobRecord] = _records(
        keep="qualified", drop="qualified", maybe="scored_out", nope="scored_out"
    )
    everything: set[str] = {"keep", "drop", "maybe", "nope"}
    llm: _FakeFilter = _FakeFilter({"keep", "maybe"})
    returned: list[JobRecord] = TitleFilterService(_FakeFilter(everything), llm).apply(records, _PROFILE)

    assert _results(returned) == {
        "keep": "qualified", "drop": "llm_filtered", "maybe": "scored_out", "nope": "scored_out",
    }
    assert [r["id"] for r in returned if r.get("llm_relevant")] == ["maybe"]


def test_llm_not_called_when_keyword_filter_rejects_everything() -> None:
    llm: _FakeFilter = _FakeFilter(set())
    TitleFilterService(_FakeFilter(set()), llm).apply(_records(bad="qualified"), _PROFILE)
    assert llm.calls == []
