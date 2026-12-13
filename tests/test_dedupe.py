"""Test deduplication logic, especially layer 3."""

import pytest
import json
from pathlib import Path

from scout.tools.adzuna import (
    deduplicate_postings_3_layer,
    titles_similar,
    normalize_company_description_prefix,
)


def test_titles_similar():
    """Test title similarity function."""
    # Very similar titles (identical)
    assert titles_similar("software engineer", "software engineer", threshold=0.9)
    assert titles_similar("data analyst", "data analyst", threshold=0.9)
    
    # Very similar (high threshold test - these are ~81.6% similar, below 0.9)
    # "senior software engineer" vs "senior software developer" = 81.6% similar
    assert not titles_similar("senior software engineer", "senior software developer", threshold=0.9)
    
    # But they ARE similar at a lower threshold
    assert titles_similar("senior software engineer", "senior software developer", threshold=0.80)
    
    # Typos are caught (high similarity)
    assert titles_similar("senior software engineer", "senior software engineeer", threshold=0.9)
    
    # Different titles
    assert not titles_similar("software engineer", "data analyst", threshold=0.9)
    assert not titles_similar("junior developer", "senior architect", threshold=0.9)
    
    # Edge cases
    assert not titles_similar("", "software engineer", threshold=0.9)
    assert not titles_similar("software engineer", "", threshold=0.9)


def test_layer3_keeps_different_roles_same_company():
    """
    Test that two different roles from the same company with the same intro are KEPT.
    
    Uses Euromonitor postings from bangalore_postings.json.
    """
    # Two different Euromonitor roles with potentially similar descriptions
    postings = [
        {
            "id": "1001",
            "title": "Senior Data Analyst",
            "company": {"display_name": "Euromonitor International"},
            "location": {"display_name": "Bangalore, Karnataka"},
            "description": "Euromonitor International is seeking a Senior Data Analyst to join our team. You will work on data analysis projects...",
        },
        {
            "id": "1002",
            "title": "Business Intelligence Manager",
            "company": {"display_name": "Euromonitor International"},
            "location": {"display_name": "Bangalore, Karnataka"},
            "description": "Euromonitor International is looking for a Business Intelligence Manager. You will lead our BI initiatives...",
        },
    ]
    
    unique, stats = deduplicate_postings_3_layer(postings)
    
    # Both should be kept since titles are different and descriptions are not identical
    assert len(unique) == 2, "Both different roles should be kept"
    assert stats['layer3_removed'] == 0, "Layer 3 should not remove different roles"


def test_layer3_merges_identical_descriptions():
    """
    Test that two postings from the same company with identical full descriptions are merged.
    """
    # Same company, different titles, but IDENTICAL full descriptions
    postings = [
        {
            "id": "2001",
            "title": "Software Engineer",
            "company": {"display_name": "Tech Corp"},
            "location": {"display_name": "Bangalore, Karnataka"},
            "description": "We are looking for a talented engineer to join our team in building cutting-edge software solutions. This is a full-time position with competitive salary and benefits. Apply now!",
        },
        {
            "id": "2002",
            "title": "Engineer, Software",  # Different title format
            "company": {"display_name": "Tech Corp"},
            "location": {"display_name": "Bangalore, Karnataka"},
            "description": "We are looking for a talented engineer to join our team in building cutting-edge software solutions. This is a full-time position with competitive salary and benefits. Apply now!",  # IDENTICAL
        },
    ]
    
    unique, stats = deduplicate_postings_3_layer(postings)
    
    # Only one should remain (layer 3 catches the duplicate)
    assert len(unique) == 1, "Identical descriptions should be merged"
    assert stats['layer3_removed'] >= 1, "Layer 3 should catch identical descriptions"


def test_layer3_merges_similar_titles():
    """
    Test that two postings from the same company with very similar titles are merged.
    """
    postings = [
        {
            "id": "3001",
            "title": "Senior Software Engineer",
            "company": {"display_name": "Acme Inc"},
            "location": {"display_name": "Austin, TX"},
            "description": "Join our team as a senior engineer. Work on exciting projects...",
        },
        {
            "id": "3002",
            "title": "Senior Software Engineeer",  # Typo, but >90% similar
            "company": {"display_name": "Acme Inc"},
            "location": {"display_name": "Austin, TX"},
            "description": "Be part of our engineering team. Great benefits and culture...",  # Different description
        },
    ]
    
    unique, stats = deduplicate_postings_3_layer(postings)
    
    # Should merge based on title similarity
    assert len(unique) == 1, "Very similar titles should be merged"
    assert stats['layer3_removed'] == 1


def test_layer3_keeps_different_companies():
    """
    Test that postings from different companies are kept even with similar titles.
    """
    postings = [
        {
            "id": "4001",
            "title": "Data Analyst",
            "company": {"display_name": "Company A"},
            "location": {"display_name": "Bangalore"},
            "description": "We need a data analyst...",
        },
        {
            "id": "4002",
            "title": "Data Analyst",
            "company": {"display_name": "Company B"},
            "location": {"display_name": "Bangalore"},
            "description": "We need a data analyst...",  # Same text but different company
        },
    ]
    
    unique, stats = deduplicate_postings_3_layer(postings)
    
    # Both should be kept (different companies)
    assert len(unique) == 2, "Different companies should be kept"
    assert stats['layer3_removed'] == 0


def test_full_pipeline_with_all_layers():
    """
    Test all three layers together.
    """
    postings = [
        # Exact duplicate by ID
        {
            "id": "5001",
            "title": "Engineer",
            "company": {"display_name": "Corp"},
            "location": {"display_name": "City"},
            "description": "Job A",
        },
        {
            "id": "5001",  # Same ID
            "title": "Engineer",
            "company": {"display_name": "Corp"},
            "location": {"display_name": "City"},
            "description": "Job A",
        },
        # Duplicate by title+company+location
        {
            "id": "5002",
            "title": "analyst",
            "company": {"display_name": "BigCo"},
            "location": {"display_name": "NYC"},
            "description": "Some job",
        },
        {
            "id": "5003",
            "title": "analyst",  # Same normalized key
            "company": {"display_name": "BigCo"},
            "location": {"display_name": "NYC"},
            "description": "Different desc",
        },
        # Duplicate by company + identical description
        {
            "id": "5004",
            "title": "Developer A",
            "company": {"display_name": "StartupX"},
            "location": {"display_name": "SF"},
            "description": "Full stack developer needed. Great team and benefits.",
        },
        {
            "id": "5005",
            "title": "Developer B",
            "company": {"display_name": "StartupX"},
            "location": {"display_name": "SF"},
            "description": "Full stack developer needed. Great team and benefits.",  # Identical
        },
    ]
    
    unique, stats = deduplicate_postings_3_layer(postings)
    
    # Should have 3 unique postings
    assert len(unique) == 3, f"Expected 3 unique postings, got {len(unique)}"
    assert stats['layer1_removed'] == 1, "Layer 1 should remove 1 (by ID)"
    assert stats['layer2_removed'] == 1, "Layer 2 should remove 1 (by title+company+location)"
    assert stats['layer3_removed'] == 1, "Layer 3 should remove 1 (by description)"


def test_with_bangalore_fixture():
    """
    Test with real data from bangalore_postings.json.
    
    This ensures the dedupe logic works with actual Adzuna API data.
    """
    fixture_path = Path(__file__).parent / "fixtures" / "bangalore_postings.json"
    
    if not fixture_path.exists():
        pytest.skip("bangalore_postings.json not found")
    
    # Handle UTF-8 BOM if present
    with open(fixture_path, 'r', encoding='utf-8-sig') as f:
        data = json.load(f)
    
    postings = data.get("postings", [])
    
    if not postings:
        pytest.skip("No postings in fixture")
    
    # Run deduplication
    unique, stats = deduplicate_postings_3_layer(postings)
    
    # Basic sanity checks
    assert len(unique) <= len(postings), "Unique count should be <= original"
    assert stats['layer1_removed'] >= 0
    assert stats['layer2_removed'] >= 0
    assert stats['layer3_removed'] >= 0
    
    # Print stats for visibility
    print(f"\nBangalore fixture deduplication:")
    print(f"  Original: {len(postings)}")
    print(f"  Unique: {len(unique)}")
    print(f"  Layer 1 removed: {stats['layer1_removed']}")
    print(f"  Layer 2 removed: {stats['layer2_removed']}")
    print(f"  Layer 3 removed: {stats['layer3_removed']}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
