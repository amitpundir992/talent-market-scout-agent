"""Analysis module for deterministic market data processing.

This module provides pure functions for analyzing job posting data:
- Salary normalization and statistics
- Skill canonicalization and counting
- Confidence scoring for insights
- Demand/posting activity metrics

No LLM calls - all functions are deterministic and unit-tested.
"""

from scout.analysis.confidence import confidence_for
from scout.analysis.demand import compute_demand_stats
from scout.analysis.salary import compute_salary_stats, normalise_salary
from scout.analysis.skills import canonicalise, count_skills

__all__ = [
    "normalise_salary",
    "compute_salary_stats",
    "canonicalise",
    "count_skills",
    "confidence_for",
    "compute_demand_stats",
]
