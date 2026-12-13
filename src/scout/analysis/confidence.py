"""Confidence scoring for market insights.

Pure function to assign confidence levels based on sample size and consistency.
"""

from typing import Literal

from scout.config import (
    MIN_POSTINGS_HIGH_CONFIDENCE,
    MIN_POSTINGS_MEDIUM_CONFIDENCE,
    CONSISTENCY_THRESHOLD,
)


def confidence_for(
    n_postings: int, consistency: float | None = None
) -> Literal["High", "Medium", "Low"]:
    """Assign a confidence level to a market insight.
    
    Args:
        n_postings: Number of postings the insight is based on
        consistency: Optional consistency score (0.0 to 1.0). For example:
                     - Skill appearing in 70% of postings -> 0.7
                     - Salary range with tight distribution -> high value
                     None means consistency is not applicable or unknown.
    
    Returns:
        "High", "Medium", or "Low" confidence level.
    
    Rules:
        - High: n >= 30 AND (consistency >= 0.6 OR consistency is None)
        - Medium: 10 <= n < 30, OR (n >= 30 but consistency < 0.6)
        - Low: n < 10
    
    Rationale:
        - 30 postings gives us reasonable statistical confidence in percentiles
          and patterns, assuming the data is reasonably consistent.
        - 10-29 postings is enough for directional insights but not high precision.
        - Below 10 is too thin for reliable conclusions.
        - Consistency threshold (0.6) means at least 60% of postings show the
          pattern; below that, we downgrade confidence even with large n.
    """
    if n_postings < MIN_POSTINGS_MEDIUM_CONFIDENCE:
        return "Low"
    
    if n_postings >= MIN_POSTINGS_HIGH_CONFIDENCE:
        # High sample size - check consistency if provided
        if consistency is not None and consistency < CONSISTENCY_THRESHOLD:
            return "Medium"  # Mixed evidence despite large sample
        return "High"
    
    # 10 <= n < 30
    return "Medium"
