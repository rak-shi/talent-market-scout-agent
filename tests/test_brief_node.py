
import json

from app.graph.nodes import brief_node
from app.services.analysis import analyse_market


def sample_postings():
    return [
        {
            "job_id": "101",
            "title": "Data Analyst",
            "company": "Acme Data",
            "location": "Hyderabad",
            "description": "SQL, Python and AWS required.",
            "created": "2026-12-12T10:00:00Z",
            "salary_min": None,
            "salary_max": None,
            "url": "https://example.com/job/101",
        },
        {
            "job_id": "102",
            "title": "Senior Data Analyst",
            "company": "Acme Data",
            "location": "Hyderabad",
            "description": "SQL, Excel and Power BI.",
            "created": "2026-12-11T10:00:00Z",
            "salary_min": None,
            "salary_max": None,
            "url": "https://example.com/job/102",
        },
        {
            "job_id": "103",
            "title": "Business Analyst",
            "company": "Beta Labs",
            "location": "Hyderabad",
            "description": "AWS, Python and reporting.",
            "created": "2026-12-10T10:00:00Z",
            "salary_min": None,
            "salary_max": None,
            "url": "https://example.com/job/103",
        },
    ]


def create_test_state():
    postings = sample_postings()

    analysis = analyse_market(
        postings,
        salary_period=None,
        currency="INR",
    )

    return {
        "role": "Data Analyst",
        "location": "Hyderabad",
        "experience": "1-2 years",
        "work_mode": "Onsite",
        "currency": "INR",
        "salary_period": None,
        "search_attempt": 0,
        "postings": postings,
        "total_postings": len(postings),
        "analysis": analysis,
        "errors": [
            "RESOURCE_EXHAUSTED: offline test; skip Gemini call"
        ],
        "run_notes": [
            "Offline test request validated."
        ],
        "questions_asked": [],
        "clarification_answers": {},
    }


def test_brief_node_generates_final_json():
    result = brief_node(create_test_state())

    brief = result["final_brief"]

    assert brief["summary"]
    assert brief["recommendations"]["suggested_title"] == "Data Analyst"

    assert brief["hiring_outlook"] in {
        "Favourable",
        "Competitive",
        "Hard to fill",
    }

    assert "market_statistics" in brief


def test_json_contains_employer_and_skill_statistics():
    result = brief_node(create_test_state())

    statistics = result["final_brief"]["market_statistics"]

    assert statistics["total_postings"] == 3
    assert statistics["company_counts"]["Acme Data"] == 2

    assert statistics["skill_counts"]["sql"] == 2
    assert statistics["skill_counts"]["aws"] == 2


def test_no_salary_is_invented():
    result = brief_node(create_test_state())

    recommendation = result["final_brief"]["recommendations"]

    assert recommendation["salary_min"] is None
    assert recommendation["salary_max"] is None


def test_markdown_and_json_are_consistent():
    result = brief_node(create_test_state())

    brief = result["final_brief"]
    markdown = result["markdown_report"]

    assert "Acme Data" in markdown
    assert "SQL" in markdown
    assert "AWS" in markdown

    assert brief["market_statistics"]["total_postings"] == 3


def test_final_json_is_serializable():
    result = brief_node(create_test_state())

    serialized = json.dumps(
        result["final_brief"],
        ensure_ascii=False,
    )

    assert serialized
    assert "market_statistics" in serialized
