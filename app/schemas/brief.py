
from typing import Literal, Optional

from pydantic import BaseModel, Field, ConfigDict


ConfidenceLevel = Literal["High", "Medium", "Low"]

HiringOutlook = Literal[
    "Favourable",
    "Competitive",
    "Hard to fill",
]


class Insight(BaseModel):
    """One evidence-backed market finding."""

    model_config = ConfigDict(extra="forbid")

    finding: str = Field(
        ...,
        min_length=5,
        description="A concise finding about the observed job market.",
    )

    confidence: ConfidenceLevel = Field(
        ...,
        description="Evidence strength: High, Medium, or Low.",
    )

    postings_count: int = Field(
        ...,
        ge=0,
        description=(
            "Number of unique postings supporting this finding. "
            "Must not exceed the total postings analysed."
        ),
    )

    explanation: str = Field(
        ...,
        min_length=5,
        description="Explain the evidence behind the finding.",
    )


class Recommendation(BaseModel):
    """Suggested recruitment title, compensation and skills."""

    model_config = ConfigDict(extra="forbid")

    suggested_title: str = Field(
        ...,
        min_length=2,
        description="A clear suggested job title.",
    )

    salary_min: Optional[float] = Field(
        default=None,
        ge=0,
        description="Lower end of the evidence-based salary band.",
    )

    salary_max: Optional[float] = Field(
        default=None,
        ge=0,
        description="Upper end of the evidence-based salary band.",
    )

    currency: str = Field(
        default="INR",
        description="Currency used for compensation values.",
    )

    salary_period: Optional[str] = Field(
        default=None,
        description="Salary period, such as year or month.",
    )

    top_skills: list[str] = Field(
        default_factory=list,
        description=(
            "Most frequently identified skills in the retrieved postings. "
            "Do not include skills without posting evidence."
        ),
    )


class MarketBrief(BaseModel):
    """Final structured Talent Market Scout brief."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(
        ...,
        min_length=30,
        description=(
            "A concise two-to-three sentence summary of the role "
            "and location market."
        ),
    )

    insights: list[Insight] = Field(
        default_factory=list,
        description="Evidence-backed findings with confidence and counts.",
    )

    recommendations: Recommendation = Field(
        ...,
        description="Suggested job title, salary band and top skills.",
    )

    hiring_outlook: HiringOutlook = Field(
        ...,
        description=(
            "Choose exactly one: Favourable, Competitive, or Hard to fill."
        ),
    )

    hiring_outlook_reason: str = Field(
        ...,
        min_length=10,
        description=(
            "One-line explanation of the hiring outlook, including "
            "important limitations in the available evidence."
        ),
    )

    run_notes: list[str] = Field(
        default_factory=list,
        description=(
            "Questions asked, answers received, postings analysed "
            "and assumptions made."
        ),
    )
