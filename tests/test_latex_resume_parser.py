"""Tests for LatexResumeParser — LaTeX markup to the plain text ResumeProfileBuilder reads."""
from pathlib import Path

import pytest

from infrastructure.resume.latex_resume_parser import LatexResumeParser


def _parse(tmp_path: Path, body: str) -> str:
    path: Path = tmp_path / "resume.tex"
    path.write_text(
        "\\documentclass{article}\nPREAMBLE\n\\begin{document}\n" + body + "\n\\end{document}\n",
        encoding="utf-8",
    )
    return LatexResumeParser().extract_text(str(path))


@pytest.mark.parametrize(
    ("latex", "expected"),
    [
        (r"plain text", "plain text"),  # preamble and document markers are dropped
        ("kept % a comment", "kept"),
        (r"cut latency by 97\% for R\&D, saving \$5 on C\#", "cut latency by 97% for R&D, saving $5 on C#"),
        (r"one\\two", "one\ntwo"),
        (r"\section{Experience}", "Experience"),
        (r"\textbf{Languages}{: Java, SQL}", "Languages: Java, SQL"),
        (r"\textbf{\emph{\underline{nested}}}", "nested"),
        (r"\href{https://example.com}{my site}", "my site"),
        (r"\resumeItem{Built \textbf{APIs}}", "• Built APIs"),
        (r"\resumeSubheading{ICE}{2024 -- Present}{Engineer}{Florida}", "ICE 2024 -- Present\nEngineer Florida"),
        (r"\resumeProjectHeading{\textbf{Job Alerts}}{2026}", "Job Alerts 2026"),
        (r"\begin{itemize}[leftmargin=0.15in]item\end{itemize}", "item"),
    ],
)
def test_markup_is_converted(tmp_path: Path, latex: str, expected: str) -> None:
    assert _parse(tmp_path, latex) == expected
