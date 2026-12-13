"""Tests for confidence scoring."""

import pytest
from scout.analysis.confidence import confidence_for


class TestConfidenceFor:
    """Test confidence level assignment."""
    
    def test_low_confidence_fewer_than_10(self):
        """n < 10 should always be Low confidence."""
        assert confidence_for(0) == "Low"
        assert confidence_for(5) == "Low"
        assert confidence_for(9) == "Low"
    
    def test_low_confidence_regardless_of_consistency(self):
        """n < 10 should be Low even with high consistency."""
        assert confidence_for(5, consistency=1.0) == "Low"
        assert confidence_for(9, consistency=0.9) == "Low"
    
    def test_medium_confidence_10_to_29(self):
        """10 <= n < 30 should be Medium confidence."""
        assert confidence_for(10) == "Medium"
        assert confidence_for(15) == "Medium"
        assert confidence_for(29) == "Medium"
    
    def test_medium_confidence_with_consistency(self):
        """10 <= n < 30 should be Medium regardless of consistency."""
        assert confidence_for(15, consistency=0.8) == "Medium"
        assert confidence_for(20, consistency=0.3) == "Medium"
    
    def test_high_confidence_30_plus_no_consistency(self):
        """n >= 30 with no consistency check should be High."""
        assert confidence_for(30) == "High"
        assert confidence_for(50) == "High"
        assert confidence_for(100) == "High"
    
    def test_high_confidence_30_plus_high_consistency(self):
        """n >= 30 with consistency >= 0.6 should be High."""
        assert confidence_for(30, consistency=0.6) == "High"
        assert confidence_for(50, consistency=0.8) == "High"
        assert confidence_for(100, consistency=1.0) == "High"
    
    def test_medium_confidence_30_plus_low_consistency(self):
        """n >= 30 with consistency < 0.6 should be Medium (mixed evidence)."""
        assert confidence_for(30, consistency=0.5) == "Medium"
        assert confidence_for(50, consistency=0.4) == "Medium"
        assert confidence_for(100, consistency=0.3) == "Medium"
    
    def test_consistency_threshold_boundary(self):
        """Consistency exactly at 0.6 should be High."""
        assert confidence_for(30, consistency=0.6) == "High"
        assert confidence_for(30, consistency=0.59) == "Medium"
    
    def test_posting_count_boundaries(self):
        """Test exact boundary values."""
        assert confidence_for(9) == "Low"
        assert confidence_for(10) == "Medium"
        assert confidence_for(29) == "Medium"
        assert confidence_for(30) == "High"
