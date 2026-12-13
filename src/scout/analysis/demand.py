"""Demand and posting activity analysis.

Pure functions for computing demand statistics from job postings.
"""

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from scout.schemas import DemandStats


def compute_demand_stats(postings: list[dict[str, Any]]) -> DemandStats:
    """Compute demand statistics from job postings.
    
    Args:
        postings: List of job posting dicts with 'created' and 'company' fields.
                  'created' should be ISO 8601 string (e.g., "2026-12-01T07:05:49Z")
    
    Returns:
        DemandStats with posting count, recency shares, and top employers.
    """
    n_postings = len(postings)
    
    if n_postings == 0:
        return DemandStats(
            n_postings=0,
            share_last_7d=0.0,
            share_last_30d=0.0,
            top_employers=[],
        )
    
    # Current time for recency calculation
    now = datetime.now(timezone.utc)
    cutoff_7d = now - timedelta(days=7)
    cutoff_30d = now - timedelta(days=30)
    
    # Count postings by recency
    n_last_7d = 0
    n_last_30d = 0
    
    # Count employers
    employer_counter: Counter[str] = Counter()
    
    for posting in postings:
        # Parse created timestamp
        created_str = posting.get("created")
        if created_str:
            try:
                created_dt = datetime.fromisoformat(
                    created_str.replace("Z", "+00:00")
                )
                if created_dt >= cutoff_7d:
                    n_last_7d += 1
                if created_dt >= cutoff_30d:
                    n_last_30d += 1
            except (ValueError, AttributeError):
                # Invalid timestamp, skip recency counting
                pass
        
        # Count employer (company.display_name)
        company = posting.get("company", {})
        if isinstance(company, dict):
            company_name = company.get("display_name")
            if company_name:
                employer_counter[company_name] += 1
    
    # Compute shares
    share_last_7d = n_last_7d / n_postings
    share_last_30d = n_last_30d / n_postings
    
    # Top 10 employers
    top_employers = employer_counter.most_common(10)
    
    return DemandStats(
        n_postings=n_postings,
        share_last_7d=share_last_7d,
        share_last_30d=share_last_30d,
        top_employers=top_employers,
    )
