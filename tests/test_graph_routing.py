
from app.graph.nodes import (
    route_clarification,
    route_results
)


def test_clear_request_skips_clarification():

    state = {
        "role": "Data Analyst",
        "location": "Hyderabad"
    }

    assert route_clarification(state) == "plan"


def test_ambiguous_role_requires_clarification():

    state = {
        "role": "Engineer",
        "location": "Hyderabad"
    }

    assert route_clarification(state) == "clarify"


def test_ambiguous_location_requires_clarification():

    state = {
        "role": "Data Scientist",
        "location": "Texas"
    }

    assert route_clarification(state) == "clarify"


def test_enough_postings_go_to_analysis():

    state = {
        "total_postings": 50,
        "search_attempt": 0
    }

    assert route_results(state) == "analyse"


def test_too_few_postings_trigger_broadening():

    state = {
        "total_postings": 10,
        "search_attempt": 0
    }

    assert route_results(state) == "broaden"


def test_maximum_retries_reached():

    state = {
        "total_postings": 10,
        "search_attempt": 2
    }

    assert route_results(state) == "analyse"


def test_gemini_quota_error_does_not_disable_search_broadening():
    state = {
        "total_postings": 4,
        "search_attempt": 0,
        "errors": ["RESOURCE_EXHAUSTED: Gemini quota exceeded"],
    }
    assert route_results(state) == "broaden"
