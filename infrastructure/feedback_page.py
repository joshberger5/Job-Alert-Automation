"""Writes the reasons from candidate_profile.yaml into the vote page.

Run by job_alerts.yml and feedback.yml: python -m infrastructure.feedback_page
Imports only PyYAML and the standard library, because feedback.yml installs nothing else.
"""
import json
import re
from pathlib import Path

import yaml

_ROOT: Path = Path(__file__).parent.parent
_CONFIG_KEYS: dict[str, str] = {
    "THUMBS_UP_REASONS": "feedback_thumbs_up_reasons",
    "THUMBS_DOWN_REASONS": "feedback_thumbs_down_reasons",
}


def inject_reasons(page: str, config: dict[str, list[str]]) -> str:
    """Replace each reason list whatever it currently holds, so this works on every run."""
    for constant, key in _CONFIG_KEYS.items():
        # "<" is escaped so a reason can't close the page's <script> tag
        reasons: str = json.dumps(config[key]).replace("<", "\\u003c")
        line: str = f"const {constant} = {reasons};"
        page, count = re.subn(
            rf"^([ \t]*)const {constant} = .*$",
            lambda m: m.group(1) + line,
            page,
            flags=re.MULTILINE,
        )
        if count != 1:
            raise ValueError(f"Expected one '{constant}' line in the vote page, found {count}")
    return page


def main() -> None:
    page_path: Path = _ROOT / "docs" / "feedback.html"
    config: dict[str, list[str]] = yaml.safe_load(
        (_ROOT / "candidate_profile.yaml").read_text(encoding="utf-8")
    )
    page: str = page_path.read_text(encoding="utf-8")
    page_path.write_text(inject_reasons(page, config), encoding="utf-8")


if __name__ == "__main__":
    main()
