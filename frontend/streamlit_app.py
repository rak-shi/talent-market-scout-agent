
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from langgraph.types import Command


# =========================================================
# PROJECT PATH AND IMPORTS
# =========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Load local .env values when running on a developer machine.
load_dotenv(PROJECT_ROOT / ".env")

# Streamlit Community Cloud stores credentials in st.secrets.
# Copy them into environment variables before importing application
# modules, because the Adzuna and Gemini services read os.getenv().
STREAMLIT_SECRET_KEYS = (
    "ADZUNA_APP_ID",
    "ADZUNA_APP_KEY",
    "ADZUNA_COUNTRY",
    "GOOGLE_API_KEY",
    "GEMINI_MODEL",
    "ADZUNA_SALARY_PERIOD",
)

for secret_key in STREAMLIT_SECRET_KEYS:
    # Preserve values already loaded from the local .env file.
    if os.getenv(secret_key):
        continue

    try:
        secret_value = st.secrets.get(secret_key)
    except Exception:
        # Local runs may not have a Streamlit secrets.toml file.
        secret_value = None

    if secret_value is not None:
        os.environ[secret_key] = str(secret_value)

from app.graph.workflow import graph
from app.services.report import generate_markdown


# =========================================================
# STREAMLIT PAGE CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="Talent Market Scout",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# =========================================================
# APPLICATION STYLING
# =========================================================

st.markdown(
    """
    <style>
        .block-container {
            padding-top: 2rem;
            padding-bottom: 3rem;
            max-width: 1250px;
        }

        .main-title {
            font-size: 2.1rem;
            font-weight: 750;
            margin-bottom: 0.2rem;
        }

        .subtitle {
            color: #8b8b8b;
            font-size: 1rem;
            margin-bottom: 1.5rem;
        }

        .section-gap {
            margin-top: 1.5rem;
        }

        div[data-testid="stMetric"] {
            border: 1px solid rgba(128, 128, 128, 0.2);
            padding: 14px;
            border-radius: 10px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# SESSION STATE
# =========================================================

DEFAULT_SESSION_VALUES = {
    "final_result": None,
    "graph_result": None,
    "interrupt_payload": None,
    "is_paused": False,
    "current_config": None,
    "current_request": None,
    "start_time": None,
    "execution_seconds": None,
    "sample_saved": False,
    "application_error": None,
}


def initialise_session():
    """Initialize Streamlit session state."""

    for key, value in DEFAULT_SESSION_VALUES.items():
        if key not in st.session_state:
            st.session_state[key] = value


initialise_session()


# =========================================================
# INITIAL GRAPH STATE
# =========================================================

def create_initial_state(
    role,
    location,
    experience,
    work_mode,
    currency,
    date_range,
    max_days_old,
):
    """
    Create the initial LangGraph state.

    Field names match the existing ScoutState definition.
    """

    salary_period = (
        os.getenv("ADZUNA_SALARY_PERIOD") or None
    )

    return {
        "role": role.strip(),
        "location": location.strip(),
        "experience": experience.strip(),
        "work_mode": work_mode,
        "currency": currency,
        "salary_period": salary_period,

        "clarification_answers": {},
        "questions_asked": [],

        "search_titles": [],
        "date_range": date_range,
        "max_days_old": max_days_old,
        "target_postings": 200,
        "search_attempt": 0,

        "postings": [],
        "total_postings": 0,

        "analysis": {},
        "final_brief": {},
        "markdown_report": "",

        "errors": [],
        "run_notes": [],
    }


# =========================================================
# GENERAL DATA HELPERS
# =========================================================

def to_dict(value):
    """Convert Pydantic objects or mappings to dictionaries."""

    if isinstance(value, dict):
        return value

    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")

    return {}


def get_recommendations(brief):
    """Read recommendation data safely."""

    recommendations = brief.get("recommendations", {})

    if isinstance(recommendations, list):
        recommendations = (
            recommendations[0]
            if recommendations
            else {}
        )

    return to_dict(recommendations)


def display_skill_name(skill):
    """Format technical skill names consistently."""

    skill_names = {
        "sql": "SQL",
        "aws": "AWS",
        "gcp": "GCP",
        "postgresql": "PostgreSQL",
        "postgres": "PostgreSQL",
        "mysql": "MySQL",
        "mongodb": "MongoDB",
        "javascript": "JavaScript",
        "typescript": "TypeScript",
        "power bi": "Power BI",
        "excel": "Excel",
        "python": "Python",
        "java": "Java",
        "etl": "ETL",
        "dbt": "dbt",
        "api": "API",
        "html": "HTML",
        "css": "CSS",
        "github": "GitHub",
        "git": "Git",
        "numpy": "NumPy",
    }

    normalized = str(skill or "").strip().casefold()

    return skill_names.get(
        normalized,
        normalized.title(),
    )


def format_number(value):
    """Safely format numerical values."""

    if value is None:
        return "Not available"

    try:
        return f"{float(value):,.2f}".rstrip("0").rstrip(".")
    except (ValueError, TypeError):
        return str(value)


def format_percentage(value):
    """Safely format percentages."""

    try:
        return f"{float(value):.1f}%"
    except (ValueError, TypeError):
        return "Not available"


def get_market_statistics(result):
    """
    Read Python-calculated market statistics.

    Supports both the current analysis state and the
    market_statistics field in the final JSON.
    """

    analysis = to_dict(result.get("analysis"))

    brief = to_dict(result.get("final_brief"))

    if analysis:
        return analysis

    return to_dict(
        brief.get("market_statistics")
    )


# =========================================================
# INTERRUPT HANDLING
# =========================================================

def get_interrupt_payload(result):
    """Extract the clarification payload from LangGraph."""

    if not isinstance(result, dict):
        return None

    interrupts = result.get("__interrupt__")

    if not interrupts:
        return None

    if isinstance(interrupts, (list, tuple)):
        interrupt_item = interrupts[0]
    else:
        interrupt_item = interrupts

    if isinstance(interrupt_item, dict):
        payload = interrupt_item.get("value", interrupt_item)
    else:
        payload = getattr(
            interrupt_item,
            "value",
            None,
        )

    if isinstance(payload, dict):
        return payload

    return None


# =========================================================
# SAMPLE FILE SAVING
# =========================================================

def safe_filename(value):
    """Create a safe filename from the job role."""

    value = str(value or "market_report").lower()

    value = re.sub(
        r"[^a-z0-9]+",
        "_",
        value,
    )

    return value.strip("_") or "market_report"


def save_sample_outputs(result, request_data):
    """
    Save a completed market brief as JSON and Markdown.

    Sample output is stored in the project's samples folder.
    """

    samples_dir = PROJECT_ROOT / "samples"
    samples_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    brief = to_dict(
        result.get("final_brief")
    )

    if not brief:
        return None

    markdown = result.get("markdown_report") or ""

    if not markdown:
        markdown = generate_markdown(
            brief,
            get_market_statistics(result),
        )

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    role_slug = safe_filename(
        request_data.get("role")
    )

    base_name = f"{role_slug}_{timestamp}"

    json_path = samples_dir / f"{base_name}.json"
    markdown_path = samples_dir / f"{base_name}.md"

    export_data = dict(brief)

    export_data["request"] = {
        "role": request_data.get("role"),
        "location": request_data.get("location"),
        "experience": request_data.get("experience"),
        "work_mode": request_data.get("work_mode"),
        "currency": request_data.get("currency"),
    }

    export_data["questions_asked"] = (
        result.get("questions_asked") or []
    )

    export_data["clarification_answers"] = (
        result.get("clarification_answers") or {}
    )

    with open(
        json_path,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            export_data,
            file,
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    with open(
        markdown_path,
        "w",
        encoding="utf-8",
    ) as file:
        file.write(markdown)

    return {
        "json_path": json_path,
        "markdown_path": markdown_path,
        "json_data": export_data,
        "markdown": markdown,
    }


# =========================================================
# GRAPH RESULT HANDLING
# =========================================================

def handle_graph_result(result):
    """Store a graph result and detect interruption or completion."""

    st.session_state.graph_result = result

    interrupt_payload = get_interrupt_payload(result)

    if interrupt_payload is not None:

        st.session_state.is_paused = True
        st.session_state.interrupt_payload = interrupt_payload
        st.session_state.final_result = None

        return

    st.session_state.is_paused = False
    st.session_state.interrupt_payload = None

    final_brief = result.get("final_brief")

    if final_brief:

        st.session_state.final_result = result

        if st.session_state.start_time is not None:
            st.session_state.execution_seconds = (
                time.perf_counter()
                - st.session_state.start_time
            )

        # Save each completed run only once.
        if not st.session_state.sample_saved:

            try:

                saved = save_sample_outputs(
                    result,
                    st.session_state.current_request or {},
                )

                if saved:
                    st.session_state.sample_saved = True
                    st.session_state.saved_files = saved

            except Exception as exc:

                st.session_state.application_error = (
                    f"Report saving failed: {exc}"
                )

    else:

        # No final brief may mean the graph stopped because
        # clarification remained incomplete or search failed.
        st.session_state.final_result = None


# =========================================================
# CLARIFICATION FORM
# =========================================================

def render_clarification_form():
    """Display questions raised by the LangGraph interrupt."""

    payload = (
        st.session_state.interrupt_payload or {}
    )

    questions = payload.get("questions") or []

    request_data = (
        st.session_state.current_request or {}
    )

    st.divider()

    st.subheader("Additional information required")

    st.info(
        "The agent needs a little more information "
        "before it can continue the market research."
    )

    for question in questions:
        st.write(f"- {question}")

    current_role = (
        payload.get("current_role")
        or request_data.get("role")
        or ""
    )

    current_location = (
        payload.get("current_location")
        or request_data.get("location")
        or ""
    )

    with st.form("clarification_form"):

        role = st.text_input(
            "Job role",
            value=current_role,
        )

        location = st.text_input(
            "Hiring location",
            value=current_location,
        )

        experience = st.text_input(
            "Experience level",
            value=request_data.get("experience", ""),
        )

        work_modes = [
            "Any",
            "Remote",
            "Onsite",
            "Hybrid",
        ]

        current_mode = request_data.get(
            "work_mode",
            "Any",
        )

        if current_mode not in work_modes:
            current_mode = "Any"

        work_mode = st.selectbox(
            "Work mode",
            options=work_modes,
            index=work_modes.index(current_mode),
        )

        submitted = st.form_submit_button(
            "Continue Market Research",
            type="primary",
            width="stretch",
        )

    if submitted:

        if not role.strip() or not location.strip():
            st.error(
                "Please provide both a job role and a hiring location."
            )
            return

        answers = {
            "role": role.strip(),
            "location": location.strip(),
            "experience": experience.strip(),
            "work_mode": work_mode,
        }

        st.session_state.current_request.update(
            answers
        )

        config = st.session_state.current_config

        try:

            with st.spinner(
                "Resuming the market research..."
            ):

                resumed_result = graph.invoke(
                    Command(resume=answers),
                    config=config,
                )

            handle_graph_result(
                resumed_result
            )

            st.rerun()

        except Exception as exc:

            st.session_state.application_error = (
                f"Unable to resume the graph: {exc}"
            )

            st.error(
                st.session_state.application_error
            )


# =========================================================
# REPORT: DEMAND AND VOLUME
# =========================================================

def render_demand_section(stats):
    """Display posting volume and recency metrics."""

    st.subheader("Demand and Volume")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total Postings",
        stats.get("total_postings", 0),
    )

    col2.metric(
        "Last 7 Days",
        stats.get("recent_7_days", 0),
    )

    col3.metric(
        "Last 30 Days",
        stats.get("recent_30_days", 0),
    )

    col4.metric(
        "Dated Postings",
        stats.get("dated_postings", 0),
    )


# =========================================================
# REPORT: EMPLOYERS
# =========================================================

def render_employer_section(stats):
    """Render the employer statistics in the new data format."""

    st.subheader("Top Hiring Employers")

    employers = stats.get("top_employers") or []

    # Current format: list of dictionaries.
    rows = []

    if isinstance(employers, list):

        for employer in employers:

            if isinstance(employer, dict):

                company = employer.get(
                    "company",
                    "Unknown",
                )

                count = employer.get(
                    "postings_count",
                    0,
                )

                share = employer.get(
                    "share_pct",
                    0,
                )

                rows.append({
                    "Employer": company,
                    "Postings": count,
                    "Share of Sample": format_percentage(share),
                })

            # Backward compatibility: tuple/list format.
            elif isinstance(employer, (list, tuple)):

                if len(employer) >= 2:

                    rows.append({
                        "Employer": employer[0],
                        "Postings": employer[1],
                        "Share of Sample": "Not available",
                    })

    # Backward compatibility: dictionary of counts.
    elif isinstance(employers, dict):

        for company, count in employers.items():

            rows.append({
                "Employer": company,
                "Postings": count,
                "Share of Sample": "Not available",
            })

    if rows:

        st.dataframe(
            rows,
            hide_index=True,
            width="stretch",
        )

    else:

        st.caption(
            "No employer information was available in the retrieved postings."
        )


# =========================================================
# REPORT: SKILLS
# =========================================================

def render_skill_section(stats):
    """Display skill frequency with correct technical names."""

    st.subheader("Most Requested Skills")

    skills = stats.get("top_skills") or []

    rows = []

    if isinstance(skills, list):

        for skill_item in skills:

            if isinstance(skill_item, dict):

                skill = skill_item.get(
                    "skill",
                    "Unknown",
                )

                count = skill_item.get(
                    "postings_count",
                    0,
                )

                share = skill_item.get(
                    "share_pct",
                    0,
                )

                rows.append({
                    "Skill": display_skill_name(skill),
                    "Postings": count,
                    "Share of Sample": format_percentage(share),
                })

            # Support older tuple/list formats.
            elif isinstance(skill_item, (list, tuple)):

                if len(skill_item) >= 2:

                    rows.append({
                        "Skill": display_skill_name(skill_item[0]),
                        "Postings": skill_item[1],
                        "Share of Sample": "Not available",
                    })

    elif isinstance(skills, dict):

        for skill, count in skills.items():

            rows.append({
                "Skill": display_skill_name(skill),
                "Postings": count,
                "Share of Sample": "Not available",
            })

    if rows:

        st.dataframe(
            rows,
            hide_index=True,
            width="stretch",
        )

        st.caption(
            "Each skill is counted at most once per posting."
        )

    else:

        st.caption(
            "No supported skill mentions were identified."
        )


# =========================================================
# REPORT: COMPENSATION
# =========================================================

def render_salary_section(stats):
    """Display salary statistics without inventing values."""

    st.subheader("Compensation Analysis")

    salary = stats.get("salary") or {}

    records = salary.get(
        "records_with_salary",
        stats.get("salary_records", 0),
    )

    disclosed = salary.get(
        "employer_disclosed_records",
        stats.get("salary_disclosure_count", 0),
    )

    predicted = salary.get(
        "predicted_records",
        0,
    )

    disclosure = salary.get(
        "disclosure_pct",
        stats.get("salary_disclosure_pct", 0),
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Salary Records",
        records,
    )

    col2.metric(
        "Disclosed Records",
        disclosed,
    )

    col3.metric(
        "Salary Disclosure",
        format_percentage(disclosure),
    )

    st.caption(
        f"Predicted salary records excluded from comparable figures: {predicted}"
    )

    if salary.get("comparable"):

        currency = salary.get(
            "currency",
            "INR",
        )

        period = salary.get(
            "period",
            "unspecified period",
        )

        median_value = salary.get("median")
        p25 = salary.get("p25")
        p75 = salary.get("p75")

        st.markdown("**Compensation distribution**")

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Median",
            f"{currency} {format_number(median_value)}",
        )

        col2.metric(
            "25th Percentile",
            f"{currency} {format_number(p25)}",
        )

        col3.metric(
            "75th Percentile",
            f"{currency} {format_number(p75)}",
        )

        st.caption(
            f"Salary period: {period}. "
            "Percentiles use disclosed salary range midpoints."
        )

    else:

        st.info(
            "Comparable salary statistics are unavailable. "
            "No salary figures have been estimated."
        )


# =========================================================
# REPORT: INSIGHTS
# =========================================================

def render_insights_section(brief):
    """Display evidence-backed insights."""

    st.subheader("Market Insights")

    insights = brief.get("insights") or []

    if not insights:

        st.info(
            "No supported market insights were generated."
        )

        return

    for index, insight in enumerate(
        insights,
        start=1,
    ):

        insight = to_dict(insight)

        with st.container(border=True):

            st.markdown(
                f"**{index}. {insight.get('finding', 'Finding')}**"
            )

            col1, col2 = st.columns(2)

            col1.caption(
                f"Confidence: {insight.get('confidence', 'Not specified')}"
            )

            col2.caption(
                f"Supporting postings: {insight.get('postings_count', 0)}"
            )

            explanation = insight.get("explanation")

            if explanation:
                st.write(explanation)


# =========================================================
# REPORT: RECOMMENDATIONS
# =========================================================

def render_recommendations_section(brief, stats):
    """Display the recruitment recommendations."""

    st.subheader("Recruitment Recommendations")

    recommendations = get_recommendations(brief)

    suggested_title = recommendations.get(
        "suggested_title",
        "Not available",
    )

    st.markdown(
        f"**Suggested Title:** {suggested_title}"
    )

    skills = stats.get("top_skills") or []

    if skills:

        measured_skills = []

        for item in skills[:5]:

            if isinstance(item, dict):
                skill = item.get("skill")
            elif isinstance(item, (tuple, list)) and item:
                skill = item[0]
            else:
                skill = None

            if skill:
                measured_skills.append(
                    display_skill_name(skill)
                )

        st.markdown(
            "**Most Frequently Identified Skills:** "
            + ", ".join(measured_skills)
        )

    else:

        st.write(
            "**Most Frequently Identified Skills:** "
            "Insufficient evidence."
        )

    salary = stats.get("salary") or {}

    if salary.get("comparable"):

        currency = salary.get(
            "currency",
            "INR",
        )

        period = salary.get(
            "period",
            "unspecified period",
        )

        st.markdown(
            f"**Indicative Salary Band:** "
            f"{currency} {format_number(salary.get('p25'))} – "
            f"{format_number(salary.get('p75'))} per {period}"
        )

    else:

        st.info(
            "A comparable salary recommendation cannot be "
            "supported by the available data."
        )


# =========================================================
# REPORT: HIRING OUTLOOK
# =========================================================

def render_outlook_section(brief, stats=None):
    """Display the selected hiring outlook and explanation."""

    st.subheader("Hiring Outlook")

    stats = stats or {}
    try:
        total_postings = int(stats.get("total_postings") or 0)
    except (TypeError, ValueError):
        total_postings = 0

    if total_postings == 0:
        outlook = "Insufficient Data"
        reason = (
            "No job postings were retrieved for this search. "
            "A hiring outlook cannot be determined from an empty sample."
        )
    else:
        outlook = (
            brief.get("hiring_outlook")
            or brief.get("outlook")
            or "Not available"
        )
        reason = (
            brief.get("hiring_outlook_reason")
            or brief.get("reason")
            or "No explanation provided."
        )

        # Avoid repeating the candidate-supply limitation.
        reason = re.sub(
            r"(?i)\\s*candidate supply (?:was not|is not) "
            r"(?:directly )?measured\\.?\\s*",
            " ",
            str(reason),
        ).strip()

    st.markdown(
        f"### {outlook}"
    )

    st.write(reason)

    st.caption(
        "Job-posting activity measures advertised demand. "
        "It does not directly measure candidate availability, "
        "applicant competition or time-to-fill."
    )


# =========================================================
# REPORT: RUN NOTES
# =========================================================

def render_run_notes(brief):
    """Display assumptions and execution notes."""

    with st.expander(
        "Run Notes and Assumptions",
        expanded=False,
    ):

        notes = brief.get("run_notes") or []

        if notes:

            for note in notes:
                st.write(f"- {note}")

        else:

            st.write("No run notes available.")


# =========================================================
# REPORT: SOURCE POSTINGS
# =========================================================

def render_source_postings(result):
    """Display retrieved job postings and their source links."""

    postings = result.get("postings") or []

    if not postings:
        return

    with st.expander(
        f"View Retrieved Job Postings ({len(postings)})",
        expanded=False,
    ):

        rows = []

        for job in postings:

            if not isinstance(job, dict):
                continue

            company = job.get("company") or ""

            if isinstance(company, dict):
                company = company.get("display_name") or ""

            location = job.get("location") or ""

            if isinstance(location, dict):
                location = location.get("display_name") or ""

            rows.append({
                "Title": job.get("title", ""),
                "Company": company,
                "Location": location,
                "Posted": job.get("created", ""),
                "Salary Min": job.get("salary_min"),
                "Salary Max": job.get("salary_max"),
                "Source URL": job.get("url", ""),
            })

        if rows:

            st.dataframe(
                rows,
                hide_index=True,
                width="stretch",
                column_config={
                    "Source URL": st.column_config.LinkColumn(
                        "Source URL",
                        display_text="Open posting",
                    ),
                },
            )


# =========================================================
# FINAL REPORT RENDERER
# =========================================================

def render_final_report(result):
    """Render the completed market report."""

    brief = to_dict(
        result.get("final_brief")
    )

    stats = get_market_statistics(result)

    if not brief:

        st.warning(
            "The graph did not produce a final market brief."
        )

        errors = result.get("errors") or []

        for error in errors:
            st.error(str(error))

        for note in result.get("run_notes") or []:
            st.write(f"- {note}")

        return

    st.success(
        "Market analysis completed successfully."
    )

    elapsed = st.session_state.execution_seconds

    if elapsed is not None:

        st.caption(
            f"Total execution time: {elapsed:.2f} seconds"
        )

    st.divider()

    # Summary
    st.subheader("Market Summary")

    st.write(
        brief.get(
            "summary",
            "No summary available.",
        )
    )

    request_data = (
        st.session_state.current_request or {}
    )

    st.caption(
        f"Role: {request_data.get('role', '')} "
        f"| Location: {request_data.get('location', '')}"
    )

    st.divider()

    render_demand_section(stats)

    st.divider()

    render_employer_section(stats)

    st.divider()

    render_skill_section(stats)

    st.divider()

    render_salary_section(stats)

    st.divider()

    render_insights_section(brief)

    st.divider()

    render_recommendations_section(
        brief,
        stats,
    )

    st.divider()

    render_outlook_section(brief, stats)

    st.divider()

    render_run_notes(brief)

    render_source_postings(result)

    # Download options.
    st.divider()

    st.subheader("Export Market Brief")

    export_json = dict(brief)

    if "market_statistics" not in export_json:
        export_json["market_statistics"] = stats

    request_data = (
        st.session_state.current_request or {}
    )

    export_json["request"] = {
        "role": request_data.get("role"),
        "location": request_data.get("location"),
        "experience": request_data.get("experience"),
        "work_mode": request_data.get("work_mode"),
        "currency": request_data.get("currency"),
    }

    markdown = (
        result.get("markdown_report")
        or generate_markdown(
            brief,
            stats,
        )
    )

    col1, col2 = st.columns(2)

    with col1:

        st.download_button(
            label="Download JSON",
            data=json.dumps(
                export_json,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            file_name="talent_market_brief.json",
            mime="application/json",
            width="stretch",
        )

    with col2:

        st.download_button(
            label="Download Markdown",
            data=markdown,
            file_name="talent_market_brief.md",
            mime="text/markdown",
            width="stretch",
        )

    saved_files = st.session_state.get(
        "saved_files"
    )

    if saved_files:

        st.caption(
            "Sample files saved in the project's samples folder."
        )

    errors = result.get("errors") or []

    if errors:

        with st.expander(
            "Execution warnings",
            expanded=False,
        ):

            for error in errors:
                st.warning(str(error))


# =========================================================
# START NEW REQUEST
# =========================================================

def start_research(
    role,
    location,
    experience,
    work_mode,
    currency,
    date_range,
    max_days_old,
):
    """Start a new LangGraph research request."""

    request_data = {
        "role": role.strip(),
        "location": location.strip(),
        "experience": experience.strip(),
        "work_mode": work_mode,
        "currency": currency,
        "date_range": date_range,
    }

    initial_state = create_initial_state(
        role=role,
        location=location,
        experience=experience,
        work_mode=work_mode,
        currency=currency,
        date_range=date_range,
        max_days_old=max_days_old,
    )

    thread_id = (
        f"market-scout-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        f"-{os.urandom(3).hex()}"
    )

    config = {
        "configurable": {
            "thread_id": thread_id,
        }
    }

    st.session_state.current_request = request_data
    st.session_state.current_config = config
    st.session_state.start_time = time.perf_counter()

    st.session_state.execution_seconds = None
    st.session_state.sample_saved = False
    st.session_state.saved_files = None

    st.session_state.final_result = None
    st.session_state.graph_result = None
    st.session_state.interrupt_payload = None
    st.session_state.is_paused = False
    st.session_state.application_error = None

    with st.spinner(
        "Researching the talent market..."
    ):

        result = graph.invoke(
            initial_state,
            config=config,
        )

    handle_graph_result(result)


# =========================================================
# RESET APPLICATION STATE
# =========================================================

def reset_application():
    """Clear the current request and report."""

    for key, value in DEFAULT_SESSION_VALUES.items():
        st.session_state[key] = value

    st.session_state.saved_files = None

    st.rerun()


# =========================================================
# MAIN APPLICATION HEADER
# =========================================================

st.markdown(
    '<div class="main-title">Talent Market Scout</div>',
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="subtitle">'
    'Evidence-backed talent market research'
    '</div>',
    unsafe_allow_html=True,
)


# =========================================================
# SIDEBAR
# =========================================================

with st.sidebar:

    st.title("Talent Market Scout")

    st.write(
        "Generate evidence-backed recruitment market briefs "
        "using real job postings."
    )

    st.divider()

    st.markdown("**Data Source**")
    st.write("Adzuna Jobs API")

    st.markdown("**Agent Framework**")
    st.write("LangGraph + LangChain")

    st.markdown("**Language Model**")
    st.write(
        os.getenv(
            "GEMINI_MODEL",
            "gemini-3.5-flash-lite",
        )
    )

    st.divider()

    if st.button(
        "New Research Request",
        width="stretch",
    ):
        reset_application()


# =========================================================
# HIRING REQUEST FORM
# =========================================================

st.subheader("Hiring Request")

with st.form("hiring_request_form"):

    col1, col2 = st.columns(2)

    with col1:

        role = st.text_input(
            "Job Role *",
            placeholder="Example: Data Analyst",
            key="request_role",
        )

        location = st.text_input(
            "Hiring Location *",
            placeholder="Example: Hyderabad",
            key="request_location",
        )

        experience = st.text_input(
            "Experience Level",
            placeholder="Example: 1-2 years or Fresher",
            key="request_experience",
        )

    with col2:

        work_mode = st.selectbox(
            "Work Mode",
            options=[
                "Any",
                "Remote",
                "Onsite",
                "Hybrid",
            ],
        )

        currency = st.selectbox(
            "Currency",
            options=[
                "INR",
                "USD",
                "GBP",
                "EUR",
                "AUD",
                "CAD",
            ],
            index=0,
        )

        date_range_options = {
            "Last 7 days": 7,
            "Last 15 days": 15,
            "Last 30 days": 30,
            "Last 60 days": 60,
            "Last 90 days": 90,
        }

        date_range = st.selectbox(
            "Search Date Range",
            options=list(date_range_options.keys()),
            index=2,
            help="Choose how recently job postings must have been published.",
        )
        max_days_old = date_range_options[date_range]

    submitted = st.form_submit_button(
        "Start Market Research",
        type="primary",
        width="stretch",
    )


# =========================================================
# HANDLE NEW REQUEST SUBMISSION
# =========================================================

if submitted:

    if not role.strip():

        st.error("Please enter a job role.")

    elif not location.strip():

        st.error("Please enter a hiring location.")

    else:

        try:

            start_research(
                role=role,
                location=location,
                experience=experience,
                work_mode=work_mode,
                currency=currency,
                date_range=date_range,
                max_days_old=max_days_old,
            )

            st.rerun()

        except Exception as exc:

            st.session_state.application_error = (
                f"Market research failed: {_error_text(exc)}"
                if "_error_text" in globals()
                else f"Market research failed: {exc}"
            )


# =========================================================
# DISPLAY APPLICATION ERROR
# =========================================================

if st.session_state.application_error:

    st.error(
        st.session_state.application_error
    )


# =========================================================
# DISPLAY CLARIFICATION FORM
# =========================================================

if st.session_state.is_paused:

    render_clarification_form()


# =========================================================
# DISPLAY COMPLETED MARKET REPORT
# =========================================================

if st.session_state.final_result:

    render_final_report(
        st.session_state.final_result
    )


# =========================================================
# FOOTER
# =========================================================

st.divider()

st.caption(
    "Talent Market Scout | Market insights are based on "
    "the retrieved job-posting sample. Compensation and "
    "candidate-supply conclusions are limited by available data."
)
