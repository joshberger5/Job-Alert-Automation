def infer_remote(location: str) -> bool | None:
    """Return True if the location string indicates remote work, None otherwise.

    Returns None (not False) — only fetchers with definitive on-site evidence
    should set remote=False.
    """
    return True if location and "remote" in location.lower() else None


def normalize_employment_type(raw: str | None) -> str | None:
    """Map a source's own label (e.g. "Contractor") to the values the filters check.

    Full-time wins when a job offers both, since the candidate can take it full-time.
    """
    label: str = (raw or "").lower()
    if "full" in label:
        return "full-time"
    if "contract" in label:
        return "contract"
    if "part" in label:
        return "part-time"
    if "intern" in label:
        return "internship"
    return None
