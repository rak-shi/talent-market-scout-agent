import os
import time
from typing import Any

import requests
from dotenv import load_dotenv
from langchain_core.tools import tool

load_dotenv()

APP_ID = os.getenv("ADZUNA_APP_ID")
APP_KEY = os.getenv("ADZUNA_APP_KEY")
COUNTRY = os.getenv("ADZUNA_COUNTRY", "in")

BASE_URL = (
    f"https://api.adzuna.com/v1/api/jobs/"
    f"{COUNTRY}/search"
)

# Adzuna returns at most 50 results per page in this integration.
RESULTS_PER_PAGE = 50

# The assessment requires postings above 200 to be handled in batches.
# This search tool intentionally caps retrieval at 200 postings.
MAX_PAGES = 4
MAX_TARGET_POSTINGS = RESULTS_PER_PAGE * MAX_PAGES


def _normalise_job(item: dict[str, Any]) -> dict[str, Any]:
    """Convert one Adzuna result into the application's standard format."""
    company = item.get("company") or {}
    location_data = item.get("location") or {}

    return {
        "job_id": str(item.get("id") or ""),
        "title": item.get("title"),
        "company": company.get("display_name", "Unknown"),
        "location": location_data.get("display_name", "Unknown"),
        "description": item.get("description", ""),
        "salary_min": item.get("salary_min"),
        "salary_max": item.get("salary_max"),
        "salary_is_predicted": bool(item.get("salary_is_predicted", 0)),
        "created": item.get("created"),
        "url": item.get("redirect_url"),
    }


def _job_key(job: dict[str, Any]) -> str:
    """Create a stable key so duplicate postings are counted only once."""
    job_id = str(job.get("job_id") or "").strip()
    if job_id:
        return f"id:{job_id}"

    url = str(job.get("url") or "").strip()
    if url:
        return f"url:{url.rstrip('/').casefold()}"

    return "fallback:" + "|".join(
        str(job.get(field) or "").strip().casefold()
        for field in ("title", "company", "location")
    )


def _request_page(
    role: str,
    location: str,
    page: int,
    max_days_old: int,
) -> dict[str, Any]:
    """Request one Adzuna page, retrying transient errors."""
    if not APP_ID or not APP_KEY:
        raise ValueError("Adzuna API credentials are missing.")

    url = f"{BASE_URL}/{page}"
    params = {
        "app_id": APP_ID,
        "app_key": APP_KEY,
        "what": role,
        "where": location,
        "results_per_page": RESULTS_PER_PAGE,
        "max_days_old": max_days_old,
        "content-type": "application/json",
    }

    for attempt in range(3):
        try:
            response = requests.get(url, params=params, timeout=25)

            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 2:
                    response.raise_for_status()

                retry_after = response.headers.get("Retry-After")
                try:
                    delay = (
                        min(float(retry_after), 10.0)
                        if retry_after
                        else 2 ** attempt
                    )
                except (TypeError, ValueError):
                    delay = 2 ** attempt

                time.sleep(delay)
                continue

            # Non-transient client errors should fail immediately.
            response.raise_for_status()

            try:
                data = response.json()
            except ValueError as exc:
                raise ValueError("Adzuna returned invalid JSON.") from exc

            if not isinstance(data, dict):
                raise ValueError(
                    "Adzuna returned an unexpected response format."
                )

            results = data.get("results", [])
            if not isinstance(results, list):
                raise ValueError(
                    "Adzuna returned an invalid results collection."
                )

            return data

        except (requests.Timeout, requests.ConnectionError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

    return {"count": 0, "results": []}


def fetch_jobs(
    role: str,
    location: str,
    page: int = 1,
    max_days_old: int = 30,
    target_postings: int = 200,
) -> dict[str, Any]:
    """
    Retrieve and deduplicate Adzuna postings across multiple pages.

    Returns:
      - count / total_matching_jobs: Adzuna's matching-result count.
      - results: unique postings actually retrieved (maximum 200).
      - retrieved_count: number of postings in results.
      - pages_fetched: number of API pages requested.
    """
    if not APP_ID or not APP_KEY:
        raise ValueError("Adzuna API credentials are missing.")

    role = str(role or "").strip()
    location = str(location or "").strip()

    if not role:
        raise ValueError("Job role is required.")
    if not location:
        raise ValueError("Hiring location is required.")

    try:
        start_page = max(1, int(page))
        days = max(1, int(max_days_old))
        target = max(1, min(int(target_postings), MAX_TARGET_POSTINGS))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "page, max_days_old and target_postings must be valid integers."
        ) from exc

    pages_needed = (target + RESULTS_PER_PAGE - 1) // RESULTS_PER_PAGE
    pages_to_fetch = min(pages_needed, MAX_PAGES)

    unique_jobs: dict[str, dict[str, Any]] = {}
    total_matching_jobs = 0
    pages_fetched = 0

    for page_number in range(start_page, start_page + pages_to_fetch):
        data = _request_page(
            role=role,
            location=location,
            page=page_number,
            max_days_old=days,
        )
        pages_fetched += 1

        # Adzuna's count is the total matching count, not the number
        # retrieved in this particular page.
        try:
            total_matching_jobs = max(
                total_matching_jobs,
                int(data.get("count") or 0),
            )
        except (TypeError, ValueError):
            pass

        page_results = data.get("results") or []
        if not page_results:
            break

        for item in page_results:
            if not isinstance(item, dict):
                continue

            job = _normalise_job(item)
            key = _job_key(job)

            if key not in unique_jobs:
                unique_jobs[key] = job

        print(
            f"[ADZUNA] Page {page_number}: "
            f"{len(page_results)} results; "
            f"{len(unique_jobs)} unique postings collected."
        )

        if len(unique_jobs) >= target:
            break

        # A short page indicates that there are no more results to fetch.
        if len(page_results) < RESULTS_PER_PAGE:
            break

        # Stop if the API's reported total has been covered.
        if (
            total_matching_jobs > 0
            and page_number * RESULTS_PER_PAGE >= total_matching_jobs
        ):
            break

    jobs = list(unique_jobs.values())[:target]

    print(
        f"[ADZUNA] Total matching jobs reported by API: "
        f"{total_matching_jobs}"
    )
    print(
        f"[ADZUNA] Unique postings actually retrieved: {len(jobs)}"
    )

    return {
        "count": total_matching_jobs,
        "total_matching_jobs": total_matching_jobs,
        "results": jobs,
        "retrieved_count": len(jobs),
        "pages_fetched": pages_fetched,
    }


@tool
def search_jobs(
    role: str,
    location: str,
    page: int = 1,
    max_days_old: int = 30,
    target_postings: int = 200,
) -> dict:
    """Search Adzuna and retrieve up to 200 unique job postings."""
    return fetch_jobs(
        role=role,
        location=location,
        page=page,
        max_days_old=max_days_old,
        target_postings=target_postings,
    )
