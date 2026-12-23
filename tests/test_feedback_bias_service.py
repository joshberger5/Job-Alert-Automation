import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from application.feedback_bias_service import (
    BUILT_IN_REASONS,
    FeedbackBiasService,
    unrecognized_reasons,
)
from domain.job import Job


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write_feedback(tmp_path: Path, entries: list[dict[str, object]]) -> Path:
    p: Path = tmp_path / "feedback.json"
    p.write_text(json.dumps(entries), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# SCORE-04: Multiplier behavior tests
# ---------------------------------------------------------------------------


def test_multiplier_is_one_when_no_feedback_file() -> None:
    """When feedback.json does not exist, apply() returns base score and multiplier 1.0."""
    with patch("application.feedback_bias_service._FEEDBACK_PATH", Path("/nonexistent/feedback.json")):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, _, multiplier = svc.apply(10, "java developer", {})

    assert final_score == 10
    assert multiplier == 1.0


def test_token_below_threshold_does_not_apply(tmp_path: Path) -> None:
    """Tokens with |net_votes| < 3 do not affect the multiplier."""
    # 2 upvotes for "java" — net = 2, below threshold of 3
    entries: list[dict[str, object]] = [
        {"job_id": "a", "reasons": ["java"], "vote": "+1"},
        {"job_id": "b", "reasons": ["java"], "vote": "+1"},
    ]
    feedback_path: Path = _write_feedback(tmp_path, entries)

    with patch("application.feedback_bias_service._FEEDBACK_PATH", feedback_path):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, _, multiplier = svc.apply(10, "java developer", {})

    assert multiplier == 1.0
    assert final_score == 10


def test_token_at_threshold_boosts_score(tmp_path: Path) -> None:
    """Token with net_votes == 3 contributes; score for matching job content increases."""
    entries: list[dict[str, object]] = [
        {"job_id": "a", "reasons": ["java"], "vote": "+1"},
        {"job_id": "b", "reasons": ["java"], "vote": "+1"},
        {"job_id": "c", "reasons": ["java"], "vote": "+1"},
    ]
    feedback_path: Path = _write_feedback(tmp_path, entries)

    with patch("application.feedback_bias_service._FEEDBACK_PATH", feedback_path):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, _, multiplier = svc.apply(10, "java developer", {})

    assert final_score > 10
    assert multiplier > 1.0


def test_multiplier_clamped_at_minimum(tmp_path: Path) -> None:
    """Strong negative votes clamp multiplier to 0.5; final_score >= round(base * 0.5)."""
    # 10 downvotes each for several tokens found in job content → multiplier goes very negative
    tokens: list[str] = ["java", "python", "sql", "react", "linux"]
    entries: list[dict[str, object]] = [
        {"job_id": f"job-{t}-{i}", "reasons": [t], "vote": "-1"}
        for t in tokens
        for i in range(10)
    ]
    feedback_path: Path = _write_feedback(tmp_path, entries)
    job_content: str = "java python sql react linux developer"

    with patch("application.feedback_bias_service._FEEDBACK_PATH", feedback_path):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, _, multiplier = svc.apply(10, job_content, {})

    assert multiplier == 0.5
    assert final_score >= round(10 * 0.5)


def test_multiplier_clamped_at_maximum(tmp_path: Path) -> None:
    """Strong positive votes clamp multiplier to 2.0; final_score <= round(base * 2.0)."""
    tokens: list[str] = ["java", "python", "sql", "react", "linux"]
    entries: list[dict[str, object]] = [
        {"job_id": f"job-{t}-{i}", "reasons": [t], "vote": "+1"}
        for t in tokens
        for i in range(10)
    ]
    feedback_path: Path = _write_feedback(tmp_path, entries)
    job_content: str = "java python sql react linux developer"

    with patch("application.feedback_bias_service._FEEDBACK_PATH", feedback_path):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, _, multiplier = svc.apply(10, job_content, {})

    assert multiplier == 2.0
    assert final_score <= round(10 * 2.0)


def test_feedback_score_delta_in_breakdown(tmp_path: Path) -> None:
    """Returned breakdown includes 'feedback_score_delta' when multiplier is applied."""
    entries: list[dict[str, object]] = [
        {"job_id": f"job-{i}", "reasons": ["java"], "vote": "+1"}
        for i in range(3)
    ]
    feedback_path: Path = _write_feedback(tmp_path, entries)

    with patch("application.feedback_bias_service._FEEDBACK_PATH", feedback_path):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, breakdown, _ = svc.apply(10, "java developer", {"core:java": 10})

    assert "feedback_score_delta" in breakdown
    assert isinstance(breakdown["feedback_score_delta"], int)
    assert breakdown["feedback_score_delta"] == final_score - 10


def test_no_match_in_content_multiplier_stays_one(tmp_path: Path) -> None:
    """Even with threshold-passing tokens, no match in job_content → multiplier stays 1.0."""
    entries: list[dict[str, object]] = [
        {"job_id": f"job-{i}", "reasons": ["java"], "vote": "+1"}
        for i in range(3)
    ]
    feedback_path: Path = _write_feedback(tmp_path, entries)

    with patch("application.feedback_bias_service._FEEDBACK_PATH", feedback_path):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, _, multiplier = svc.apply(10, "python developer with c++ skills", {})

    assert multiplier == 1.0
    assert final_score == 10


def test_parse_error_in_feedback_json_treated_as_empty(tmp_path: Path) -> None:
    """A malformed feedback.json is treated as missing — bias_map empty, multiplier 1.0."""
    bad_path: Path = tmp_path / "feedback.json"
    bad_path.write_text("not valid json", encoding="utf-8")

    with patch("application.feedback_bias_service._FEEDBACK_PATH", bad_path):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, _, multiplier = svc.apply(10, "java developer", {})

    assert multiplier == 1.0
    assert final_score == 10


def test_negative_vote_normalization(tmp_path: Path) -> None:
    """Vote values '-1' (string), -1 (int) all normalize correctly."""
    entries: list[dict[str, object]] = [
        {"job_id": "a", "reasons": ["java"], "vote": "-1"},
        {"job_id": "b", "reasons": ["java"], "vote": "-1"},
        {"job_id": "c", "reasons": ["java"], "vote": "-1"},
    ]
    feedback_path: Path = _write_feedback(tmp_path, entries)

    with patch("application.feedback_bias_service._FEEDBACK_PATH", feedback_path):
        svc: FeedbackBiasService = FeedbackBiasService()
        final_score, _, multiplier = svc.apply(10, "java developer", {})

    # net = -3, multiplier = 1.0 + (-3 * 0.5) = -0.5, clamped to 0.5
    assert multiplier == 0.5
    assert final_score == round(10 * 0.5)


def test_multi_reason_accumulates_independently(tmp_path: Path) -> None:
    """Every reason in a record counts, not just the first."""
    entries: list[dict[str, object]] = [
        {"job_id": f"job-{i}", "reasons": ["java", "spring boot"], "vote": "+1"}
        for i in range(3)
    ]
    feedback_path: Path = _write_feedback(tmp_path, entries)

    with patch("application.feedback_bias_service._FEEDBACK_PATH", feedback_path):
        svc: FeedbackBiasService = FeedbackBiasService()

    assert svc.apply(10, "java developer", {})[2] == 2.0
    assert svc.apply(10, "spring boot developer", {})[2] == 2.0
    assert svc.apply(10, "python developer", {})[2] == 1.0


# ---------------------------------------------------------------------------
# Built-in reasons
# ---------------------------------------------------------------------------


def _job(**fields: Any) -> Job:
    base: dict[str, Any] = {
        "id": "x", "title": "Developer", "company": "Other", "location": "Tampa, FL", "description": "",
    }
    return Job(**{**base, **fields})


# The job every vote below is cast on.
_VOTED: dict[str, object] = {
    "title": "Senior Java Engineer",
    "company": "Acme Corp",
    "location": "Austin, TX",
    "salary": "$100,000 - $150,000",
}


def _service_with_votes(tmp_path: Path, vote: str, reasons: list[str], count: int = 3, **voted: object) -> FeedbackBiasService:
    entry: dict[str, object] = {**_VOTED, **voted, "vote": vote, "reasons": reasons}
    with patch("application.feedback_bias_service._FEEDBACK_PATH", _write_feedback(tmp_path, [entry] * count)):
        return FeedbackBiasService()


def _multiplier(svc: FeedbackBiasService, job: Job) -> float:
    return svc.apply(10, f"{job.description} {job.title}", {}, job=job)[2]


# reason, vote, a job it should affect, a job it should not
_REASON_CASES: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = [
    ("Good company", "+1", {"company": "ACME Corp"}, {"company": "Acme Labs"}),
    ("Bad company", "-1", {"company": "ACME Corp"}, {"company": "Acme Labs"}),
    ("Interesting domain", "+1", {"company": "ACME Corp"}, {"company": "Acme Labs"}),
    ("Right level", "+1", {"title": "Sr. Developer"}, {"title": "Developer II"}),
    ("Too senior", "-1", {"title": "Sr. Developer"}, {"title": "Developer II"}),
    ("Too junior", "-1", {"title": "Sr. Developer"}, {"title": "Developer II"}),
    ("Great tech stack", "+1", {"title": "Java Developer"}, {"title": "JavaScript Developer"}),
    ("Wrong tech stack", "-1", {"title": "Java Developer"}, {"title": "JavaScript Developer"}),
    ("Not relevant title", "-1", {"title": "senior java  engineer"}, {"title": "Java Engineer"}),
    ("Wrong location", "-1", {"location": "Austin, Texas"}, {"location": "Dallas, TX"}),
    ("Contract/not permanent", "-1", {"employment_type": "contractor"}, {"employment_type": "full-time"}),
    ("Great pay", "+1", {"salary": "$150,000"}, {"salary": "$149,999"}),
]


@pytest.mark.parametrize(("reason", "vote", "similar", "different"), _REASON_CASES)
def test_reason_changes_scores_of_similar_jobs_only(
    tmp_path: Path, reason: str, vote: str, similar: dict[str, Any], different: dict[str, Any]
) -> None:
    svc: FeedbackBiasService = _service_with_votes(tmp_path, vote, [reason])
    assert _multiplier(svc, _job(**similar)) == (2.0 if vote == "+1" else 0.5)
    assert _multiplier(svc, _job(**different)) == 1.0


def test_every_built_in_reason_has_a_case_above() -> None:
    """Guards the code's own list, not candidate_profile.yaml, so editing settings can't fail it."""
    assert {reason.lower() for reason, *_ in _REASON_CASES} == BUILT_IN_REASONS


def test_reason_needs_three_net_votes(tmp_path: Path) -> None:
    for reason, vote, similar, _ in _REASON_CASES:
        svc: FeedbackBiasService = _service_with_votes(tmp_path, vote, [reason], count=2)
        assert _multiplier(svc, _job(**similar)) == 1.0, reason


def test_opposite_votes_cancel_out(tmp_path: Path) -> None:
    """'Right level' and 'Too senior' votes on the same level net against each other."""
    up: dict[str, object] = {"vote": "+1", "reasons": ["Right level"], "title": "Senior Engineer"}
    down: dict[str, object] = {"vote": "-1", "reasons": ["Too senior"], "title": "Senior Engineer"}
    path: Path = _write_feedback(tmp_path, [up] * 3 + [down] * 3)
    with patch("application.feedback_bias_service._FEEDBACK_PATH", path):
        svc: FeedbackBiasService = FeedbackBiasService()
    assert _multiplier(svc, _job(title="Senior Engineer")) == 1.0


def test_votes_missing_details_do_not_match_blank_jobs(tmp_path: Path) -> None:
    """Votes recorded before location and salary were stored, or with empty fields."""
    svc: FeedbackBiasService = _service_with_votes(
        tmp_path, "-1", ["Bad company", "Not relevant title", "Wrong location", "Great pay"],
        title=None, company="", location=None, salary=None,
    )
    assert _multiplier(svc, _job(title="", company="", location="", salary=None)) == 1.0


@pytest.mark.parametrize(
    ("voted", "other", "matches"),
    [
        ("Remote, Canada", "Remote, Canada", True),
        ("Remote, Canada", "Remote, US", False),
        ("2 Locations", "2 Locations", False),  # says nothing about where the job is
    ],
)
def test_wrong_location_edge_cases(tmp_path: Path, voted: str, other: str, matches: bool) -> None:
    svc: FeedbackBiasService = _service_with_votes(tmp_path, "-1", ["Wrong location"], location=voted)
    assert _multiplier(svc, _job(location=other)) == (0.5 if matches else 1.0)


@pytest.mark.parametrize(
    ("fields", "is_contract"),
    [
        ({"title": "Remote Java Developer: CI/CD Contract"}, True),
        ({"description": "This is a 6-month contract."}, True),
        ({"description": "Contract-to-hire role."}, True),
        ({"title": "Contracts Manager"}, False),
        ({"title": "Smart Contract Engineer"}, False),
        ({"description": "This is not a contract position."}, False),
        ({"description": "Negotiate contracts with vendors."}, False),
    ],
)
def test_contract_reason_detection(tmp_path: Path, fields: dict[str, Any], is_contract: bool) -> None:
    svc: FeedbackBiasService = _service_with_votes(tmp_path, "-1", ["Contract/not permanent"])
    assert _multiplier(svc, _job(**fields)) == (0.5 if is_contract else 1.0)


def test_great_pay_ignores_hourly_rates(tmp_path: Path) -> None:
    """An hourly figure would otherwise make every salaried job look better paid."""
    svc: FeedbackBiasService = _service_with_votes(tmp_path, "+1", ["Great pay"], salary="$60")
    assert _multiplier(svc, _job(salary="$90,000")) == 1.0


def test_unrecognized_reasons_reports_only_custom_ones() -> None:
    assert unrecognized_reasons(["Good company", "Terrible company"]) == ["Terrible company"]
