
import re
from collections import Counter
from datetime import datetime, timezone
from statistics import median
from typing import Any


# Canonical skill names and aliases.
# Each skill is counted at most once per job posting.
SKILL_PATTERNS = {
    "sql": r"\bsql\b|structured query language",
    "python": r"\bpython\b",
    "excel": r"\bexcel\b|microsoft excel",
    "power bi": r"\bpower\s?bi\b",
    "tableau": r"\btableau\b",
    "aws": r"\baws\b|amazon web services",
    "azure": r"\bazure\b|microsoft azure",
    "gcp": r"\bgcp\b|google cloud platform",
    "postgresql": r"\bpostgres(?:ql)?\b",
    "mysql": r"\bmysql\b",
    "mongodb": r"\bmongodb\b",
    "java": r"\bjava\b",
    "javascript": r"\bjavascript\b",
    "r": r"\br programming\b|\blanguage r\b",
    "pandas": r"\bpandas\b",
    "numpy": r"\bnumpy\b",
    "machine learning": r"\bmachine learning\b",
    "deep learning": r"\bdeep learning\b",
    "statistics": r"\bstatistics\b|\bstatistical analysis\b",
    "data visualization": r"\bdata visualization\b|\bdata visualisation\b",
    "etl": r"\betl\b|extract transform load",
    "spark": r"\bapache spark\b|\bspark\b",
    "hadoop": r"\bhadoop\b",
    "snowflake": r"\bsnowflake\b",
    "dbt": r"\bdbt\b|data build tool",
    "powerpoint": r"\bpowerpoint\b",
    "looker": r"\blooker\b",
    "git": r"\bgit\b|github",
}


def _to_number(value: Any):
    """Convert a value to a number safely."""
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_date(value: Any):
    """Parse common API date formats into timezone-aware datetimes."""
    if not value:
        return None

    try:
        if isinstance(value, (int, float)):
            # Unix timestamps
            return datetime.fromtimestamp(value, tz=timezone.utc)

        if isinstance(value, datetime):
            dt = value
        else:
            text = str(value).strip()
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(timezone.utc)

    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _is_predicted(value: Any) -> bool:
    """Interpret Adzuna's salary_is_predicted field."""
    if isinstance(value, bool):
        return value

    return str(value).strip().lower() in {
        "true", "1", "yes"
    }


def _percentile(values, percentile):
    """Calculate a percentile using linear interpolation."""
    if not values:
        return None

    values = sorted(values)

    if len(values) == 1:
        return round(values[0], 2)

    position = (len(values) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)

    fraction = position - lower

    result = (
        values[lower] * (1 - fraction)
        + values[upper] * fraction
    )

    return round(result, 2)


def _company_name(job):
    company = job.get("company", "")

    if isinstance(company, dict):
        company = company.get("display_name") or company.get("name") or ""

    return str(company).strip()


def _collect_skill_counts(postings):
    counts = Counter()

    for job in postings:
        title = str(job.get("title") or "")
        description = str(job.get("description") or "")

        # One searchable text block per posting.
        text = f"{title} {description}".lower()

        for skill, pattern in SKILL_PATTERNS.items():
            if re.search(pattern, text, flags=re.IGNORECASE):
                counts[skill] += 1

    return counts


def analyse_market(
    postings,
    salary_period=None,
    currency="INR",
    as_of=None,
):
    """
    Calculate deterministic market statistics.

    Returns JSON-serializable values.
    Salary comparisons use employer-disclosed salary records only.
    """

    postings = list(postings or [])

    now = as_of or datetime.now(timezone.utc)

    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    now = now.astimezone(timezone.utc)

    total = len(postings)

    # ---------------------------------------------------------
    # 1. Employer frequency
    # ---------------------------------------------------------

    company_display = {}
    company_counter = Counter()

    for job in postings:
        name = _company_name(job)

        if not name:
            continue

        normalized = name.casefold()

        company_display.setdefault(normalized, name)
        company_counter[normalized] += 1

    top_employers = []

    for normalized, count in company_counter.most_common(10):
        top_employers.append({
            "company": company_display[normalized],
            "postings_count": count,
            "share_pct": round((count / total) * 100, 2) if total else 0,
        })

    company_counts = {
        company_display[name]: count
        for name, count in company_counter.most_common()
    }

    # ---------------------------------------------------------
    # 2. Skill frequency
    # ---------------------------------------------------------

    skill_counter = _collect_skill_counts(postings)

    top_skills = []

    for skill, count in skill_counter.most_common(15):
        top_skills.append({
            "skill": skill,
            "postings_count": count,
            "share_pct": round((count / total) * 100, 2) if total else 0,
        })

    skill_counts = dict(skill_counter.most_common())

    # ---------------------------------------------------------
    # 3. Posting recency
    # ---------------------------------------------------------

    recent_7_days = 0
    recent_30_days = 0
    dated_postings = 0

    for job in postings:
        created = _parse_date(job.get("created"))

        if created is None:
            continue

        age_days = (now - created).total_seconds() / 86400

        if age_days < 0:
            continue

        dated_postings += 1

        if age_days <= 7:
            recent_7_days += 1

        if age_days <= 30:
            recent_30_days += 1

    # ---------------------------------------------------------
    # 4. Salary data
    # ---------------------------------------------------------

    disclosed_salary_values = []
    salary_record_count = 0
    predicted_salary_count = 0

    for job in postings:
        low = _to_number(job.get("salary_min"))
        high = _to_number(job.get("salary_max"))

        if low is None and high is None:
            continue

        # Reject impossible/invalid ranges instead of allowing them to
        # distort disclosure counts or percentiles.
        if (low is not None and low < 0) or (high is not None and high < 0):
            continue
        if low is not None and high is not None and low > high:
            continue

        salary_record_count += 1

        if _is_predicted(job.get("salary_is_predicted", False)):
            predicted_salary_count += 1
            continue

        # Use an available endpoint or range midpoint.
        if low is not None and high is not None:
            representative_value = (low + high) / 2
        elif low is not None:
            representative_value = low
        else:
            representative_value = high

        if representative_value is not None and representative_value >= 0:
            disclosed_salary_values.append(representative_value)

    disclosed_count = len(disclosed_salary_values)

    disclosure_pct = (
        round((disclosed_count / total) * 100, 2)
        if total else 0
    )

    # Do not compare compensation values until a recognised period is
    # explicitly configured. Adzuna's normalized result may not carry
    # per-record period metadata, so the configured period is an
    # assumption that must be verified against the selected API/country.
    allowed_periods = {"hour", "day", "week", "month", "year", "annual", "annum"}
    normalized_period = str(salary_period or "").strip().lower()
    salary_comparable = (
        normalized_period in allowed_periods
        and disclosed_count > 0
    )

    salary_median = (
        round(median(disclosed_salary_values), 2)
        if salary_comparable else None
    )

    salary_p25 = (
        _percentile(disclosed_salary_values, 0.25)
        if salary_comparable else None
    )

    salary_p75 = (
        _percentile(disclosed_salary_values, 0.75)
        if salary_comparable else None
    )

    salary = {
        "currency": currency,
        "period": normalized_period or None,
        "records_with_salary": salary_record_count,
        "predicted_records": predicted_salary_count,
        "employer_disclosed_records": disclosed_count,
        "disclosure_pct": disclosure_pct,
        "median": salary_median,
        "p25": salary_p25,
        "p75": salary_p75,
        "comparable": salary_comparable,
        "method": (
            "Percentiles are calculated from salary range midpoints "
            "for employer-disclosed records only."
        ),
    }

    # ---------------------------------------------------------
    # 5. Final result
    # ---------------------------------------------------------

    return {
        "total_postings": total,

        "recent_7_days": recent_7_days,
        "recent_30_days": recent_30_days,
        "dated_postings": dated_postings,

        "company_counts": company_counts,
        "top_employers": top_employers,

        "skill_counts": skill_counts,
        "top_skills": top_skills,

        "salary": salary,

        # Convenient fields for existing code.
        "salary_records": salary_record_count,
        "salary_disclosure_count": disclosed_count,
        "salary_disclosure_pct": disclosure_pct,
        "salary_median": salary_median,
        "salary_p25": salary_p25,
        "salary_p75": salary_p75,

        "methodology": {
            "employer_counting": "One count per posting per employer.",
            "skill_counting": "Each skill is counted at most once per posting.",
            "recency": "Calculated from the posting creation date.",
            "salary": salary["method"],
        },
    }


# Preserve compatibility with code that uses the American spelling.
analyze_market = analyse_market


def split_batches(items, batch_size=200):
    """Split postings into batches for large-market analysis."""
    if batch_size <= 0:
        raise ValueError("batch_size must be greater than zero")

    return [
        items[index:index + batch_size]
        for index in range(0, len(items), batch_size)
    ]
