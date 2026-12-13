
from datetime import datetime, timedelta, timezone

from app.services.analysis import analyse_market
from app.services.report import generate_markdown


def sample_postings():
    now = datetime.now(timezone.utc)

    return [
        {
            "job_id": "101",
            "title": "Data Analyst",
            "company": "Acme Data",
            "location": "Hyderabad",
            "description": "SQL SQL, AWS and Excel required.",
            "created": now.isoformat(),
            "salary_min": 50000,
            "salary_max": 70000,
            "salary_is_predicted": False,
            "url": "https://example.com/job/101",
        },
        {
            "job_id": "102",
            "title": "Senior Data Analyst",
            "company": "Acme Data",
            "location": "Hyderabad",
            "description": "SQL, PostgreSQL and Power BI.",
            "created": (now - timedelta(days=1)).isoformat(),
            "salary_min": 70000,
            "salary_max": 90000,
            "salary_is_predicted": False,
            "url": "https://example.com/job/102",
        },
        {
            "job_id": "103",
            "title": "Business Analyst",
            "company": "Beta Labs",
            "location": "Hyderabad",
            "description": "AWS, Excel and reporting.",
            "created": (now - timedelta(days=10)).isoformat(),
            "salary_min": 60000,
            "salary_max": 80000,
            "salary_is_predicted": True,
            "url": "https://example.com/job/103",
        },
    ]


def test_employer_counts():
    stats = analyse_market(
        sample_postings(),
        salary_period="year",
        currency="INR",
    )

    assert stats["total_postings"] == 3
    assert stats["company_counts"]["Acme Data"] == 2
    assert stats["company_counts"]["Beta Labs"] == 1


def test_skill_counts_once_per_posting():
    stats = analyse_market(
        sample_postings(),
        salary_period="year",
        currency="INR",
    )

    # SQL appears twice in the first posting,
    # but should contribute only one count.
    assert stats["skill_counts"]["sql"] == 2

    assert stats["skill_counts"]["aws"] == 2
    assert stats["skill_counts"]["excel"] == 2


def test_salary_analysis():
    stats = analyse_market(
        sample_postings(),
        salary_period="year",
        currency="INR",
    )

    salary = stats["salary"]

    assert salary["records_with_salary"] == 3
    assert salary["predicted_records"] == 1
    assert salary["employer_disclosed_records"] == 2

    assert salary["comparable"] is True
    assert salary["median"] == 70000.0
    assert salary["p25"] == 65000.0
    assert salary["p75"] == 75000.0


def test_recency_analysis():
    stats = analyse_market(
        sample_postings(),
        salary_period="year",
        currency="INR",
    )

    assert stats["recent_7_days"] == 2
    assert stats["recent_30_days"] == 3


def test_markdown_report_contains_market_sections():
    stats = analyse_market(
        sample_postings(),
        salary_period="year",
        currency="INR",
    )

    brief = {
        "summary": "This is a sample market analysis for testing.",
        "insights": [],
        "recommendations": {
            "suggested_title": "Data Analyst",
            "salary_min": 65000,
            "salary_max": 75000,
            "currency": "INR",
            "salary_period": "year",
            "top_skills": ["sql", "aws"],
        },
        "hiring_outlook": "Competitive",
        "hiring_outlook_reason": (
            "Sample test. Candidate supply was not directly measured."
        ),
        "run_notes": ["Offline analysis test."],
    }

    report = generate_markdown(brief, stats)

    assert "Top Hiring Employers" in report
    assert "Most Requested Skills" in report
    assert "Compensation Analysis" in report
    assert "Acme Data" in report
    assert "SQL" in report
    assert "AWS" in report


def test_salary_period_must_be_recognised():
    stats = analyse_market(
        sample_postings(),
        salary_period="unknown-period",
        currency="INR",
    )
    assert stats["salary"]["comparable"] is False
    assert stats["salary"]["median"] is None


def test_invalid_salary_ranges_are_excluded():
    postings = [
        {"salary_min": 90000, "salary_max": 50000, "salary_is_predicted": False},
        {"salary_min": -100, "salary_max": 50000, "salary_is_predicted": False},
        {"salary_min": 40000, "salary_max": 60000, "salary_is_predicted": False},
    ]
    stats = analyse_market(postings, salary_period="year", currency="INR")
    assert stats["salary"]["records_with_salary"] == 1
    assert stats["salary"]["median"] == 50000.0


def test_empty_postings_return_zero_statistics():
    stats = analyse_market([], salary_period=None, currency="INR")
    assert stats["total_postings"] == 0
    assert stats["top_employers"] == []
    assert stats["top_skills"] == []
    assert stats["salary"]["median"] is None


def test_batch_split_handles_more_than_200():
    from app.services.analysis import split_batches
    batches = split_batches(list(range(401)), batch_size=200)
    assert [len(batch) for batch in batches] == [200, 200, 1]
    assert [item for batch in batches for item in batch] == list(range(401))


def test_batch_split_rejects_zero_size():
    import pytest
    from app.services.analysis import split_batches
    with pytest.raises(ValueError):
        split_batches([1, 2], batch_size=0)
