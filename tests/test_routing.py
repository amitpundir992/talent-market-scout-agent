"""Tests for routing logic between fetch, analyse, broaden, and merge nodes.

Routing decisions:
1. After fetch: 
   - If n_postings >= MIN_POSTINGS → analyse
   - Else if retry_count < 2 → broaden → fetch
   - Else → analyse (with thin_data=True)

2. After merge:
   - If n_relevant >= MIN_RELEVANT → continue (to brief generation)
   - Else if retry_count < 2 → broaden → fetch → analyse
   - Else → continue (with thin_data warning)

Rationale: We only know relevance AFTER analysis, so we need two routing points:
- After fetch: check raw posting count
- After merge: check relevant posting count
"""

import pytest
from scout.config import MIN_POSTINGS, MIN_RELEVANT


def route_after_fetch(state: dict) -> str:
    """
    Route after fetch node.
    
    Decision:
    - Enough postings (>= MIN_POSTINGS) → "analyse"
    - Too few postings and retry_count < 2 → "broaden"
    - Too few postings and retry_count >= 2 → "analyse" (thin data)
    
    Args:
        state: Graph state with postings, retry_count
    
    Returns:
        Next node name: "analyse" or "broaden"
    """
    postings = state.get("postings", [])
    retry_count = state.get("retry_count", 0)
    
    n_postings = len(postings)
    
    if n_postings >= MIN_POSTINGS:
        return "analyse"
    elif retry_count < 2:
        return "broaden"
    else:
        # Give up after 2 retries, proceed with thin data
        return "analyse"


def route_after_merge(state: dict) -> str:
    """
    Route after merge node.
    
    Decision:
    - Enough relevant postings (>= MIN_RELEVANT) → "continue"
    - Too few relevant and retry_count < 2 → "broaden"
    - Too few relevant and retry_count >= 2 → "continue" (thin data)
    
    Args:
        state: Graph state with analysis (containing n_relevant), retry_count
    
    Returns:
        Next node name: "continue" or "broaden"
    """
    analysis = state.get("analysis", {})
    retry_count = state.get("retry_count", 0)
    
    n_relevant = analysis.get("n_relevant", 0)
    
    if n_relevant >= MIN_RELEVANT:
        return "continue"
    elif retry_count < 2:
        return "broaden"
    else:
        # Give up after 2 retries, proceed with thin data
        return "continue"


class TestRouteAfterFetch:
    """Test routing decisions after fetch node."""
    
    def test_enough_postings_goes_to_analyse(self):
        """If we have enough postings, go to analyse."""
        state = {
            "postings": [{"id": f"post-{i}"} for i in range(MIN_POSTINGS)],
            "retry_count": 0,
        }
        assert route_after_fetch(state) == "analyse"
    
    def test_too_few_postings_first_retry_goes_to_broaden(self):
        """If too few postings and retry_count < 2, go to broaden."""
        state = {
            "postings": [{"id": "post-1"}],
            "retry_count": 0,
        }
        assert route_after_fetch(state) == "broaden"
    
    def test_too_few_postings_second_retry_goes_to_broaden(self):
        """Second retry (retry_count=1) should still go to broaden."""
        state = {
            "postings": [{"id": "post-1"}],
            "retry_count": 1,
        }
        assert route_after_fetch(state) == "broaden"
    
    def test_too_few_postings_after_max_retries_goes_to_analyse(self):
        """After max retries (retry_count=2), give up and go to analyse."""
        state = {
            "postings": [{"id": "post-1"}],
            "retry_count": 2,
        }
        assert route_after_fetch(state) == "analyse"
    
    def test_zero_postings_first_retry(self):
        """Zero postings should still route to broaden on first retry."""
        state = {
            "postings": [],
            "retry_count": 0,
        }
        assert route_after_fetch(state) == "broaden"


class TestRouteAfterMerge:
    """Test routing decisions after merge node."""
    
    def test_enough_relevant_continues(self):
        """If we have enough relevant postings, continue to brief generation."""
        state = {
            "analysis": {"n_relevant": MIN_RELEVANT, "n_analysed": 20, "n_failed": 0},
            "retry_count": 0,
        }
        assert route_after_merge(state) == "continue"
    
    def test_too_few_relevant_first_retry_goes_to_broaden(self):
        """If too few relevant and retry_count < 2, go to broaden."""
        state = {
            "analysis": {"n_relevant": 5, "n_analysed": 20, "n_failed": 0},
            "retry_count": 0,
        }
        assert route_after_merge(state) == "broaden"
    
    def test_too_few_relevant_second_retry_goes_to_broaden(self):
        """Second retry should still go to broaden."""
        state = {
            "analysis": {"n_relevant": 5, "n_analysed": 20, "n_failed": 0},
            "retry_count": 1,
        }
        assert route_after_merge(state) == "broaden"
    
    def test_too_few_relevant_after_max_retries_continues(self):
        """After max retries, give up and continue with thin data."""
        state = {
            "analysis": {"n_relevant": 5, "n_analysed": 20, "n_failed": 0},
            "retry_count": 2,
        }
        assert route_after_merge(state) == "continue"
    
    def test_zero_relevant_first_retry(self):
        """Zero relevant postings should route to broaden on first retry."""
        state = {
            "analysis": {"n_relevant": 0, "n_analysed": 20, "n_failed": 0},
            "retry_count": 0,
        }
        assert route_after_merge(state) == "broaden"
