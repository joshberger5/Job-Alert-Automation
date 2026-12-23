"""Tests for writing candidate_profile.yaml reasons into the vote page."""
import json
import re
from pathlib import Path

import pytest

from infrastructure.feedback_page import inject_reasons

_ROOT: Path = Path(__file__).parent.parent
_PAGE: str = (_ROOT / "docs" / "feedback.html").read_text(encoding="utf-8")


def _config(up: list[str], down: list[str]) -> dict[str, list[str]]:
    return {"feedback_thumbs_up_reasons": up, "feedback_thumbs_down_reasons": down}


def _reasons(page: str, constant: str) -> list[str]:
    match: re.Match[str] | None = re.search(rf"const {constant} = (.*);", page)
    assert match is not None
    result: list[str] = json.loads(match.group(1))
    return result


def test_reasons_can_be_changed_more_than_once() -> None:
    """The old placeholders were used up by the first run, so later changes never showed."""
    first: str = inject_reasons(_PAGE, _config(["A"], ["B"]))
    second: str = inject_reasons(first, _config(["Fun product", "C"], ["D"]))
    assert _reasons(second, "THUMBS_UP_REASONS") == ["Fun product", "C"]
    assert _reasons(second, "THUMBS_DOWN_REASONS") == ["D"]


def test_only_the_reason_lines_change() -> None:
    before: list[str] = _PAGE.splitlines()
    after: list[str] = inject_reasons(_PAGE, _config(["A"], ["B"])).splitlines()
    assert len(before) == len(after)
    assert len([1 for old, new in zip(before, after) if old != new]) == 2


def test_special_characters_are_safe_in_the_script() -> None:
    reasons: list[str] = ['Say "hi"', "back\\1slash", "</script>"]
    page: str = inject_reasons(_PAGE, _config(reasons, []))
    assert _reasons(page, "THUMBS_UP_REASONS") == reasons
    assert page.count("</script>") == _PAGE.count("</script>")


def test_missing_reason_line_is_an_error() -> None:
    with pytest.raises(ValueError, match="THUMBS_UP_REASONS"):
        inject_reasons("<html></html>", _config([], []))


@pytest.mark.parametrize("workflow", ["job_alerts.yml", "feedback.yml"])
def test_workflows_use_this_module(workflow: str) -> None:
    text: str = (_ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    assert "python -m infrastructure.feedback_page" in text
