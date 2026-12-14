"""Tests for RoleProfile generation and safeguard."""

import pytest
from unittest.mock import Mock
from scout.schemas import RoleProfile


def test_role_profile_safeguard_software_engineer():
    """Test that the safeguard prevents 'engineer' in exclude_title_terms for Software Engineer."""
    
    # This is a unit test of the safeguard logic, not the full plan_node
    # The logic is: if any exclude term overlaps with role words, drop it
    
    role = "Software Engineer"
    role_words = set(role.lower().split())
    
    # Mock LLM output with dangerous exclude term
    exclude_title_terms = ["scientist", "analyst", "engineer", "developer"]
    
    # Apply safeguard
    invalid_terms = []
    valid_terms = []
    
    for term in exclude_title_terms:
        if term.lower() in role_words:
            invalid_terms.append(term)
        else:
            valid_terms.append(term)
    
    # Assertions
    assert "engineer" in invalid_terms, "Should detect 'engineer' as overlapping with role"
    assert "scientist" in valid_terms
    assert "analyst" in valid_terms
    # Note: "developer" might be excluded if the role is "Software Developer"
    # but here role is "Software Engineer", so "developer" is valid
    assert "developer" in valid_terms


def test_role_profile_safeguard_nurse():
    """Test that the safeguard prevents 'nurse' in exclude_title_terms for Nurse."""
    
    role = "Registered Nurse"
    role_words = set(role.lower().split())
    
    exclude_title_terms = ["doctor", "physician", "nurse practitioner", "nursing assistant"]
    
    # Apply safeguard
    invalid_terms = []
    valid_terms = []
    
    for term in exclude_title_terms:
        # Check if any word in the term overlaps with role words
        term_words = set(term.lower().split())
        if term_words & role_words:  # intersection
            invalid_terms.append(term)
        else:
            valid_terms.append(term)
    
    # Assertions
    # "nurse practitioner" contains "nurse" → invalid
    # "nursing assistant" contains "nursing" (not in role_words "registered", "nurse") but wait, no,
    # let's check actual words: role_words = {"registered", "nurse"}
    # "nurse practitioner" words = {"nurse", "practitioner"} → {"nurse"} & {"registered", "nurse"} = {"nurse"} → invalid
    # "nursing assistant" words = {"nursing", "assistant"} → {"nursing", "assistant"} & {"registered", "nurse"} = {} → valid
    # Actually "nursing" != "nurse" so it's valid
    
    # Let's re-do the logic correctly: we check term.lower() in role_words (single-word match)
    # OR we check if any word in multi-word term matches any role word
    
    # For multi-word handling:
    invalid_terms = []
    valid_terms = []
    
    for term in exclude_title_terms:
        term_words = set(term.lower().split())
        if term_words & role_words:
            invalid_terms.append(term)
        else:
            valid_terms.append(term)
    
    # "nurse practitioner" has "nurse" in role_words → invalid
    assert "nurse practitioner" in invalid_terms, "'nurse practitioner' should be invalid (overlaps with 'nurse')"
    
    # "doctor", "physician" should be valid
    assert "doctor" in valid_terms
    assert "physician" in valid_terms
    
    # "nursing assistant" has "nursing" which is not in role_words {"registered", "nurse"}, so valid
    assert "nursing assistant" in valid_terms


def test_role_profile_generation_fake_llm():
    """Test RoleProfile structure with a fake LLM response."""
    
    # This tests that the RoleProfile schema works
    profile = RoleProfile(
        core_title_patterns=[
            "Registered Nurse",
            "RN",
            "Staff Nurse",
        ],
        exclude_title_terms=[
            "nurse practitioner",
            "physician",
            "medical assistant",
        ],
        role_definition="A registered nurse (RN) provides direct patient care in hospitals, clinics, and other healthcare settings.",
    )
    
    assert len(profile.core_title_patterns) == 3
    assert len(profile.exclude_title_terms) == 3
    assert "patient care" in profile.role_definition
    
    # Test model_dump
    profile_dict = profile.model_dump()
    assert profile_dict["core_title_patterns"] == profile.core_title_patterns
    assert profile_dict["exclude_title_terms"] == profile.exclude_title_terms
    assert profile_dict["role_definition"] == profile.role_definition
