"""Tests for salary normalization and statistics."""

import pytest
from scout.analysis.salary import normalise_salary, compute_salary_stats


class TestNormaliseSalary:
    """Test salary normalization logic."""
    
    def test_predicted_salary_excluded(self):
        """Salary with salary_is_predicted='1' should be excluded."""
        posting = {
            "salary_min": 50000,
            "salary_max": 70000,
            "salary_is_predicted": "1",
        }
        assert normalise_salary(posting, "USD") is None
    
    def test_no_salary_data(self):
        """Posting without salary fields should return None."""
        posting = {"title": "Data Analyst"}
        assert normalise_salary(posting, "USD") is None
    
    def test_single_salary_min(self):
        """Use salary_min if only it is present."""
        posting = {"salary_min": 80000, "salary_is_predicted": "0"}
        # 80k USD is in annual range
        assert normalise_salary(posting, "USD") == 80000
    
    def test_single_salary_max(self):
        """Use salary_max if only it is present."""
        posting = {"salary_max": 90000, "salary_is_predicted": "0"}
        assert normalise_salary(posting, "USD") == 90000
    
    def test_midpoint_of_range(self):
        """Use midpoint when both min and max are present."""
        posting = {
            "salary_min": 60000,
            "salary_max": 80000,
            "salary_is_predicted": "0",
        }
        assert normalise_salary(posting, "USD") == 70000
    
    def test_hourly_to_annual_usd(self):
        """Hourly salary (< $1,000 USD) should be converted to annual."""
        posting = {"salary_min": 40, "salary_is_predicted": "0"}  # $40/hour
        # 40 * 2080 = 83,200
        assert normalise_salary(posting, "USD") == 83200
    
    def test_monthly_to_annual_usd(self):
        """Monthly salary (< $15k USD) should be converted to annual."""
        posting = {"salary_min": 5000, "salary_is_predicted": "0"}  # $5k/month
        # 5000 * 12 = 60,000
        assert normalise_salary(posting, "USD") == 60000
    
    def test_annual_salary_usd(self):
        """Annual salary (>= $15k USD) should be unchanged."""
        posting = {"salary_min": 75000, "salary_is_predicted": "0"}
        assert normalise_salary(posting, "USD") == 75000
    
    def test_hourly_to_annual_inr(self):
        """Hourly salary in INR (< 100k) should be converted."""
        posting = {"salary_min": 500, "salary_is_predicted": "0"}  # ₹500/hour
        # 500 * 2080 = 1,040,000
        assert normalise_salary(posting, "INR") == 1040000
    
    def test_monthly_to_annual_inr(self):
        """Monthly salary in INR (< 150k) should be converted."""
        posting = {"salary_min": 50000, "salary_is_predicted": "0"}  # ₹50k/month
        # 50000 * 12 = 600,000
        assert normalise_salary(posting, "INR") == 600000
    
    def test_annual_salary_inr(self):
        """Annual salary in INR (>= 150k) should be unchanged."""
        posting = {"salary_min": 1200000, "salary_is_predicted": "0"}
        assert normalise_salary(posting, "INR") == 1200000
    
    def test_invalid_salary_value(self):
        """Non-numeric salary should return None."""
        posting = {"salary_min": "negotiable", "salary_is_predicted": "0"}
        assert normalise_salary(posting, "USD") is None


class TestComputeSalaryStats:
    """Test salary statistics computation."""
    
    def test_empty_postings(self):
        """Empty list should return stats with zero counts."""
        stats = compute_salary_stats([], "USD")
        assert stats.n_total == 0
        assert stats.n_disclosed == 0
        assert stats.disclosure_share == 0.0
        assert stats.median is None
    
    def test_all_salaries_missing(self):
        """Postings without salary should return None stats."""
        postings = [
            {"title": "Data Analyst"},
            {"title": "Data Scientist"},
            {"title": "Data Engineer"},
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_total == 3
        assert stats.n_disclosed == 0
        assert stats.disclosure_share == 0.0
        assert stats.median is None
    
    def test_all_salaries_predicted(self):
        """Predicted salaries should be excluded."""
        postings = [
            {"salary_min": 50000, "salary_is_predicted": "1"},
            {"salary_min": 60000, "salary_is_predicted": "1"},
            {"salary_min": 70000, "salary_is_predicted": "1"},
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 0
        assert stats.median is None
    
    def test_fewer_than_three_disclosed(self):
        """Fewer than 10 disclosed salaries should return None stats but show min/max."""
        postings = [
            {"salary_min": 60000, "salary_is_predicted": "0"},
            {"salary_min": 70000, "salary_is_predicted": "0"},
            {"title": "Data Analyst"},
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_total == 3
        assert stats.n_disclosed == 2
        assert stats.disclosure_share == 2 / 3
        assert stats.median is None
        assert stats.p25 is None
        assert stats.p75 is None
        assert stats.min_seen == 60000
        assert stats.max_seen == 70000
    
    def test_exactly_three_disclosed(self):
        """Three salaries should produce None stats (need 10)."""
        postings = [
            {"salary_min": 60000, "salary_is_predicted": "0"},
            {"salary_min": 70000, "salary_is_predicted": "0"},
            {"salary_min": 80000, "salary_is_predicted": "0"},
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 3
        assert stats.median is None
        assert stats.min_seen == 60000
        assert stats.max_seen == 80000
    
    def test_exactly_ten_disclosed(self):
        """Ten salaries should produce valid stats."""
        postings = [
            {"salary_min": i * 10000, "salary_is_predicted": "0"}
            for i in range(5, 15)  # 50k to 140k
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 10
        assert stats.median is not None
        assert stats.p25 is not None
        assert stats.p75 is not None
        assert stats.min_seen is not None
        assert stats.max_seen is not None
    
    def test_disclosure_share(self):
        """Disclosure share should be correct fraction."""
        postings = [
            {"salary_min": 60000, "salary_is_predicted": "0"},
            {"salary_min": 70000, "salary_is_predicted": "0"},
            {"salary_min": 80000, "salary_is_predicted": "0"},
            {"title": "Data Analyst"},
            {"title": "Data Scientist"},
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_total == 5
        assert stats.n_disclosed == 3
        assert stats.disclosure_share == 0.6
    
    def test_outlier_removal(self):
        """Outliers should be removed via IQR rule with enough data."""
        # Salaries: 50k to 90k + outlier 500k - but only 6 total, so no percentiles
        postings = [
            {"salary_min": 50000, "salary_is_predicted": "0"},
            {"salary_min": 60000, "salary_is_predicted": "0"},
            {"salary_min": 70000, "salary_is_predicted": "0"},
            {"salary_min": 80000, "salary_is_predicted": "0"},
            {"salary_min": 90000, "salary_is_predicted": "0"},
            {"salary_min": 500000, "salary_is_predicted": "0"},  # Outlier
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 6
        # With only 6, we don't compute percentiles (need 10)
        assert stats.median is None
        assert stats.min_seen == 50000
        assert stats.max_seen == 500000
    
    def test_outlier_removal_with_enough_data(self):
        """Outliers should be removed when we have >= 10 salaries."""
        postings = [
            {"salary_min": i * 10000, "salary_is_predicted": "0"}
            for i in range(5, 15)  # 50k to 140k (10 salaries)
        ] + [
            {"salary_min": 500000, "salary_is_predicted": "0"}  # Outlier
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 11
        assert stats.n_outliers_dropped == 1
        # Median should be around 90-100k (not affected by 500k)
        assert 85000 <= stats.median <= 105000
    
    def test_mixed_periods(self):
        """Hourly, monthly, and annual salaries should all be normalized (but < 10 total)."""
        postings = [
            {"salary_min": 30, "salary_is_predicted": "0"},  # Hourly: 30 * 2080 = 62,400
            {"salary_min": 5000, "salary_is_predicted": "0"},  # Monthly: 5000 * 12 = 60,000
            {"salary_min": 70000, "salary_is_predicted": "0"},  # Annual
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 3
        # With only 3, no percentiles
        assert stats.median is None
        # But min/max should show normalized values
        assert 60000 <= stats.min_seen <= 65000
        assert 68000 <= stats.max_seen <= 72000
    
    def test_currency_specific_thresholds(self):
        """INR should use different thresholds than USD (but < 10 total)."""
        postings = [
            {"salary_min": 50000, "salary_is_predicted": "0"},  # Monthly in INR
            {"salary_min": 1200000, "salary_is_predicted": "0"},  # Annual in INR
            {"salary_min": 1500000, "salary_is_predicted": "0"},  # Annual in INR
        ]
        stats = compute_salary_stats(postings, "INR")
        assert stats.n_disclosed == 3
        assert stats.currency == "INR"
        # With only 3, no percentiles
        assert stats.median is None
        # First should be converted: 50k * 12 = 600k
        assert stats.min_seen == 600000
        assert stats.max_seen == 1500000
    
    def test_pay_confidence_low_when_few_disclosed(self):
        """pay_confidence should be Low when n_disclosed < 10."""
        postings = [
            {"salary_min": 60000, "salary_is_predicted": "0"},
            {"salary_min": 70000, "salary_is_predicted": "0"},
            {"salary_min": 80000, "salary_is_predicted": "0"},
            {"salary_min": 90000, "salary_is_predicted": "0"},
            {"salary_min": 100000, "salary_is_predicted": "0"},
            {"salary_min": 110000, "salary_is_predicted": "0"},
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 6
        assert stats.pay_confidence == "Low"
    
    def test_pay_confidence_medium_when_10_to_29(self):
        """pay_confidence should be Medium when 10 <= n_disclosed < 30."""
        postings = [
            {"salary_min": i * 10000, "salary_is_predicted": "0"}
            for i in range(5, 20)  # 15 postings with salaries 50k to 190k
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 15
        assert stats.pay_confidence == "Medium"
    
    def test_pay_confidence_high_when_30_plus(self):
        """pay_confidence should be High when n_disclosed >= 30."""
        postings = [
            {"salary_min": i * 1000, "salary_is_predicted": "0"}
            for i in range(50, 85)  # 35 postings
        ]
        stats = compute_salary_stats(postings, "USD")
        assert stats.n_disclosed == 35
        assert stats.pay_confidence == "High"
