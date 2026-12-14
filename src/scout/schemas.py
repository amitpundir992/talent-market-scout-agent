"""Pydantic models for structured LLM outputs and final brief."""

from typing import Literal
from pydantic import BaseModel, Field


# ============================================================================
# Intake & Clarification
# ============================================================================

class ParsedRequest(BaseModel):
    """Structured hiring request extracted from user input."""
    
    role: str = Field(description="Job title or role (e.g., 'Data Analyst')")
    location: str = Field(description="City or region (e.g., 'Bangalore', 'Texas')")
    country: str = Field(
        description="ISO country code for Adzuna API (e.g., 'in' for India, 'us' for USA)"
    )
    seniority: str | None = Field(
        default=None, description="Seniority level: junior, mid, senior, or None"
    )
    remote: bool | None = Field(
        default=None, description="Whether remote work is required"
    )
    currency: str = Field(
        default="USD", description="Target currency for salary normalization"
    )


class ClarifyDecision(BaseModel):
    """Decision on whether clarification is needed and what questions to ask."""
    
    is_clear: bool = Field(
        description="True if the request is clear enough to proceed; False if ambiguous"
    )
    questions: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="Up to 3 clarifying questions to ask the user"
    )
    reasoning: str = Field(
        description="Brief explanation of why clarification is or isn't needed"
    )


# ============================================================================
# Search Planning
# ============================================================================

class SearchQuery(BaseModel):
    """A single search query for the Adzuna API."""
    
    what: str = Field(description="Job title or keywords (e.g., 'data analyst')")
    where: str = Field(description="Location string (e.g., 'bangalore', 'austin')")


class SearchPlan(BaseModel):
    """Plan for fetching job postings from Adzuna."""
    
    queries: list[SearchQuery] = Field(
        description="List of search queries to execute (title variants, location variants)"
    )
    max_pages: int = Field(
        default=2, ge=1, le=5, description="Maximum pages to fetch per query"
    )
    max_days_old: int = Field(
        default=30, ge=1, le=90, description="Maximum age of postings in days (default: 30)"
    )
    reasoning: str = Field(
        description="Explanation of why these queries and pages were chosen"
    )


class RoleProfile(BaseModel):
    """Role-specific patterns for deterministic title classification."""
    
    core_title_patterns: list[str] = Field(
        description="List of strings that mean the same job (e.g., for 'Data Analyst': ['data analyst', 'bi analyst', 'business intelligence analyst']). Used for substring match on lowercased normalized title."
    )
    exclude_title_terms: list[str] = Field(
        description="Terms that signal a DIFFERENT function (e.g., for 'Data Analyst': ['engineer', 'scientist', 'clinical', 'gis']). Checked before core patterns."
    )
    role_definition: str = Field(
        max_length=200,
        description="One-line definition of this role for LLM classification of borderline cases"
    )


# ============================================================================
# Analysis
# ============================================================================

class PostingFacts(BaseModel):
    """Extracted facts from a single job posting (via LLM)."""
    
    posting_id: str = Field(description="Unique identifier from the posting")
    is_relevant: bool | None = Field(
        description="Whether the posting matches the requested role and seniority. "
        "None if the model omitted this posting."
    )
    relevance_reason: str | None = Field(
        default=None,
        description="Brief reason for relevance decision (required for both True and False)"
    )
    evidence_quality: Literal["title_and_description", "title_only"] | None = Field(
        default=None,
        description="Whether decision was based on title+description or title only (truncated/generic description)"
    )
    relevance_source: Literal["rule_core", "rule_exclude", "llm"] | None = Field(
        default=None,
        description="How relevance was determined: core title rule, exclude rule, or LLM"
    )
    relevance_tier: Literal["core", "adjacent"] | None = Field(
        default=None,
        description="Core data analyst titles or adjacent roles (LLM-accepted)"
    )
    normalized_title: str = Field(
        description="Standardized job title (e.g., 'Data Analyst' even if posted as 'Data Ninja')"
    )
    seniority: Literal["junior", "mid", "senior", "unknown"] = Field(
        description="Inferred seniority level"
    )
    skills: list[str] = Field(
        max_length=12,
        description="List of technical skills mentioned (max 12, extracted from text as-is)"
    )


class BatchFacts(BaseModel):
    """Batch of extracted facts from multiple job postings."""
    
    facts: list[PostingFacts] = Field(
        description="List of extracted facts, one per posting"
    )


class SalaryStats(BaseModel):
    """Computed salary statistics (deterministic, not LLM-generated)."""
    
    currency: str = Field(description="Currency used for normalization (e.g., 'USD', 'INR')")
    period: str = Field(default="annual", description="Salary period (hourly, monthly, annual)")
    median: float | None = Field(description="Median annual salary (None if n_disclosed < 10)")
    p25: float | None = Field(description="25th percentile annual salary (None if n_disclosed < 10)")
    p75: float | None = Field(description="75th percentile annual salary (None if n_disclosed < 10)")
    min_seen: float | None = Field(default=None, description="Minimum disclosed salary")
    max_seen: float | None = Field(default=None, description="Maximum disclosed salary")
    disclosure_share: float = Field(
        description="Fraction of postings that disclosed salary (0.0 to 1.0)"
    )
    n_disclosed: int = Field(description="Number of postings with disclosed salary data")
    n_total: int = Field(description="Total number of postings analyzed")
    n_outliers_dropped: int = Field(default=0, description="Number of outliers removed via IQR")
    pay_confidence: Literal["High", "Medium", "Low"] | None = Field(
        default=None, description="Confidence level in salary statistics based on sample size"
    )


class DemandStats(BaseModel):
    """Computed demand/posting activity statistics."""
    
    n_postings: int = Field(description="Total number of postings")
    share_last_7d: float = Field(
        description="Fraction of postings created in last 7 days (0.0 to 1.0)"
    )
    share_last_30d: float = Field(
        description="Fraction of postings created in last 30 days (0.0 to 1.0)"
    )
    top_employers: list[tuple[str, int]] = Field(
        default_factory=list,
        description="Top 10 employers by posting count: [(company_name, count), ...]"
    )


class SkillCount(BaseModel):
    """A skill with its count and share."""
    
    skill: str = Field(description="Canonicalized skill name")
    count: int = Field(description="Number of postings mentioning this skill")
    share_of_relevant: float = Field(description="Fraction of all relevant postings (0.0 to 1.0)")
    share_of_postings_with_skills: float | None = Field(
        default=None, description="Fraction of relevant postings with ≥1 skill (0.0 to 1.0)"
    )


class Insight(BaseModel):
    """A single market insight with confidence level."""
    
    statement: str = Field(description="The insight narrative")
    confidence: Literal["High", "Medium", "Low"] = Field(
        description="Confidence level based on sample size and data quality"
    )
    n_postings: int = Field(
        description="Number of postings this insight is based on"
    )
    evidence: str = Field(
        description="Brief explanation of what this is based on"
    )


class Recommendations(BaseModel):
    """Hiring recommendations based on market data."""
    
    job_title: str = Field(
        description="Most common job title to use in hiring (single title)"
    )
    salary_band: str = Field(
        description="Recommended salary range or data limitation note"
    )
    top_skills: list[str] = Field(
        max_length=10, description="Top 10 skills to look for or mention"
    )


class HiringOutlook(BaseModel):
    """Overall hiring outlook assessment."""
    
    verdict: Literal["Favourable", "Competitive", "Hard to fill", "Insufficient data"] = Field(
        description="Market difficulty assessment"
    )
    one_line_reason: str = Field(
        max_length=200, description="One-line explanation for the verdict"
    )


class RunNotes(BaseModel):
    """Metadata about the agent run."""
    
    questions_asked: list[str] = Field(
        default_factory=list, description="Clarifying questions asked"
    )
    answers_given: dict[str, str] = Field(
        default_factory=dict, description="User's answers to questions"
    )
    postings_analyzed: int = Field(description="Total number of postings analyzed")
    assumptions: list[str] = Field(
        default_factory=list,
        description="Assumptions made (thin data, missing salaries, etc.)"
    )
    fetch_issues: list[str] = Field(
        default_factory=list,
        description="Any API errors, rate limits, or retry attempts"
    )


# ============================================================================
# Final Brief
# ============================================================================

class Brief(BaseModel):
    """Complete market brief output."""
    
    summary: str = Field(
        description="High-level summary of the market for this role and location"
    )
    insights: list[Insight] = Field(
        description="Key market insights with confidence levels"
    )
    recommendations: Recommendations = Field(
        description="Actionable hiring recommendations"
    )
    hiring_outlook: HiringOutlook = Field(
        description="Overall difficulty assessment"
    )
    run_notes: RunNotes = Field(
        description="Run metadata: questions, assumptions, data quality"
    )
