"""Typed state schema for the LangGraph StateGraph."""

from typing import TypedDict, Annotated, Sequence
from operator import add


class GraphState(TypedDict):
    """
    State that flows through the entire graph.
    
    Fields are updated by nodes and persist across the graph execution.
    Some fields use Annotated[..., add] to append rather than replace.
    """
    
    # ========================================================================
    # Input & Clarification
    # ========================================================================
    
    raw_request: str
    """The original hiring request from the user (e.g., 'Data Analyst, Bangalore')."""
    
    parsed_request: dict
    """
    Parsed hiring request with structured fields:
    - role: str (job title)
    - location: str (city/region)
    - country: str (ISO country code for Adzuna API, e.g., 'in', 'us')
    - seniority: str | None (junior/mid/senior)
    - remote: bool | None
    - currency: str (target currency for salary normalization)
    """
    
    needs_clarification: bool
    """True if the request is ambiguous and requires user input."""
    
    questions: list[str]
    """List of clarifying questions to ask the user (max 3)."""
    
    answers: dict[str, str]
    """User's answers to clarifying questions, keyed by question text."""
    
    llm_calls: Annotated[int, add]
    """Running count of LLM API calls made during this run."""
    
    # ========================================================================
    # Search Planning
    # ========================================================================
    
    search_plan: dict
    """
    LLM-generated search plan containing:
    - queries: list[dict] with 'what' (job title) and 'where' (location)
    - max_pages: int (how many pages to fetch per query)
    - reasoning: str (why these queries were chosen)
    """
    
    role_profile: dict
    """
    Role-specific classification patterns:
    - core_title_patterns: list[str] (titles that mean the same job)
    - exclude_title_terms: list[str] (terms that signal different function)
    - role_definition: str (one-line definition for LLM)
    """
    
    thin_data: bool
    """True if insufficient postings after broadening (stop retrying)."""
    
    # ========================================================================
    # Fetching & Retry Logic
    # ========================================================================
    
    postings: list[dict]
    """
    Raw job postings from Adzuna API, deduplicated.
    Each posting contains: id, title, company, location, salary_min, salary_max, etc.
    """
    
    retry_count: int
    """Number of times we've broadened the search due to insufficient results."""
    
    fetch_notes: Annotated[list[str], add]
    """
    Log of fetch attempts and issues (rate limits, errors, broadening actions).
    Uses add operator to append notes across nodes.
    """
    
    # ========================================================================
    # Analysis Results
    # ========================================================================
    
    posting_facts: Annotated[list[dict], add]
    """
    Per-posting LLM extraction results (is_relevant, skills, seniority, etc.).
    Uses add operator to append facts from multiple batches.
    """
    
    analysis: dict
    """
    Computed analysis (from merge node):
    - n_relevant: int (number of relevant postings)
    - n_analysed: int (total postings analyzed)
    - n_failed: int (postings that failed analysis)
    - salary_stats: dict (median, P25, P75, disclosure_share, currency)
    - skill_counts: list[dict] (top skills with counts and shares)
    - demand_stats: dict (n_postings, recency shares, top employers)
    """
    
    # ========================================================================
    # Final Output
    # ========================================================================
    
    brief: dict
    """
    Final market brief as structured JSON (matches Brief Pydantic model):
    - summary: str
    - insights: list[dict] (each with text, confidence, n_postings)
    - recommendations: dict (titles, salary_band, top_skills)
    - hiring_outlook: dict (verdict: Favourable/Competitive/Hard to fill, reason)
    - run_notes: dict (questions_asked, answers_given, postings_analyzed, assumptions)
    """
    
    brief: dict
    """
    Final market brief as structured JSON (matches Brief Pydantic model):
    - summary: str
    - insights: list[dict] (each with statement, confidence, n_postings, evidence)
    - recommendations: dict (job_title, salary_band, top_skills)
    - hiring_outlook: dict (verdict: Favourable/Competitive/Hard to fill, one_line_reason)
    - run_notes: dict (questions_asked, answers_given, postings_analyzed, assumptions)
    """
    
    run_notes: Annotated[list[str], add]
    """
    Accumulator for all run metadata: clarifications, assumptions, warnings.
    Uses add operator to append across nodes.
    """
