
import json
import math
import os
import time
from datetime import datetime
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.types import interrupt

from app.graph.state import ScoutState
from app.schemas.brief import Insight, MarketBrief, Recommendation
from app.services.analysis import analyse_market, split_batches
from app.services.report import generate_markdown
from app.tools.jobs_api import search_jobs


load_dotenv()


# =========================================================
# CONFIGURATION
# =========================================================

MIN_POSTINGS_TO_ANALYSE = 30
MAX_BROADENING_RETRIES = 2
BATCH_SIZE = 200
DEFAULT_TARGET_POSTINGS = 200
MAX_TARGET_POSTINGS = 200

VAGUE_ROLES = {
    "engineer",
    "developer",
    "analyst",
    "manager",
    "designer",
    "consultant",
}

VAGUE_LOCATIONS = {
    "texas",
    "california",
    "usa",
    "united states",
    "india",
}


# =========================================================
# LOGGING AND GEMINI CONFIGURATION
# =========================================================

def log_step(message: str):
    """Print timestamped agent activity."""
    timestamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{timestamp}] [AGENT] {message}")


def get_llm():
    """Create the configured Gemini model."""

    api_key = os.getenv("GOOGLE_API_KEY")
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

    if not api_key:
        raise ValueError(
            "GOOGLE_API_KEY is missing. Add it to your .env file."
        )

    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=0,
        timeout=120,
        max_retries=1,
    )


def _error_text(exc: Exception) -> str:
    """Return a readable error message."""
    return str(exc)[:1500]


def is_gemini_blocking_error(state: dict) -> bool:
    """
    Identify quota and timeout errors.

    This prevents repeated Gemini calls after a blocked request.
    """

    errors = state.get("errors", []) or []

    blocking_terms = (
        "resource_exhausted",
        "quota",
        "429",
        "deadline_exceeded",
        "deadline exceeded",
        "504",
        "rate limit",
        "timed out",
        "timeout",
        "google_api_key is missing",
    )

    for error in errors:
        message = str(error).lower()

        if any(term in message for term in blocking_terms):
            return True

    return False


# =========================================================
# CLARIFICATION HELPERS
# =========================================================

def _normalise(value) -> str:
    return str(value or "").strip().lower()


def _role_is_vague(role: str) -> bool:
    return _normalise(role) in VAGUE_ROLES


def _location_is_vague(location: str) -> bool:
    return _normalise(location) in VAGUE_LOCATIONS


def _needs_clarification(state: dict) -> bool:
    role = str(state.get("role") or "").strip()
    location = str(state.get("location") or "").strip()

    return (
        not role
        or not location
        or _role_is_vague(role)
        or _location_is_vague(location)
    )


# =========================================================
# STEP 1: INTAKE
# =========================================================

def intake_node(state: ScoutState):
    """Validate the hiring request."""

    role = str(state.get("role") or "").strip()
    location = str(state.get("location") or "").strip()

    log_step("Hiring request validated")

    notes = ["Hiring request received and validated."]

    if not role:
        notes.append("Job role is missing.")

    if not location:
        notes.append("Hiring location is missing.")

    return {
        "role": role,
        "location": location,
        "run_notes": notes,
    }


def route_clarification(
    state: ScoutState,
) -> Literal["clarify", "plan"]:
    """Decide whether the request needs clarification."""

    if _needs_clarification(state):
        return "clarify"

    return "plan"


# =========================================================
# STEP 2: HUMAN-IN-THE-LOOP CLARIFICATION
# =========================================================

def clarify_node(state: ScoutState):
    """
    Pause the graph and ask targeted questions.

    The graph resumes using Command(resume=answers)
    with the same thread ID.
    """

    role = str(state.get("role") or "").strip()
    location = str(state.get("location") or "").strip()

    questions = []

    if not role:
        questions.append(
            "Which specific job role should I research?"
        )
    elif _role_is_vague(role):
        questions.append(
            f"What type of {role.lower()} do you mean "
            "(for example, software, civil or mechanical)?"
        )

    if not location:
        questions.append(
            "Which city or region should I use as the hiring location?"
        )
    elif _location_is_vague(location):
        questions.append(
            f"Which city or area in {location} should I search?"
        )

    questions = questions[:3]

    log_step("Clarification required. Pausing for user input.")

    answers = interrupt({
        "type": "clarification",
        "questions": questions,
        "current_role": role,
        "current_location": location,
    })

    if not isinstance(answers, dict):
        answers = {}

    updated_role = str(
        answers.get("role")
        or answers.get("job_role")
        or role
    ).strip()

    updated_location = str(
        answers.get("location")
        or answers.get("hiring_location")
        or location
    ).strip()

    updated_experience = str(
        answers.get("experience")
        or state.get("experience")
        or ""
    ).strip()

    updated_work_mode = str(
        answers.get("work_mode")
        or state.get("work_mode")
        or ""
    ).strip()

    log_step("Clarification answers received")

    return {
        "role": updated_role,
        "location": updated_location,
        "experience": updated_experience,
        "work_mode": updated_work_mode,
        "questions_asked": questions,
        "clarification_answers": answers,
        "run_notes": [
            "Clarification questions asked: "
            + " ".join(questions),

            "Clarification answers received: "
            + json.dumps(
                answers,
                ensure_ascii=False,
                default=str,
            ),
        ],
    }


def route_after_clarification(
    state: ScoutState,
) -> Literal["plan", "stop"]:
    """Check whether the user resolved the ambiguity."""

    if _needs_clarification(state):
        return "stop"

    return "plan"


# =========================================================
# STEP 3: SEARCH PLANNING
# =========================================================

def plan_node(state: ScoutState):
    """Prepare the initial search plan."""

    role = str(state.get("role") or "").strip()
    location = str(state.get("location") or "").strip()

    titles = [
        role,
        f"Junior {role}",
        f"Associate {role}",
    ]

    # Remove duplicate title variants.
    unique_titles = []
    seen = set()

    for title in titles:
        key = title.casefold()

        if key not in seen:
            unique_titles.append(title)
            seen.add(key)

    requested_target = int(
        state.get("target_postings")
        or DEFAULT_TARGET_POSTINGS
    )
    target = max(1, min(requested_target, MAX_TARGET_POSTINGS))

    max_days_old = int(
        state.get("max_days_old")
        or 30
    )

    log_step("Search plan generated")

    return {
        "search_titles": unique_titles,
        "target_postings": target,
        "max_days_old": max_days_old,
        "search_attempt": 0,
        "run_notes": [
            "Search plan generated.",
            f"Search titles: {', '.join(unique_titles)}",
            f"Location: {location}",
            f"Date range: Last {max_days_old} days.",
            f"Target postings: {target}.",
        ],
    }


# =========================================================
# SEARCH TOOL HELPERS
# =========================================================

def _get_tool_schema_fields():
    """Read the actual parameters accepted by search_jobs."""

    schema = getattr(search_jobs, "args_schema", None)

    if schema is None:
        return {}

    fields = getattr(schema, "model_fields", None)

    if fields is not None:
        return fields

    return getattr(schema, "__fields__", {}) or {}


def _build_search_tool_args(
    raw_args: dict,
    role: str,
    location: str,
    max_days_old: int,
    target_postings: int = DEFAULT_TARGET_POSTINGS,
):
    """
    Map Gemini-selected arguments to the actual tool schema.

    Only supported schema fields are passed to the tool.
    """

    raw_args = raw_args or {}
    state_target_postings = max(
        1,
        min(int(target_postings or DEFAULT_TARGET_POSTINGS), MAX_TARGET_POSTINGS),
    )

    aliases = {
        "role": [
            "role", "job_role", "job_title", "title", "query"
        ],
        "job_role": [
            "job_role", "role", "job_title", "title", "query"
        ],
        "job_title": [
            "job_title", "role", "job_role", "title", "query"
        ],
        "title": [
            "title", "role", "job_role", "job_title", "query"
        ],
        "query": [
            "query", "role", "job_role", "job_title", "title"
        ],
        "search_query": [
            "search_query", "query", "role", "job_title", "title"
        ],
        "location": ["location", "city", "where", "place"],
        "city": ["city", "location", "where", "place"],
        "where": ["where", "location", "city", "place"],
        "max_days_old": ["max_days_old", "days"],
        "days": ["days", "max_days_old"],
        "page": ["page"],
        "results_per_page": [
            "results_per_page", "limit"
        ],
        "limit": ["limit", "results_per_page"],
        "target_postings": ["target_postings", "target", "limit"],
        "target": ["target", "target_postings", "limit"],
        "country": ["country"],
    }

    schema_fields = _get_tool_schema_fields()

    if not schema_fields:
        return {
            "role": role,
            "location": location,
        }

    result = {}

    for field_name, field_info in schema_fields.items():

        selected_value = None

        # Prefer the model-selected value when supplied.
        for alias in aliases.get(field_name, [field_name]):
            if raw_args.get(alias) not in (None, ""):
                selected_value = raw_args[alias]
                break

        # Fill required search details from validated state.
        if selected_value is None:

            if field_name in {
                "role",
                "job_role",
                "job_title",
                "title",
                "query",
                "search_query",
            }:
                selected_value = role

            elif field_name in {
                "location",
                "city",
                "where",
            }:
                selected_value = location

            elif field_name in {
                "max_days_old",
                "days",
            }:
                selected_value = max_days_old

            elif field_name == "page":
                selected_value = 1

            elif field_name in {
                "results_per_page",
                "limit",
            }:
                selected_value = 50

            elif field_name in {"target_postings", "target"}:
                selected_value = int(
                    state_target_postings
                )

            elif field_name == "country":
                selected_value = os.getenv(
                    "ADZUNA_COUNTRY",
                    "in",
                )

        if selected_value is not None:
            result[field_name] = selected_value
            continue

        is_required = False

        if hasattr(field_info, "is_required"):
            is_required = field_info.is_required()
        elif getattr(field_info, "required", False):
            is_required = True

        if is_required:
            raise ValueError(
                "Cannot populate required search tool field: "
                f"{field_name}"
            )

    return result


def _extract_postings(result):
    """Extract job dictionaries from common tool response formats."""

    if result is None:
        return []

    if isinstance(result, list):
        return [
            item for item in result
            if isinstance(item, dict)
        ]

    if isinstance(result, str):
        try:
            parsed = json.loads(result)
            return _extract_postings(parsed)
        except json.JSONDecodeError:
            return []

    if isinstance(result, dict):

        # A single normalised job record.
        if result.get("title") and (
            result.get("job_id")
            or result.get("url")
            or result.get("company")
        ):
            return [result]

        for key in (
            "results",
            "jobs",
            "postings",
            "data",
            "items",
        ):
            if key in result:
                jobs = _extract_postings(result[key])

                if jobs:
                    return jobs

    return []


def _job_identity(job):
    """Create a stable deduplication key for a posting."""

    job_id = str(
        job.get("job_id") or ""
    ).strip()

    url = str(
        job.get("url") or ""
    ).strip()

    if job_id:
        return f"id:{job_id}"

    if url:
        return f"url:{url.rstrip('/').lower()}"

    title = str(
        job.get("title") or ""
    ).strip().lower()

    company = job.get("company") or ""

    if isinstance(company, dict):
        company = (
            company.get("display_name")
            or company.get("name")
            or ""
        )

    location = job.get("location") or ""

    if isinstance(location, dict):
        location = location.get("display_name") or ""

    return (
        f"fallback:{title}|"
        f"{str(company).strip().lower()}|"
        f"{str(location).strip().lower()}"
    )


# =========================================================
# STEP 4: FETCH REAL JOB POSTINGS
# =========================================================

def fetch_node(state: ScoutState):
    """
    Ask Gemini to select and call the Adzuna search tool.

    Retrieved postings are deduplicated across search attempts.
    """

    role = str(state.get("role") or "").strip()
    location = str(state.get("location") or "").strip()

    titles = state.get("search_titles") or [role]

    search_attempt = int(
        state.get("search_attempt") or 0
    )

    max_days_old = int(
        state.get("max_days_old") or 30
    )
    target_postings = max(
        1,
        min(
            int(state.get("target_postings") or DEFAULT_TARGET_POSTINGS),
            MAX_TARGET_POSTINGS,
        ),
    )

    existing_postings = list(
        state.get("postings") or []
    )

    previous_ids = {
        _job_identity(job)
        for job in existing_postings
        if isinstance(job, dict)
    }

    # Select the newly introduced titles for this attempt.
    if search_attempt == 0:
        candidate_titles = titles[:3] or titles
    else:
        start_index = 3 + ((search_attempt - 1) * 3)

        candidate_titles = titles[
            start_index:start_index + 3
        ] or titles

    fallback_title = candidate_titles[0]

    log_step("Gemini selecting Adzuna search tool")

    started = time.time()

    try:
        selected_args = {}
        selected_title = fallback_title
        selection_warning = None

        # Gemini chooses the query when available. A Gemini quota/timeout
        # must NOT prevent the real jobs API from being queried.
        try:
            llm = get_llm()
            tool_enabled_llm = llm.bind_tools([search_jobs])

            instruction = f"""
You are selecting a search query for a real job-search API.
Role: {role}
Location: {location}
Experience: {state.get("experience") or "Not specified"}
Work mode: {state.get("work_mode") or "Not specified"}
Available title variants: {json.dumps(candidate_titles, ensure_ascii=False)}
Date window: Last {max_days_old} days.
Call search_jobs exactly once. Choose one supplied title and the supplied location.
Do not invent another city or job category.
"""
            response = tool_enabled_llm.invoke([
                SystemMessage(content=instruction),
                HumanMessage(content="Select the most relevant job search."),
            ])

            tool_calls = getattr(response, "tool_calls", []) or []
            if tool_calls:
                selected_args = tool_calls[0].get("args", {}) or {}
                proposed_title = (
                    selected_args.get("role")
                    or selected_args.get("job_role")
                    or selected_args.get("job_title")
                    or selected_args.get("title")
                    or selected_args.get("query")
                    or selected_args.get("search_query")
                )
                if proposed_title:
                    match = next((
                        title for title in candidate_titles
                        if title.casefold() == str(proposed_title).strip().casefold()
                    ), None)
                    if match:
                        selected_title = match
            else:
                selection_warning = "Gemini returned no tool call; used planned search title."
        except Exception as llm_exc:
            selection_warning = (
                "Gemini tool selection failed; Adzuna was called using "
                f"the planned title. Cause: {_error_text(llm_exc)}"
            )
            log_step(selection_warning)

        log_step(
            "Search query selected in "
            f"{time.time() - started:.1f}s; title={selected_title!r}"
        )

        tool_args = _build_search_tool_args(
            raw_args=selected_args,
            role=selected_title,
            location=location,
            max_days_old=max_days_old,
            target_postings=target_postings,
        )

        log_step("Calling Adzuna API")

        api_started = time.time()

        result = search_jobs.invoke(tool_args)

        log_step(
            f"Adzuna completed in "
            f"{time.time() - api_started:.1f}s"
        )

        new_postings = _extract_postings(result)

        merged_postings = list(existing_postings)
        seen_ids = set(previous_ids)

        new_unique_count = 0

        for job in new_postings:

            identity = _job_identity(job)

            if identity in seen_ids:
                continue

            seen_ids.add(identity)
            merged_postings.append(job)
            new_unique_count += 1

        log_step(
            f"Total unique postings collected: "
            f"{len(merged_postings)}"
        )

        return {
            "postings": merged_postings,
            "total_postings": len(merged_postings),
            "run_notes": [
                f"Search executed for title: {selected_title}.",
                f"Retrieved {new_unique_count} new unique postings.",
                f"Total unique postings: {len(merged_postings)}.",
            ] + ([selection_warning] if selection_warning else []),
            "errors": ([selection_warning] if selection_warning else []),
        }

    except Exception as exc:

        message = _error_text(exc)

        log_step(
            f"Job search failed: {message}"
        )

        return {
            "errors": [
                f"Job search failed: {message}"
            ],
            "run_notes": [
                "Job search encountered an error. "
                "The graph will follow its retry or fallback route."
            ],
        }


# =========================================================
# STEP 5: SEARCH ROUTING
# =========================================================

def route_results(
    state: ScoutState,
) -> Literal["broaden", "analyse", "stop"]:
    """
    Decide whether to analyse or broaden the search.

    Uses the actual posting list when available.
    Falls back to total_postings for compatibility with
    graph states and tests that only provide the total count.
    """

    postings = state.get("postings") or []

    if postings:
        total = len(postings)
    else:
        total = int(
            state.get("total_postings") or 0
        )

    attempt = int(
        state.get("search_attempt") or 0
    )

    # Search broadening is deterministic and must continue even when
    # Gemini is unavailable; fetch_node falls back to the planned title.
    # Enough postings collected.
    if total >= MIN_POSTINGS_TO_ANALYSE:
        return "analyse"

    # Maximum two broadening retries.
    if attempt >= MAX_BROADENING_RETRIES:
        return "analyse"

    return "broaden"


def broaden_node(state: ScoutState):
    """Add broader title variants, with two maximum retries."""

    role = str(
        state.get("role") or ""
    ).strip()

    current_titles = list(
        state.get("search_titles") or [role]
    )

    attempt = int(
        state.get("search_attempt") or 0
    ) + 1

    if attempt == 1:

        new_titles = [
            f"{role} Specialist",
            f"{role} Professional",
            f"Graduate {role}",
        ]

    else:

        new_titles = [
            f"Entry Level {role}",
            f"{role} Trainee",
            f"{role} Associate",
        ]

    seen = {
        title.casefold()
        for title in current_titles
    }

    for title in new_titles:

        if title.casefold() not in seen:
            current_titles.append(title)
            seen.add(title.casefold())

    log_step(
        f"Search broadening attempt {attempt}"
    )

    return {
        "search_titles": current_titles,
        "search_attempt": attempt,
        "run_notes": [
            f"Search broadened. Attempt {attempt} of "
            f"{MAX_BROADENING_RETRIES}.",
            f"Additional title variants: {', '.join(new_titles)}.",
        ],
    }


# =========================================================
# BATCH ANALYSIS SCHEMAS
# =========================================================

class BatchObservation(BaseModel):
    finding: str = Field(
        description="A concise observation from this batch."
    )

    explanation: str = Field(
        description="Explanation grounded in the batch records."
    )


class BatchAnalysis(BaseModel):
    batch_summary: str = Field(
        description="A short summary of this batch of postings."
    )

    observations: list[BatchObservation] = Field(
        default_factory=list,
        description="Evidence-based observations from this batch.",
    )


def _job_evidence(job: dict, index: int):
    """Prepare a compact job record for the LLM."""

    company = job.get("company") or ""

    if isinstance(company, dict):
        company = (
            company.get("display_name")
            or company.get("name")
            or ""
        )

    location = job.get("location") or ""

    if isinstance(location, dict):
        location = location.get("display_name") or ""

    description = str(
        job.get("description") or ""
    )

    description = " ".join(
        description.split()
    )

    return {
        "posting_number": index,
        "title": job.get("title"),
        "company": company,
        "location": location,
        "created": job.get("created"),
        "salary_min": job.get("salary_min"),
        "salary_max": job.get("salary_max"),
        "salary_is_predicted": job.get("salary_is_predicted"),
        "description_excerpt": description[:350],
        "source_url": job.get("url"),
    }


# =========================================================
# VERIFIED MARKET INSIGHTS
# =========================================================

def _confidence_for_count(
    count: int,
    total: int,
) -> str:
    """
    Confidence thresholds:

    High: at least 50% and at least 10 postings.
    Medium: at least 20% and at least 5 postings.
    Low: thinner evidence.
    """

    if total <= 0:
        return "Low"

    if count >= max(
        10,
        math.ceil(total * 0.50),
    ):
        return "High"

    if count >= max(
        5,
        math.ceil(total * 0.20),
    ):
        return "Medium"

    return "Low"


def _display_skill_name(skill: str) -> str:
    """Preserve conventional capitalization for common technical skills."""
    aliases = {
        "sql": "SQL",
        "postgres": "Postgres",
        "postgresql": "PostgreSQL",
        "power bi": "Power BI",
        "aws": "AWS",
        "gcp": "GCP",
        "api": "API",
        "apis": "APIs",
        "etl": "ETL",
        "excel": "Excel",
        "python": "Python",
        "java": "Java",
        "javascript": "JavaScript",
        "typescript": "TypeScript",
        "mongodb": "MongoDB",
        "mysql": "MySQL",
        "nosql": "NoSQL",
        "dbt": "dbt",
        "azure": "Azure",
    }
    key = str(skill or "").strip().casefold()
    return aliases.get(key, str(skill or "").strip().title())


def _build_verified_insights(
    stats: dict,
) -> list[Insight]:
    """
    Build insights from Python-calculated statistics.

    Gemini does not determine the numerical posting counts.
    """

    total = int(
        stats.get("total_postings") or 0
    )

    if total <= 0:
        return []

    insights = []

    # 1. Recent demand.
    recent_30 = int(
        stats.get("recent_30_days") or 0
    )

    if recent_30 > 0:

        share = (recent_30 / total) * 100

        insights.append(
            Insight(
                finding=(
                    f"{recent_30} of {total} postings "
                    "were listed in the last 30 days."
                ),
                confidence=_confidence_for_count(
                    recent_30,
                    total,
                ),
                postings_count=recent_30,
                explanation=(
                    f"{recent_30}/{total} postings "
                    f"({share:.1f}%) have a creation date "
                    "within the last 30 days."
                ),
            )
        )

    # 2. Most frequent employer.
    employers = stats.get("top_employers") or []

    if employers:

        top_employer = employers[0]

        company = (
            top_employer.get("company")
            or "Unknown employer"
        )

        count = int(
            top_employer.get("postings_count") or 0
        )

        if count > 0:

            insights.append(
                Insight(
                    finding=(
                        f"{company} has the highest posting count "
                        "in the retrieved sample."
                    ),
                    confidence=_confidence_for_count(
                        count,
                        total,
                    ),
                    postings_count=count,
                    explanation=(
                        f"{company} appears in {count} of "
                        f"{total} retrieved postings."
                    ),
                )
            )

    # 3. Most frequently identified skill.
    skills = stats.get("top_skills") or []

    if skills:

        top_skill = skills[0]

        skill = str(
            top_skill.get("skill") or ""
        )

        count = int(
            top_skill.get("postings_count") or 0
        )

        if skill and count > 0:

            insights.append(
                Insight(
                    finding=(
                        f"{_display_skill_name(skill)} is the most frequently "
                        "identified skill in the retrieved sample."
                    ),
                    confidence=_confidence_for_count(
                        count,
                        total,
                    ),
                    postings_count=count,
                    explanation=(
                        f"Python extraction identified {skill} "
                        f"in {count} of {total} postings. "
                        "Each posting contributes at most one "
                        "count for this skill."
                    ),
                )
            )

    # 4. Salary disclosure.
    salary = stats.get("salary") or {}

    disclosed = int(
        salary.get("employer_disclosed_records") or 0
    )

    undisclosed = max(
        0,
        total - disclosed,
    )

    if undisclosed > 0:

        disclosure_pct = (
            disclosed / total
        ) * 100 if total else 0

        insights.append(
            Insight(
                finding=(
                    f"{undisclosed} of {total} postings "
                    "do not contain employer-disclosed salary data."
                ),
                confidence=_confidence_for_count(
                    undisclosed,
                    total,
                ),
                postings_count=undisclosed,
                explanation=(
                    f"The employer-disclosed salary rate is "
                    f"{disclosure_pct:.1f}% in this sample. "
                    "Predicted salary values are not treated "
                    "as employer disclosures."
                ),
            )
        )

    return insights


# =========================================================
# STEP 6: MARKET ANALYSIS
# =========================================================

def analyse_node(state: ScoutState):
    """
    Calculate market statistics using Python.

    For more than 200 postings, split records into batches
    and use Gemini to analyse each batch.
    """

    postings = list(
        state.get("postings") or []
    )

    log_step(
        f"Starting analysis for {len(postings)} postings"
    )

    stats = analyse_market(
        postings,
        salary_period=state.get("salary_period"),
        currency=state.get("currency", "INR"),
    )

    stats["batch_observations"] = []
    stats["llm_evidence"] = []

    # Up to 200 postings: no separate batch LLM calls.
    if len(postings) <= BATCH_SIZE:

        stats["llm_evidence"] = [
            _job_evidence(job, index)
            for index, job in enumerate(
                postings,
                start=1,
            )
        ]

        log_step(
            "Posting evidence prepared for final analysis"
        )

    # More than 200 postings: analyse in batches.
    else:

        batches = split_batches(
            postings,
            BATCH_SIZE,
        )

        log_step(
            f"Large dataset detected: {len(postings)} postings "
            f"split into {len(batches)} batches."
        )

        try:

            llm = get_llm()

            batch_llm = llm.with_structured_output(
                BatchAnalysis
            )

            merged_observations = []

            for batch_index, batch in enumerate(
                batches,
                start=1,
            ):

                log_step(
                    f"Analysing batch {batch_index}/{len(batches)} "
                    f"with {len(batch)} postings."
                )

                evidence = [
                    _job_evidence(job, index)
                    for index, job in enumerate(
                        batch,
                        start=1,
                    )
                ]

                prompt = f"""
Analyse this batch of job postings for a talent market report.

Batch number: {batch_index}
Postings in this batch: {len(batch)}

Job posting evidence:
{json.dumps(evidence, ensure_ascii=False, default=str)}

Return concise observations supported by these records.

Rules:
- Do not invent salary values, employers, skills or posting counts.
- Do not assume candidate supply from job advertisements.
- Do not claim that a skill is required unless it appears in the evidence.
- Keep observations specific to this batch.
"""

                result = batch_llm.invoke([
                    SystemMessage(
                        content=(
                            "You are a careful recruitment market "
                            "research analyst. Use only supplied evidence."
                        )
                    ),
                    HumanMessage(content=prompt),
                ])

                batch_dict = (
                    result.model_dump()
                    if hasattr(result, "model_dump")
                    else dict(result)
                )

                merged_observations.append({
                    "batch_number": batch_index,
                    "postings_in_batch": len(batch),
                    **batch_dict,
                })

            stats["batch_observations"] = merged_observations

        except Exception as exc:

            message = _error_text(exc)

            log_step(
                f"Batch LLM analysis could not complete: {message}"
            )

            stats["batch_analysis_note"] = (
                "One or more LLM batch analyses failed. "
                "Deterministic Python market statistics remain available."
            )

            return {
                "analysis": stats,
                "errors": [
                    f"Batch analysis warning: {message}"
                ],
                "run_notes": [
                    "Python market statistics were calculated.",
                    "One or more optional LLM batch analyses failed.",
                ],
            }

    log_step(
        f"Python analysed {len(postings)} postings"
    )

    return {
        "analysis": stats,
        "run_notes": [
            f"Python analysed {len(postings)} postings.",
            "Employer, skill, recency and salary statistics calculated.",
            "Evidence prepared for LLM interpretation.",
        ],
    }


def route_after_analysis(
    state: ScoutState,
) -> Literal["brief"]:
    """Continue to the final brief using available evidence."""

    return "brief"


# =========================================================
# FINAL BRIEF HELPERS
# =========================================================

def _fallback_summary(
    state: dict,
    stats: dict,
) -> str:
    """Create a factual summary when Gemini is unavailable."""

    role = state.get("role") or "the requested role"
    location = state.get("location") or "the requested location"

    total = int(
        stats.get("total_postings") or 0
    )

    recent_30 = int(
        stats.get("recent_30_days") or 0
    )

    if total == 0:
        return (
            f"No matching postings were collected for {role} "
            f"in {location}. The market could not be assessed "
            "from the available search results."
        )

    top_employers = stats.get("top_employers") or []

    employer_sentence = ""

    if top_employers:

        names = [
            item["company"]
            for item in top_employers[:3]
            if item.get("company")
        ]

        if names:
            employer_sentence = (
                "The most frequently represented employers include "
                + ", ".join(names)
                + ". "
            )

    return (
        f"The retrieved sample contains {total} postings for "
        f"{role} in {location}, with {recent_30} listed "
        "in the last 30 days. "
        f"{employer_sentence}"
        "These figures describe the retrieved postings and should "
        "not be treated as a complete count of the local labour market."
    )


def _fallback_outlook(stats: dict):
    """Use a conservative label because job ads do not measure candidate supply."""
    total = int(stats.get("total_postings") or 0)
    dated = int(stats.get("dated_postings") or 0)
    recent_30 = int(stats.get("recent_30_days") or 0)

    if total == 0:
        reason = (
            "No usable postings were retrieved, so the hiring outlook "
            "cannot be determined from this search. Candidate supply "
            "was not measured."
        )
    elif total < MIN_POSTINGS_TO_ANALYSE:
        reason = (
            f"Only {total} postings were retrieved, which is too small "
            "a sample for a reliable hiring-market classification. "
            "Candidate supply was not measured."
        )
    else:
        reason = (
            f"The retrieved sample contains {total} postings, including "
            f"{recent_30} of {dated} dated postings from the last 30 days. "
            "This is an advertised-demand signal only; candidate supply "
            "was not measured."
        )

    # Competitive is the least over-claiming of the required three labels
    # when candidate supply and actual hiring difficulty are unknown.
    return "Competitive", reason


def _public_market_statistics(stats: dict) -> dict:
    """
    Return statistics intended for JSON export.

    Internal LLM prompt evidence is excluded.
    """

    allowed_keys = [
        "total_postings",
        "recent_7_days",
        "recent_30_days",
        "dated_postings",
        "company_counts",
        "top_employers",
        "skill_counts",
        "top_skills",
        "salary",
        "salary_records",
        "salary_disclosure_count",
        "salary_disclosure_pct",
        "salary_median",
        "salary_p25",
        "salary_p75",
        "methodology",
    ]

    return {
        key: stats[key]
        for key in allowed_keys
        if key in stats
    }


def _run_notes_for_brief(
    state: dict,
    stats: dict,
) -> list[str]:
    """Prepare run notes for the final report."""

    notes = list(
        state.get("run_notes") or []
    )

    questions = state.get("questions_asked") or []
    answers = state.get("clarification_answers") or {}

    if questions:
        notes.append(
            "Clarification questions asked: "
            + json.dumps(
                questions,
                ensure_ascii=False,
            )
        )

    if answers:
        notes.append(
            "Clarification answers: "
            + json.dumps(
                answers,
                ensure_ascii=False,
                default=str,
            )
        )

    notes.append(
        f"Unique postings analysed: "
        f"{stats.get('total_postings', 0)}."
    )

    notes.append(
        f"Search broadening attempts: "
        f"{state.get('search_attempt', 0)}."
    )

    if stats.get("total_postings", 0) < MIN_POSTINGS_TO_ANALYSE:
        notes.append(
            "Fewer than 30 postings were collected. "
            "Findings should be treated as directional."
        )

    if not (stats.get("salary") or {}).get("comparable"):
        notes.append(
            "Comparable salary statistics unavailable."
        )

    notes.append(
        "Candidate supply, applicant competition and time-to-fill "
        "were not directly measured."
    )

    # Remove exact duplicate notes while preserving order.
    unique = []
    seen = set()

    for note in notes:
        if note not in seen:
            unique.append(note)
            seen.add(note)

    return unique


# =========================================================
# STEP 7: FINAL STRUCTURED MARKET BRIEF
# =========================================================

def brief_node(state: ScoutState):
    """
    Generate the final structured market brief.

    Gemini produces the narrative.
    Python controls the quantitative statistics,
    verified insights, skill counts and salary figures.
    """

    stats = dict(
        state.get("analysis") or {}
    )

    postings = list(
        state.get("postings") or []
    )

    log_step(
        "Generating final structured market brief"
    )

    # Build numerical findings using Python statistics.
    verified_insights = _build_verified_insights(
        stats
    )

    salary = stats.get("salary") or {}

    currency = str(
        state.get("currency")
        or salary.get("currency")
        or "INR"
    )

    salary_period = (
        salary.get("period")
        or state.get("salary_period")
        or None
    )

    salary_min = (
        salary.get("p25")
        if salary.get("comparable")
        else None
    )

    salary_max = (
        salary.get("p75")
        if salary.get("comparable")
        else None
    )

    # Skills come from measured Python frequencies.
    top_skills = [
        item["skill"]
        for item in (stats.get("top_skills") or [])[:5]
        if item.get("skill")
    ]

    recommendation = Recommendation(
        suggested_title=str(
            state.get("role") or "Recommended role"
        ),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        salary_period=salary_period,
        top_skills=top_skills,
    )

    # Deterministic fallback content.
    fallback_outlook, fallback_reason = _fallback_outlook(
        stats
    )

    summary = _fallback_summary(
        state,
        stats,
    )

    outlook = fallback_outlook
    outlook_reason = fallback_reason

    # Don't make additional Gemini calls after a quota/timeout error.
    should_call_gemini = not is_gemini_blocking_error(
        state
    )

    state_errors = []

    if should_call_gemini:

        try:

            llm = get_llm()

            structured_llm = llm.with_structured_output(
                MarketBrief
            )

            compact_evidence = (
                stats.get("llm_evidence") or []
            )

            if not compact_evidence and postings:

                compact_evidence = [
                    _job_evidence(job, index)
                    for index, job in enumerate(
                        postings[:200],
                        start=1,
                    )
                ]

            prompt_data = {
                "role": state.get("role"),
                "location": state.get("location"),
                "experience": state.get("experience"),
                "work_mode": state.get("work_mode"),
                "currency": currency,
                "salary_period": salary_period,
                "market_statistics": _public_market_statistics(
                    stats
                ),
                "job_posting_evidence": compact_evidence,
                "batch_observations": stats.get(
                    "batch_observations",
                    [],
                ),
            }

            system_prompt = """
You are a recruitment market research analyst preparing
a client-ready Talent Market Scout brief.

Return a structured MarketBrief object.

EVIDENCE RULES:

1. Use only the supplied job posting evidence and Python statistics.
2. Do not invent employers, job counts, skill counts or salary values.
3. Python statistics are authoritative for numerical claims.
4. The sample is not necessarily the complete local labour market.
5. Candidate supply, applicant volume and time-to-fill have not
   been directly measured.
6. Do not claim candidate scarcity or abundance without evidence.
7. Do not estimate salary when comparable disclosed data is unavailable.
8. Write a natural, specific, two-to-three sentence summary.
9. Select exactly one hiring outlook:
   Favourable, Competitive, or Hard to fill.
10. Explain the hiring outlook in one sentence.
11. Acknowledge the candidate-supply measurement limitation.
12. Keep the suggested title aligned with the requested role.
13. Top skills must come from supplied Python statistics.
14. Avoid unsupported claims such as severe talent shortages.
15. Insights will be replaced by Python-verified findings.
    Do not invent insight counts.
"""

            log_step(
                "Calling Gemini for the structured market brief"
            )

            llm_started = time.time()

            generated = structured_llm.invoke([
                SystemMessage(
                    content=system_prompt
                ),
                HumanMessage(
                    content=(
                        "Prepare the final brief from this evidence:\n"
                        + json.dumps(
                            prompt_data,
                            ensure_ascii=False,
                            default=str,
                        )
                    )
                ),
            ])

            log_step(
                "Final brief generated in "
                f"{time.time() - llm_started:.1f}s"
            )

            # Keep only the narrative parts from Gemini.
            # The counts and insights remain Python-controlled.
            if isinstance(generated, MarketBrief):

                if generated.summary.strip():
                    summary = generated.summary.strip()

                # Do not let the LLM infer candidate supply or scarcity
                # from job advertisements. Keep the evidence-safe outlook.
                outlook = fallback_outlook
                outlook_reason = fallback_reason

        except Exception as exc:

            message = _error_text(exc)

            log_step(
                "Structured brief generation failed; "
                f"using deterministic fallback: {message}"
            )

            state_errors.append(
                f"Final brief generation warning: {message}"
            )

    else:

        log_step(
            "Skipping Gemini call because a quota or timeout "
            "error was already detected."
        )

    # Always disclose the candidate-supply limitation.
    limitation = (
        "Candidate supply was not directly measured."
    )

    normalized_reason = " ".join(outlook_reason.casefold().split())
    normalized_limitation = " ".join(limitation.casefold().split())

    if normalized_limitation not in normalized_reason:

        outlook_reason = (
            outlook_reason.rstrip(". ")
            + ". "
            + limitation
        )

    if outlook not in {
        "Favourable",
        "Competitive",
        "Hard to fill",
    }:

        outlook = fallback_outlook
        outlook_reason = fallback_reason

    run_notes = _run_notes_for_brief(
        state,
        stats,
    )

    final_brief = MarketBrief(
        summary=summary,
        insights=verified_insights,
        recommendations=recommendation,
        hiring_outlook=outlook,
        hiring_outlook_reason=outlook_reason,
        run_notes=run_notes,
    )

    # Pydantic model to JSON-compatible dictionary.
    final_dict = final_brief.model_dump(
        mode="json"
    )

    # Include Python-calculated statistics in JSON.
    final_dict["market_statistics"] = (
        _public_market_statistics(stats)
    )

    # Generate Markdown from the same statistics.
    markdown_report = generate_markdown(
        final_dict,
        stats,
    )

    clean_analysis = _public_market_statistics(
        stats
    )

    log_step(
        "Market research completed successfully"
    )

    return {
        "final_brief": final_dict,
        "markdown_report": markdown_report,
        "analysis": clean_analysis,
        "errors": state_errors,
        "run_notes": [
            "Final structured market brief generated.",
            "Quantitative findings verified against Python statistics.",
            "JSON and Markdown reports generated.",
        ],
    }
