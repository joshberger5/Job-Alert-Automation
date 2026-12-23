"""
Tests for ResumeProfileBuilder behavioral contracts.

Covers:
  SCORE-01: minimum_salary and reason tags loaded from candidate_profile.yaml
  SCORE-03: tertiary_skills taxonomy filtering (occurrence threshold + taxonomy lookup)
"""

import os
from datetime import date
from typing import Any
from unittest.mock import patch

import pytest

from application.resume_profile_builder import ResumeProfileBuilder
from domain.candidate_profile import CandidateProfile

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MINIMAL_RESUME: str = """
Technical Skills
Languages: Java, Python
Frameworks: Spring, Hibernate

Experience
January 2022 – Present
Software Engineer at Acme Corp
"""


def _make_config(**overrides: Any) -> dict[str, Any]:
    """Return a minimal _ProfileConfig dict with optional overrides."""
    base: dict[str, Any] = {
        "preferred_locations": ["Jacksonville, FL"],
        "remote_allowed": True,
        "open_to_contract": False,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# SCORE-01: minimum_salary loaded from YAML
# ---------------------------------------------------------------------------


def test_minimum_salary_loaded_from_yaml() -> None:
    """Profile.minimum_salary should equal the value in candidate_profile.yaml."""
    config: dict[str, Any] = _make_config(minimum_salary=90000)
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config):
        profile = builder.build(_MINIMAL_RESUME)
    assert profile.minimum_salary == 90000


def test_minimum_salary_defaults_to_zero() -> None:
    """Profile.minimum_salary should default to 0 when key is absent from YAML."""
    config: dict[str, Any] = _make_config()  # no minimum_salary key
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config):
        profile = builder.build(_MINIMAL_RESUME)
    assert profile.minimum_salary == 0


def test_reason_tags_loaded_from_yaml() -> None:
    """feedback_thumbs_down_reasons and feedback_thumbs_up_reasons should be loaded from YAML."""
    config: dict[str, Any] = _make_config(
        feedback_thumbs_down_reasons=["Bad company"],
        feedback_thumbs_up_reasons=["Great pay"],
    )
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config):
        profile = builder.build(_MINIMAL_RESUME)
    assert profile.feedback_thumbs_down_reasons == ["Bad company"]
    assert profile.feedback_thumbs_up_reasons == ["Great pay"]


# ---------------------------------------------------------------------------
# SCORE-03: tertiary_skills taxonomy filtering
# ---------------------------------------------------------------------------

_RESUME_WITH_DOCKER_TWICE: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Used Docker to containerize services. Docker improved deployment speed.

Projects
Sample Project
"""

_RESUME_WITH_ONE_OCCURRENCE: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Used Widgetlang to process data.

Projects
Sample Project
"""

_RESUME_WITH_WIDGETLANG_TWICE: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Used Widgetlang to process data. Widgetlang improved throughput.

Projects
Sample Project
"""


def test_single_occurrence_token_excluded() -> None:
    """A capitalized token appearing only once in Experience must NOT be in tertiary_skills."""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()  # Widgetlang not in taxonomy
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy):
        profile = builder.build(_RESUME_WITH_ONE_OCCURRENCE)
    assert "widgetlang" not in profile.tertiary_skills


def test_taxonomy_token_included() -> None:
    """A token in the taxonomy appearing twice should be in tertiary_skills."""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset({"docker"})
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy):
        profile = builder.build(_RESUME_WITH_DOCKER_TWICE)
    assert "docker" in profile.tertiary_skills


def test_bare_numbers_excluded_from_tertiary_skills() -> None:
    """Bare numbers like '30', '2024', '50' must not become tertiary tokens even if repeated."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Automated metadata for 30,000 fields, saving 30 minutes per screen.
Worked with a team of 50 engineers. Delivered in 2024. Also 2024 award.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "30" not in profile.tertiary_skills
    assert "50" not in profile.tertiary_skills
    assert "2024" not in profile.tertiary_skills


def test_alphanumeric_tech_tokens_still_included() -> None:
    """Tokens like 'ES6', 'Python3' (letter+digit) must still be included as tertiary."""
    resume: str = """
Technical Skills
Languages: Java

Experience
January 2022 – Present
Software Engineer at Acme Corp
Wrote ES6 modules and ES6 components. Used Python3 scripts and Python3 tooling.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset({"es6", "python3"})
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy):
        profile = builder.build(resume)
    assert "es6" in profile.tertiary_skills
    assert "python3" in profile.tertiary_skills


def test_api_not_in_tertiary_skills() -> None:
    """'api' must not become a tertiary token — it is a stop word."""
    resume: str = """
Technical Skills
Languages: Java, Python
Frameworks: Spring Boot

Experience
January 2022 – Present
Software Engineer at Acme Corp
Built API endpoints and API documentation for the platform.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "api" not in profile.tertiary_skills


def test_rest_not_in_tertiary_skills() -> None:
    """'rest' must not become a tertiary token — it is a stop word (already covered by 'rest apis' secondary)."""
    resume: str = """
Technical Skills
Languages: Java, Python
Tools: REST APIs

Experience
January 2022 – Present
Software Engineer at Acme Corp
Designed REST endpoints and REST services for the backend.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "rest" not in profile.tertiary_skills


def test_html_not_in_tertiary_skills() -> None:
    """'html' must not become a tertiary token — it is a stop word (frontend noise for backend roles)."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Generated HTML templates and HTML email components for the notification service.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "html" not in profile.tertiary_skills


def test_github_not_in_tertiary_skills() -> None:
    """'github' must not become a tertiary token — it is a stop word (tooling, not a backend skill)."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Managed GitHub repositories and GitHub Actions pipelines for CI/CD.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    # github is in the taxonomy but overridden by the stop word — test confirms stop word wins
    taxonomy: frozenset[str] = frozenset({"github"})
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy):
        profile = builder.build(resume)
    assert "github" not in profile.tertiary_skills


def test_actions_not_in_tertiary_skills() -> None:
    """'actions' must not become a tertiary token — it is a stop word (generic action word, not a tech skill)."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Built GitHub Actions workflows and moved nightly jobs to GitHub Actions for CI/CD.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "actions" not in profile.tertiary_skills


def test_exchange_not_in_tertiary_skills() -> None:
    """'exchange' must not become a tertiary token — it is a stop word (company name fragment, not a tech skill)."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Intercontinental Exchange
Supported Exchange systems and Exchange protocols.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "exchange" not in profile.tertiary_skills


def test_unknown_token_kept_without_gemini_key() -> None:
    """Unknown token (not in taxonomy) appearing twice is kept when GEMINI_API_KEY is absent."""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()  # Widgetlang not in taxonomy
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(_RESUME_WITH_WIDGETLANG_TWICE)
    assert "widgetlang" in profile.tertiary_skills


def test_intercontinental_not_in_tertiary_skills() -> None:
    """'intercontinental' must not become a tertiary token — it is a stop word (company name fragment, not a tech skill)."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
Intercontinental Exchange
Projects
Sample Intercontinental project involving work at various companies like Intercontinental organizations.
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "intercontinental" not in profile.tertiary_skills


def test_android_not_in_tertiary_skills() -> None:
    """'android' must not become a tertiary token — it is a stop word (mobile development, not backend)."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Worked on Android applications and Android development tools.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "android" not in profile.tertiary_skills


def test_ios_not_in_tertiary_skills() -> None:
    """'ios' must not become a tertiary token — it is a stop word (mobile development, not backend)."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
IOS applications and IOS SDK integrations.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "ios" not in profile.tertiary_skills


def test_mobile_not_in_tertiary_skills() -> None:
    """'mobile' must not become a tertiary token — it is a stop word (mobile development, not backend)."""
    resume: str = """
Technical Skills
Languages: Java, Python

Experience
January 2022 – Present
Software Engineer at Acme Corp
Mobile applications and Mobile backend services.

Projects
Sample Project
"""
    config: dict[str, Any] = _make_config()
    builder: ResumeProfileBuilder = ResumeProfileBuilder()
    taxonomy: frozenset[str] = frozenset()
    env_without_gemini: dict[str, str] = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=config), \
         patch("application.resume_profile_builder._load_taxonomy", return_value=taxonomy), \
         patch.dict(os.environ, env_without_gemini, clear=True):
        profile = builder.build(resume)
    assert "mobile" not in profile.tertiary_skills


# ---------------------------------------------------------------------------
# Skill weights and years of experience
# ---------------------------------------------------------------------------


def _build(resume: str) -> CandidateProfile:
    with patch("application.resume_profile_builder.ResumeProfileBuilder._load_config", return_value=_make_config()):
        return ResumeProfileBuilder().build(resume)


def test_skill_weights_by_category() -> None:
    """First skills line is core (4), later lines are secondary (2), other tech is tertiary (1)."""
    profile: CandidateProfile = _build(_RESUME_WITH_DOCKER_TWICE.replace(
        "Languages: Java, Python", "Languages: Java, Python\nFrameworks: Spring, Hibernate"
    ))
    assert profile.core_skills == {"java": 4, "python": 4}
    assert profile.secondary_skills == {"spring": 2, "hibernate": 2}
    assert profile.tertiary_skills == {"docker": 1}


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        (["January 2020 – December 2021"], 1),  # 23 months rounds down
        (["January 2020 – January 2022"], 2),
        (["January 2020 – December 2021", "May – August 2022"], 2),  # 23 + 3 months
        (["September 2024 -- Present"], 2),  # today is patched to December 2026
        (["No dates here"], 0),
    ],
)
def test_experience_years_from_date_ranges(dates: list[str], expected: int) -> None:
    resume: str = "Experience\n" + "\n".join(dates) + "\n\nProjects\nJanuary 2010 – January 2020\n"
    with patch("application.resume_profile_builder.date") as mock_date:
        mock_date.today.return_value = date(2026, 12, 1)
        profile: CandidateProfile = _build(resume)
    assert profile.ideal_max_experience_years == expected


def test_experience_years_zero_without_experience_section() -> None:
    assert _build("Projects\nJanuary 2010 – January 2020\n").ideal_max_experience_years == 0
