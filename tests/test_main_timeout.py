"""Tests for _fetch_jobs result collection and wall-clock timeout handling."""
import threading
import time
from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest

from main import _FETCHER_TIMEOUT, _fetch_jobs
from domain.job import Job
from infrastructure.job_fetchers import (
    adzuna_similar_fetcher,
    icims_fetcher,
    oracle_fetcher,
    workday_fetcher,
)


def _make_job(job_id: str) -> Job:
    return Job(id=job_id, title="Engineer", company="Co", location="Remote", description="")


def _make_fetcher(name: str) -> MagicMock:
    fetcher: MagicMock = MagicMock()
    fetcher.company_name = name
    return fetcher


@pytest.fixture
def hung_fetcher() -> Iterator[MagicMock]:
    """A fetcher that blocks until the test ends (30s safety cap)."""
    release: threading.Event = threading.Event()

    def _block() -> list[Job]:
        release.wait(30)
        return [_make_job("late")]

    fetcher: MagicMock = _make_fetcher("SlowCo")
    fetcher.fetch.side_effect = _block
    yield fetcher
    release.set()


def test_fetch_jobs_collects_jobs_and_failures() -> None:
    """Jobs from working fetchers are combined; a failing one is reported separately."""
    first: MagicMock = _make_fetcher("A")
    first.fetch.return_value = [_make_job("a1"), _make_job("a2")]
    second: MagicMock = _make_fetcher("B")
    second.fetch.return_value = [_make_job("b1")]
    broken: MagicMock = _make_fetcher("Broken")
    broken.fetch.side_effect = RuntimeError("boom")

    all_jobs, failures, warnings = _fetch_jobs([first, second, broken], timeout=10)

    assert {job.id for job in all_jobs} == {"a1", "a2", "b1"}
    assert failures == [{"company": "Broken", "error": "boom", "attempts": 2}]
    assert warnings == []


def test_hung_fetcher_is_skipped_without_blocking_the_rest(hung_fetcher: MagicMock) -> None:
    """A real hung fetcher is marked TIMEOUT at the deadline; other results are kept."""
    fast: MagicMock = _make_fetcher("FastCo")
    fast.fetch.return_value = [_make_job("fast")]

    start: float = time.monotonic()
    all_jobs, failures, _ = _fetch_jobs([hung_fetcher, fast], timeout=0.5)
    elapsed: float = time.monotonic() - start

    assert elapsed < 10
    assert [job.id for job in all_jobs] == ["fast"]
    assert failures == [{"company": "SlowCo", "error": "TIMEOUT", "attempts": 1}]


def test_detail_batch_caps_are_below_fetcher_timeout() -> None:
    """Otherwise a slow detail batch loses the whole fetcher instead of returning partial results."""
    assert adzuna_similar_fetcher._DETAIL_BATCH_TIMEOUT < _FETCHER_TIMEOUT
    assert icims_fetcher._DETAIL_BATCH_TIMEOUT < _FETCHER_TIMEOUT
    assert oracle_fetcher._DETAIL_BATCH_TIMEOUT < _FETCHER_TIMEOUT
    assert workday_fetcher._DETAIL_BATCH_TIMEOUT < _FETCHER_TIMEOUT
