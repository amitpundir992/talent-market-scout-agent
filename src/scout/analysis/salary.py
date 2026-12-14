"""Salary normalization and statistics computation.

Pure functions for processing salary data from job postings.
No LLM calls - deterministic analysis only.
"""

import statistics
from typing import Any

from scout.schemas import SalaryStats

# ============================================================================
# Constants for salary normalization
# ============================================================================

# Period detection thresholds (after currency normalization to typical ranges)
# Values below these suggest the posting is in a smaller period than annual
# 
# Heuristic reasoning:
# - Hourly rates are typically very small (e.g., $30/hr USD, ₹500/hr INR)
# - Monthly salaries are moderate (e.g., $5k/mo USD, ₹50k/mo INR)
# - Annual salaries are large (e.g., $70k+ USD, ₹600k+ INR)
# 
# We use conservative thresholds to minimize false conversions.

# Conversion factors
HOURS_PER_YEAR = 2080  # 40 hours/week * 52 weeks
MONTHS_PER_YEAR = 12

# IQR outlier detection multiplier
IQR_MULTIPLIER = 1.5

# Currency-specific thresholds
# Format: {"hourly": max_hourly, "monthly": max_monthly}
# Values above "monthly" threshold are treated as annual
THRESHOLDS = {
    "USD": {"hourly": 500, "monthly": 15000},      # $500/hr max, $15k/mo max
    "INR": {"hourly": 10000, "monthly": 200000},   # ₹10k/hr max, ₹200k/mo max
    "GBP": {"hourly": 400, "monthly": 12000},      # £400/hr max, £12k/mo max
    "EUR": {"hourly": 450, "monthly": 13000},      # €450/hr max, €13k/mo max
    "AUD": {"hourly": 600, "monthly": 18000},      # A$600/hr max, A$18k/mo max
    "CAD": {"hourly": 600, "monthly": 18000},      # C$600/hr max, C$18k/mo max
}


def normalise_salary(posting: dict[str, Any], currency: str) -> float | None:
    """Extract and normalize salary from a posting to annual figure.
    
    Args:
        posting: Job posting dict with optional salary_min, salary_max, salary_is_predicted
        currency: Target currency (e.g. 'USD', 'INR')
    
    Returns:
        Annual salary in the given currency, or None if:
        - No salary data present
        - salary_is_predicted == "1" (Adzuna estimate, not disclosed)
        - Invalid/non-numeric salary values
    
    Heuristic for period detection:
    - Adzuna typically returns annual figures
    - Values that look hourly (e.g. < $1,000 USD) are multiplied by 2,080
    - Values that look monthly (e.g. < $15,000 USD) are multiplied by 12
    - Thresholds are currency-specific to handle different scales
    """
    # Exclude predicted salaries - we want only disclosed data
    if posting.get("salary_is_predicted") == "1":
        return None
    
    salary_min = posting.get("salary_min")
    salary_max = posting.get("salary_max")
    
    # Need at least one salary value
    if not salary_min and not salary_max:
        return None
    
    # Convert to float, handle None
    try:
        min_val = float(salary_min) if salary_min is not None else None
        max_val = float(salary_max) if salary_max is not None else None
    except (ValueError, TypeError):
        return None
    
    # Use midpoint if both present, otherwise single value
    if min_val is not None and max_val is not None:
        raw_salary = (min_val + max_val) / 2
    elif min_val is not None:
        raw_salary = min_val
    elif max_val is not None:
        raw_salary = max_val
    else:
        return None
    
    # Detect and normalize period
    thresholds = THRESHOLDS.get(currency, THRESHOLDS["USD"])
    
    if raw_salary < thresholds["hourly"]:
        # Likely hourly
        return raw_salary * HOURS_PER_YEAR
    elif raw_salary < thresholds["monthly"]:
        # Likely monthly
        return raw_salary * MONTHS_PER_YEAR
    else:
        # Already annual
        return raw_salary


def _remove_outliers_iqr(salaries: list[float]) -> tuple[list[float], int]:
    """Remove outliers using IQR method.
    
    Args:
        salaries: List of normalized salary values
    
    Returns:
        Tuple of (filtered_salaries, n_outliers_dropped)
    """
    if len(salaries) < 4:
        # Not enough data for IQR, return as-is
        return salaries, 0
    
    q1 = statistics.quantiles(salaries, n=4)[0]  # 25th percentile
    q3 = statistics.quantiles(salaries, n=4)[2]  # 75th percentile
    iqr = q3 - q1
    
    lower_bound = q1 - IQR_MULTIPLIER * iqr
    upper_bound = q3 + IQR_MULTIPLIER * iqr
    
    filtered = [s for s in salaries if lower_bound <= s <= upper_bound]
    n_dropped = len(salaries) - len(filtered)
    
    return filtered, n_dropped


def compute_salary_stats(
    postings: list[dict[str, Any]], currency: str
) -> SalaryStats | None:
    """Compute salary statistics for a list of postings.
    
    Args:
        postings: List of job posting dicts
        currency: Currency to use for normalization (e.g. 'USD', 'INR')
    
    Returns:
        SalaryStats if at least 3 postings have disclosed salary, else None.
        Uses IQR outlier removal (1.5x multiplier) before computing percentiles.
        Sets pay_confidence based on n_disclosed using confidence_for().
    
    When fewer than 3 salaries are disclosed, we cannot reliably compute
    a range, so we return None rather than fabricating statistics.
    """
    from scout.analysis.confidence import confidence_for
    
    # Extract and normalize all salaries
    salaries = []
    for posting in postings:
        salary = normalise_salary(posting, currency)
        if salary is not None:
            salaries.append(salary)
    
    n_disclosed = len(salaries)
    n_total = len(postings)
    disclosure_share = n_disclosed / n_total if n_total > 0 else 0.0
    
    # Compute confidence based on n_disclosed
    pay_confidence = confidence_for(n_disclosed)
    
    # Compute min/max seen
    min_seen = min(salaries) if salaries else None
    max_seen = max(salaries) if salaries else None
    
    # Need at least 10 for meaningful percentile statistics
    if n_disclosed < 10:
        return SalaryStats(
            currency=currency,
            period="annual",
            median=None,
            p25=None,
            p75=None,
            min_seen=min_seen,
            max_seen=max_seen,
            disclosure_share=disclosure_share,
            n_disclosed=n_disclosed,
            n_total=n_total,
            n_outliers_dropped=0,
            pay_confidence=pay_confidence,
        )
    
    # Remove outliers
    filtered_salaries, n_outliers = _remove_outliers_iqr(salaries)
    
    # Recompute if we still have enough data after filtering
    if len(filtered_salaries) < 10:
        return SalaryStats(
            currency=currency,
            period="annual",
            median=None,
            p25=None,
            p75=None,
            min_seen=min_seen,
            max_seen=max_seen,
            disclosure_share=disclosure_share,
            n_disclosed=n_disclosed,
            n_total=n_total,
            n_outliers_dropped=n_outliers,
            pay_confidence=pay_confidence,
        )
    
    # Compute percentiles
    median = statistics.median(filtered_salaries)
    quantiles = statistics.quantiles(filtered_salaries, n=4)
    p25 = quantiles[0]
    p75 = quantiles[2]
    
    return SalaryStats(
        currency=currency,
        period="annual",
        median=median,
        p25=p25,
        p75=p75,
        min_seen=min(filtered_salaries),
        max_seen=max(filtered_salaries),
        disclosure_share=disclosure_share,
        n_disclosed=n_disclosed,
        n_total=n_total,
        n_outliers_dropped=n_outliers,
        pay_confidence=pay_confidence,
    )
