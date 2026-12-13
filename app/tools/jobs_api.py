
import os
import time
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


def fetch_jobs(
    role: str,
    location: str,
    page: int = 1,
    max_days_old: int = 30
) -> dict:

    if not APP_ID or not APP_KEY:
        raise ValueError("Adzuna API credentials are missing.")

    url = f"{BASE_URL}/{page}"

    params = {
        "app_id": APP_ID,
        "app_key": APP_KEY,
        "what": role,
        "where": location,
        "results_per_page": 50,
        "max_days_old": max_days_old,
        "content-type": "application/json"
    }

    for attempt in range(3):

        try:
            response = requests.get(
                url,
                params=params,
                timeout=20
            )

            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 2:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = min(float(retry_after), 10) if retry_after else 2 ** attempt
                except (TypeError, ValueError):
                    delay = 2 ** attempt
                time.sleep(delay)
                continue

            # Client errors (invalid credentials, bad parameters, etc.)
            # should fail immediately rather than being retried three times.
            response.raise_for_status()

            try:
                data = response.json()
            except ValueError as exc:
                raise ValueError("Adzuna returned invalid JSON.") from exc

            if not isinstance(data, dict):
                raise ValueError("Adzuna returned an unexpected response format.")

            jobs = []

            for item in data.get("results", []):

                company = item.get("company") or {}
                location_data = item.get("location") or {}

                jobs.append({
                    "job_id": str(item.get("id", "")),
                    "title": item.get("title"),
                    "company": company.get(
                        "display_name", "Unknown"
                    ),
                    "location": location_data.get(
                        "display_name", "Unknown"
                    ),
                    "description": item.get(
                        "description", ""
                    ),
                    "salary_min": item.get("salary_min"),
                    "salary_max": item.get("salary_max"),
                    "salary_is_predicted": bool(
                        item.get("salary_is_predicted", 0)
                    ),
                    "created": item.get("created"),
                    "url": item.get("redirect_url")
                })

            return {
                "count": data.get("count", 0),
                "results": jobs
            }

        except requests.Timeout:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

        except requests.ConnectionError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

        except requests.RequestException:
            # Non-timeout HTTP errors are not assumed to be transient.
            raise

    return {"count": 0, "results": []}


@tool
def search_jobs(
    role: str,
    location: str,
    page: int = 1,
    max_days_old: int = 30
) -> dict:
    """Search real Adzuna job postings by role and location."""

    return fetch_jobs(
        role,
        location,
        page,
        max_days_old
    )
