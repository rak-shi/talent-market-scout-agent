
# =========================================================
# TALENT MARKET SCOUT - MARKDOWN REPORT GENERATOR

import re
# =========================================================


# Standard display names for technical skills.
SKILL_DISPLAY_NAMES = {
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
    "apis": "APIs",
    "html": "HTML",
    "css": "CSS",
    "aws lambda": "AWS Lambda",
    "machine learning": "Machine Learning",
    "deep learning": "Deep Learning",
    "data visualization": "Data Visualization",
    "snowflake": "Snowflake",
    "tableau": "Tableau",
    "looker": "Looker",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "spark": "Apache Spark",
    "hadoop": "Hadoop",
    "powerpoint": "PowerPoint",
    "github": "GitHub",
    "git": "Git",
    "r": "R",
}


# =========================================================
# HELPER FUNCTIONS
# =========================================================

def _as_dict(value):
    """Convert supported objects into dictionaries."""

    if isinstance(value, dict):
        return value

    if hasattr(value, "model_dump"):
        return value.model_dump()

    return {}


def _number(value):
    """Format numbers safely."""

    if value is None:
        return "Not available"

    try:
        return (
            f"{float(value):,.2f}"
            .rstrip("0")
            .rstrip(".")
        )
    except (TypeError, ValueError):
        return str(value)


def _percentage(value):
    """Format percentages safely."""

    if value is None:
        return "Not available"

    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return "Not available"


def _display_skill(skill):
    """
    Format technical skill names correctly.

    Examples:
        sql       -> SQL
        aws       -> AWS
        postgresql -> PostgreSQL
        power bi  -> Power BI
    """

    normalized = str(skill or "").strip().casefold()

    if not normalized:
        return "Unknown"

    return SKILL_DISPLAY_NAMES.get(
        normalized,
        normalized.title(),
    )


def _table(headers, rows):
    """Generate a Markdown table."""

    if not rows:
        return "No data available."

    lines = [
        "| " + " | ".join(str(header) for header in headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]

    for row in rows:
        formatted_row = [
            str(value).replace("|", "\\|").replace("\n", " ")
            for value in row
        ]

        lines.append(
            "| " + " | ".join(formatted_row) + " |"
        )

    return "\n".join(lines)


def _get_recommendations(brief):
    """Read recommendation data safely."""

    recommendations = brief.get("recommendations", {})

    if isinstance(recommendations, list):
        recommendations = (
            recommendations[0]
            if recommendations
            else {}
        )

    return _as_dict(recommendations)


# =========================================================
# MAIN REPORT GENERATOR
# =========================================================

def generate_markdown(brief, analysis):
    """
    Generate a client-ready Talent Market Scout Markdown report.

    Quantitative market statistics come from Python analysis.
    The structured brief provides the narrative and outlook.
    """

    brief = _as_dict(brief)
    analysis = _as_dict(analysis)

    total = int(
        analysis.get("total_postings") or 0
    )

    lines = []

    # =====================================================
    # 1. REPORT TITLE
    # =====================================================

    lines.append("# Talent Market Scout Report")
    lines.append("")

    # =====================================================
    # 2. MARKET SUMMARY
    # =====================================================

    lines.append("## Market Summary")
    lines.append("")

    summary = brief.get("summary")

    if summary:
        lines.append(summary)
    else:
        lines.append(
            "A market summary could not be generated "
            "from the available evidence."
        )

    lines.append("")

    # =====================================================
    # 3. DEMAND AND VOLUME
    # =====================================================

    lines.append("## Demand and Volume")
    lines.append("")

    lines.append(
        f"**Retrieved Postings Analysed:** {total}"
    )
    lines.append(
        "This is the number of unique postings retrieved and analysed, "
        "not necessarily Adzuna's total matching-job count."
    )
    lines.append("")

    lines.append(
        f"**Last 7 Days:** "
        f"{analysis.get('recent_7_days', 0)}"
    )
    lines.append("")

    lines.append(
        f"**Last 30 Days:** "
        f"{analysis.get('recent_30_days', 0)}"
    )
    lines.append("")

    lines.append(
        f"**Postings with a usable creation date:** "
        f"{analysis.get('dated_postings', 0)}"
    )
    lines.append("")

    # =====================================================
    # 4. TOP HIRING EMPLOYERS
    # =====================================================

    lines.append("## Top Hiring Employers")
    lines.append("")

    employers = analysis.get("top_employers") or []

    if employers:

        employer_rows = []

        for item in employers:

            company = item.get("company") or "Unknown"

            count = item.get(
                "postings_count",
                0,
            )

            share = item.get(
                "share_pct",
                0,
            )

            employer_rows.append([
                company,
                count,
                _percentage(share),
            ])

        lines.append(
            _table(
                [
                    "Employer",
                    "Postings",
                    "Share of Sample",
                ],
                employer_rows,
            )
        )

    else:

        lines.append(
            "Employer information was not available "
            "in the retrieved postings."
        )

    lines.append("")

    # =====================================================
    # 5. MOST REQUESTED SKILLS
    # =====================================================

    lines.append("## Most Requested Skills")
    lines.append("")

    skills = analysis.get("top_skills") or []

    if skills:

        skill_rows = []

        for item in skills:

            skill_name = _display_skill(
                item.get("skill")
            )

            count = item.get(
                "postings_count",
                0,
            )

            share = item.get(
                "share_pct",
                0,
            )

            skill_rows.append([
                skill_name,
                count,
                _percentage(share),
            ])

        lines.append(
            _table(
                [
                    "Skill",
                    "Postings Mentioning Skill",
                    "Share of Sample",
                ],
                skill_rows,
            )
        )

        lines.append("")

        lines.append(
            "Each skill is counted no more than once "
            "within an individual posting. Equivalent "
            "spellings are grouped where supported by "
            "the skill extraction rules."
        )

    else:

        lines.append(
            "No supported skill mentions were identified "
            "in the retrieved job descriptions."
        )

    lines.append("")

    # =====================================================
    # 6. COMPENSATION ANALYSIS
    # =====================================================

    lines.append("## Compensation Analysis")
    lines.append("")

    salary = analysis.get("salary") or {}

    salary_records = salary.get(
        "records_with_salary",
        analysis.get("salary_records", 0),
    )

    disclosed_records = salary.get(
        "employer_disclosed_records",
        analysis.get("salary_disclosure_count", 0),
    )

    predicted_records = salary.get(
        "predicted_records",
        0,
    )

    disclosure_pct = salary.get(
        "disclosure_pct",
        analysis.get("salary_disclosure_pct", 0),
    )

    lines.append(
        f"**Salary Records Found:** {salary_records}"
    )
    lines.append("")

    lines.append(
        f"**Employer-Disclosed Salary Records:** "
        f"{disclosed_records}"
    )
    lines.append("")

    lines.append(
        f"**Salary Disclosure:** "
        f"{_percentage(disclosure_pct)}"
    )
    lines.append("")

    lines.append(
        f"**Predicted Salary Records:** {predicted_records}"
    )
    lines.append("")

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

        lines.append(
            f"**Median:** {currency} "
            f"{_number(median_value)} per {period}"
        )
        lines.append("")

        lines.append(
            f"**Middle 50% (P25–P75):** "
            f"{currency} {_number(p25)} – "
            f"{_number(p75)} per {period}"
        )
        lines.append("")

    else:

        lines.append(
            "Comparable salary statistics are unavailable. "
            "No salary figures have been estimated."
        )
        lines.append("")

    lines.append(
        "Salary percentiles, when available, are calculated "
        "from disclosed salary range midpoints. Predicted "
        "salary records are excluded from comparable statistics."
    )

    lines.append("")

    # =====================================================
    # 7. MARKET INSIGHTS
    # =====================================================

    lines.append("## Market Insights")
    lines.append("")

    insights = brief.get("insights") or []

    if insights:

        for index, insight in enumerate(
            insights,
            start=1,
        ):

            insight = _as_dict(insight)

            finding = insight.get(
                "finding",
                "No finding provided.",
            )

            confidence = insight.get(
                "confidence",
                "Not specified",
            )

            count = insight.get(
                "postings_count",
                0,
            )

            explanation = insight.get(
                "explanation",
                "",
            )

            lines.append(
                f"{index}. **{finding}**"
            )

            lines.append(
                f"   - Confidence: {confidence}"
            )

            lines.append(
                f"   - Supporting postings: {count}"
            )

            if explanation:
                lines.append(
                    f"   - Evidence: {explanation}"
                )

            lines.append("")

    else:

        lines.append(
            "No market insights were generated."
        )

        lines.append("")

    # =====================================================
    # 8. RECRUITMENT RECOMMENDATIONS
    # =====================================================

    lines.append("## Recruitment Recommendations")
    lines.append("")

    recommendations = _get_recommendations(brief)

    suggested_title = recommendations.get(
        "suggested_title"
    )

    if suggested_title:

        lines.append(
            f"**Suggested Title:** {suggested_title}"
        )

        lines.append("")

    # Use Python-calculated skill frequencies.
    if skills:

        measured_skills = [
            _display_skill(item.get("skill"))
            for item in skills[:5]
        ]

        lines.append(
            "**Most Frequently Identified Skills:** "
            + ", ".join(measured_skills)
        )

        lines.append("")

    else:

        lines.append(
            "**Most Frequently Identified Skills:** "
            "Insufficient evidence."
        )

        lines.append("")

    # Only show comparable salary figures.
    if salary.get("comparable"):

        currency = salary.get(
            "currency",
            "INR",
        )

        period = salary.get(
            "period",
            "unspecified period",
        )

        lines.append(
            f"**Indicative Salary Band:** "
            f"{currency} {_number(salary.get('p25'))} – "
            f"{_number(salary.get('p75'))} per {period}"
        )

        lines.append("")

    else:

        lines.append(
            "A comparable salary recommendation cannot "
            "be supported by the available data."
        )

        lines.append("")

    # =====================================================
    # 9. HIRING OUTLOOK
    # =====================================================

    lines.append("## Hiring Outlook")
    lines.append("")

    if total == 0:
        # Never infer a market outlook from an empty posting sample.
        outlook = "Insufficient Data"
        outlook_reason = (
            "No job postings were retrieved for this search. "
            "A hiring outlook cannot be determined from an empty sample."
        )
    else:
        outlook = (
            brief.get("hiring_outlook")
            or brief.get("outlook")
            or "Not available"
        )

        outlook_reason = (
            brief.get("hiring_outlook_reason")
            or brief.get("reason")
            or "No explanation provided."
        )

        # Remove a repeated candidate-supply disclaimer from model text.
        outlook_reason = re.sub(
            r"(?i)\\s*candidate supply (?:was not|is not) "
            r"(?:directly )?measured\\.?\\s*",
            " ",
            str(outlook_reason),
        ).strip()

    lines.append(
        f"**{outlook}**"
    )

    lines.append("")

    lines.append(
        outlook_reason
    )

    lines.append("")

    if total > 0:
        lines.append(
            "Interpretation limitation: job-posting activity "
            "measures advertised demand, not the size or availability "
            "of the candidate supply."
        )
        lines.append("")

    # =====================================================
    # 10. RUN NOTES
    # =====================================================

    lines.append("## Run Notes")
    lines.append("")

    run_notes = brief.get("run_notes") or []

    if run_notes:

        for note in run_notes:
            lines.append(f"- {note}")

    else:

        lines.append(
            "No additional run notes are available."
        )

    lines.append("")

    # =====================================================
    # 11. METHODOLOGY AND LIMITATIONS
    # =====================================================

    lines.append("---")
    lines.append("")

    lines.append(
        "*This report describes the retrieved job-posting "
        "sample and should not be interpreted as a complete "
        "census of the local labour market.*"
    )

    return "\n".join(lines)
