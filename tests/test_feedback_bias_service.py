import json
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from application.feedback_bias_service import (
    FeedbackBiasService,
    _COMPANY_REASONS,
    _LEVEL_REASONS,
    _TECH_REASONS,
    _TITLE_REASONS,
    _UNSCORED_REASONS,
)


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
# Reason tags offered by the feedback page
# ---------------------------------------------------------------------------


def _service_with_votes(
    tmp_path: Path, vote: str, reasons: list[str], title: str, company: str, count: int = 3
) -> FeedbackBiasService:
    entries: list[dict[str, object]] = [
        {"job_id": f"job-{i}", "vote": vote, "reasons": reasons, "title": title, "company": company}
        for i in range(count)
    ]
    with patch("application.feedback_bias_service._FEEDBACK_PATH", _write_feedback(tmp_path, entries)):
        return FeedbackBiasService()


@pytest.mark.parametrize(
    ("vote", "reason", "same", "different", "expected"),
    [
        ("+1", "Good company", ("Any Role", "ACME Corp"), ("Senior Java Engineer", "Other"), 2.0),
        ("-1", "Bad company", ("Any Role", "ACME Corp"), ("Senior Java Engineer", "Other"), 0.5),
        ("+1", "Right level", ("Sr. Developer", "Other"), ("Developer II", "Acme Corp"), 2.0),
        ("-1", "Too senior", ("Sr. Developer", "Other"), ("Developer II", "Acme Corp"), 0.5),
        ("-1", "Too junior", ("Sr. Developer", "Other"), ("Developer II", "Acme Corp"), 0.5),
        ("+1", "Great tech stack", ("Java Developer", "Other"), ("JavaScript Developer", "Acme Corp"), 2.0),
        ("-1", "Wrong tech stack", ("Java Developer", "Other"), ("JavaScript Developer", "Acme Corp"), 0.5),
        ("-1", "Not relevant title", ("senior java  engineer", "Other"), ("Java Engineer", "Acme Corp"), 0.5),
    ],
)
def test_page_reason_affects_only_similar_jobs(
    tmp_path: Path,
    vote: str,
    reason: str,
    same: tuple[str, str],
    different: tuple[str, str],
    expected: float,
) -> None:
    """Votes on 'Senior Java Engineer' at Acme Corp move jobs that share what the tag is about."""
    svc: FeedbackBiasService = _service_with_votes(
        tmp_path, vote, [reason], "Senior Java Engineer", "Acme Corp"
    )
    assert svc.apply(10, "", {}, title=same[0], company=same[1])[2] == expected
    assert svc.apply(10, "", {}, title=different[0], company=different[1])[2] == 1.0


def test_page_reason_needs_three_net_votes(tmp_path: Path) -> None:
    svc: FeedbackBiasService = _service_with_votes(
        tmp_path, "-1", ["Bad company"], "Engineer", "Acme Corp", count=2
    )
    assert svc.apply(10, "", {}, title="Engineer", company="Acme Corp")[2] == 1.0


def test_opposite_votes_cancel_out(tmp_path: Path) -> None:
    """'Right level' and 'Too senior' votes on the same level net against each other."""
    up: dict[str, object] = {"vote": "+1", "reasons": ["Right level"], "title": "Senior Engineer"}
    down: dict[str, object] = {"vote": "-1", "reasons": ["Too senior"], "title": "Senior Engineer"}
    path: Path = _write_feedback(tmp_path, [up] * 3 + [down] * 3)
    with patch("application.feedback_bias_service._FEEDBACK_PATH", path):
        svc: FeedbackBiasService = FeedbackBiasService()
    assert svc.apply(10, "", {}, title="Senior Engineer")[2] == 1.0


def test_votes_without_title_or_company_do_not_match_blank_jobs(tmp_path: Path) -> None:
    svc: FeedbackBiasService = _service_with_votes(
        tmp_path, "-1", ["Bad company", "Not relevant title"], "", ""
    )
    assert svc.apply(10, "", {})[2] == 1.0


def test_every_configured_reason_is_accounted_for() -> None:
    """A tag renamed in candidate_profile.yaml must be mapped here or it silently does nothing."""
    config: dict[str, list[str]] = yaml.safe_load(
        (Path(__file__).parent.parent / "candidate_profile.yaml").read_text(encoding="utf-8")
    )
    configured: set[str] = {
        reason.lower()
        for key in ("feedback_thumbs_up_reasons", "feedback_thumbs_down_reasons")
        for reason in config[key]
    }
    known: frozenset[str] = (
        _COMPANY_REASONS | _LEVEL_REASONS | _TECH_REASONS | _TITLE_REASONS | _UNSCORED_REASONS
    )
    assert configured == known
