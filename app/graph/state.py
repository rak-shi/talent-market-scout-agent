
from typing import TypedDict, Optional, Annotated
from operator import add


class ScoutState(TypedDict):

    # Hiring request
    role: str
    location: str
    experience: Optional[str]
    work_mode: Optional[str]
    currency: str
    salary_period: Optional[str]

    # Human clarification
    clarification_answers: dict
    questions_asked: list

    # Search planning
    search_titles: list
    date_range: str
    max_days_old: int
    target_postings: int
    search_attempt: int

    # Job data
    postings: list
    total_postings: int

    # Analysis
    analysis: dict

    # Final report
    final_brief: dict
    markdown_report: str

    # Execution history
    errors: Annotated[list[str], add]
    run_notes: Annotated[list[str], add]
