"""Read the shared US preview without storing it as a hiring snapshot."""

import requests

# The public preview contains at most 500 jobs, in pages of 100.
PAGE_SIZE = 100
MAX_PAGES = 5


def sample_jobs():
    """Read one complete daily sample. Never send the user's search term."""
    jobs = {}
    params = {"limit": PAGE_SIZE}
    snapshot = None
    for _ in range(MAX_PAGES):
        response = requests.get(
            "https://api.thejobsapi.com/v1/demo/jobs", params=params, timeout=15
        )
        response.raise_for_status()
        page = response.json()
        sample = page["sample"]
        size = sample["size"]
        if type(size) is not int or not 0 <= size <= PAGE_SIZE * MAX_PAGES:
            raise ValueError("Unexpected sample size.")
        if len(page["jobs"]) > PAGE_SIZE:
            raise ValueError("Unexpected page size.")
        current = (sample["refreshed_at"], size)
        if snapshot is None:
            snapshot = current
        if current != snapshot:
            raise ValueError("The daily sample changed during the search. Please retry.")

        before = len(jobs)
        for job in page["jobs"]:
            jobs[job["id"]] = job
        cursor = page.get("next_cursor")
        if not cursor and len(jobs) == size:
            return list(jobs.values())
        if not cursor or len(jobs) <= before or len(jobs) >= size:
            raise ValueError("Incomplete sample. Please retry.")
        params = {"limit": PAGE_SIZE, "cursor": cursor}
    raise ValueError("Too many sample pages.")
