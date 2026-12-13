"""Tests for demand statistics computation."""

from datetime import datetime, timedelta, timezone

import pytest
from scout.analysis.demand import compute_demand_stats


class TestComputeDemandStats:
    """Test demand statistics computation."""
    
    def test_empty_postings(self):
        """Empty postings list should return zero stats."""
        stats = compute_demand_stats([])
        assert stats.n_postings == 0
        assert stats.share_last_7d == 0.0
        assert stats.share_last_30d == 0.0
        assert stats.top_employers == []
    
    def test_single_posting(self):
        """Single posting should work correctly."""
        now = datetime.now(timezone.utc)
        postings = [
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company A"},
            }
        ]
        stats = compute_demand_stats(postings)
        assert stats.n_postings == 1
        assert stats.share_last_7d == 1.0
        assert stats.share_last_30d == 1.0
        assert stats.top_employers == [("Company A", 1)]
    
    def test_postings_last_7_days(self):
        """Postings in last 7 days should be counted correctly."""
        now = datetime.now(timezone.utc)
        postings = [
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company A"},
            },
            {
                "created": (now - timedelta(days=5)).isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company B"},
            },
            {
                "created": (now - timedelta(days=10)).isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company C"},
            },
        ]
        stats = compute_demand_stats(postings)
        assert stats.n_postings == 3
        assert stats.share_last_7d == 2 / 3  # 2 out of 3
        assert stats.share_last_30d == 1.0  # All 3 within 30 days
    
    def test_postings_last_30_days(self):
        """Postings in last 30 days should be counted correctly."""
        now = datetime.now(timezone.utc)
        postings = [
            {
                "created": (now - timedelta(days=5)).isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company A"},
            },
            {
                "created": (now - timedelta(days=20)).isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company B"},
            },
            {
                "created": (now - timedelta(days=35)).isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company C"},
            },
        ]
        stats = compute_demand_stats(postings)
        assert stats.n_postings == 3
        assert stats.share_last_7d == 1 / 3
        assert stats.share_last_30d == 2 / 3  # 2 out of 3
    
    def test_top_employers(self):
        """Top employers should be counted and sorted correctly."""
        now = datetime.now(timezone.utc)
        postings = [
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company A"},
            },
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company A"},
            },
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company B"},
            },
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company C"},
            },
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company C"},
            },
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company C"},
            },
        ]
        stats = compute_demand_stats(postings)
        assert stats.n_postings == 6
        assert stats.top_employers[0] == ("Company C", 3)
        assert stats.top_employers[1] == ("Company A", 2)
        assert stats.top_employers[2] == ("Company B", 1)
    
    def test_top_10_limit(self):
        """Should return at most top 10 employers."""
        now = datetime.now(timezone.utc)
        postings = []
        for i in range(15):
            postings.append(
                {
                    "created": now.isoformat().replace("+00:00", "Z"),
                    "company": {"display_name": f"Company {chr(65 + i)}"},
                }
            )
        stats = compute_demand_stats(postings)
        assert len(stats.top_employers) == 10
    
    def test_missing_company_name(self):
        """Postings without company name should be handled gracefully."""
        now = datetime.now(timezone.utc)
        postings = [
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {},  # No display_name
            },
            {
                "created": now.isoformat().replace("+00:00", "Z"),
                "company": {"display_name": "Company A"},
            },
        ]
        stats = compute_demand_stats(postings)
        assert stats.n_postings == 2
        assert stats.top_employers == [("Company A", 1)]
    
    def test_missing_created_field(self):
        """Postings without created field should be handled gracefully."""
        postings = [
            {"company": {"display_name": "Company A"}},  # No created
            {
                "created": datetime.now(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z"),
                "company": {"display_name": "Company B"},
            },
        ]
        stats = compute_demand_stats(postings)
        assert stats.n_postings == 2
        # First posting not counted in recency (no timestamp)
        assert stats.share_last_7d == 0.5
        assert stats.share_last_30d == 0.5
        # But both companies counted
        assert len(stats.top_employers) == 2
    
    def test_invalid_timestamp(self):
        """Invalid timestamp should be handled gracefully."""
        postings = [
            {
                "created": "invalid-timestamp",
                "company": {"display_name": "Company A"},
            },
            {
                "created": datetime.now(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z"),
                "company": {"display_name": "Company B"},
            },
        ]
        stats = compute_demand_stats(postings)
        assert stats.n_postings == 2
        # Invalid timestamp not counted in recency
        assert stats.share_last_7d == 0.5
    
    def test_iso_format_parsing(self):
        """Should parse ISO 8601 timestamps correctly."""
        postings = [
            {
                "created": "2026-12-01T07:05:49Z",
                "company": {"display_name": "Company A"},
            },
            {
                "created": "2026-12-10T20:50:04Z",
                "company": {"display_name": "Company B"},
            },
        ]
        stats = compute_demand_stats(postings)
        assert stats.n_postings == 2
        # Both have valid timestamps, recency depends on current date
        # We just check that parsing didn't crash
        assert 0.0 <= stats.share_last_7d <= 1.0
        assert 0.0 <= stats.share_last_30d <= 1.0
