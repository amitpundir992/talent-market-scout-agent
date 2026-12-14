"""Test quota exhaustion detection."""

import pytest
from scout.llm import QuotaExhaustedError, invoke_structured_llm
from unittest.mock import Mock
from pydantic import BaseModel


class SimpleSchema(BaseModel):
    """Simple test schema."""
    value: str


def test_quota_error_detection_429_with_quota():
    """Test that 429 errors with 'quota' trigger QuotaExhaustedError."""
    
    mock_llm = Mock()
    mock_llm.invoke.side_effect = Exception(
        "429 RESOURCE_EXHAUSTED: You exceeded your current quota"
    )
    
    with pytest.raises(QuotaExhaustedError) as exc_info:
        invoke_structured_llm(mock_llm, "test prompt")
    
    assert "quota" in str(exc_info.value).lower()


def test_quota_error_detection_per_day():
    """Test that errors mentioning 'per day' trigger QuotaExhaustedError."""
    
    mock_llm = Mock()
    mock_llm.invoke.side_effect = Exception(
        "429 error: requests per day limit exceeded"
    )
    
    with pytest.raises(QuotaExhaustedError) as exc_info:
        invoke_structured_llm(mock_llm, "test prompt")
    
    assert "quota" in str(exc_info.value).lower()


def test_quota_error_detection_resource_exhausted():
    """Test that RESOURCE_EXHAUSTED with quota triggers QuotaExhaustedError."""
    
    mock_llm = Mock()
    mock_llm.invoke.side_effect = Exception(
        "RESOURCE_EXHAUSTED: quota exceeded for metric"
    )
    
    with pytest.raises(QuotaExhaustedError) as exc_info:
        invoke_structured_llm(mock_llm, "test prompt")
    
    assert "quota" in str(exc_info.value).lower()


def test_quota_error_no_retry():
    """Test that quota errors do not retry."""
    
    mock_llm = Mock()
    mock_llm.invoke.side_effect = Exception(
        "429 error: daily quota exceeded"
    )
    
    with pytest.raises(QuotaExhaustedError):
        invoke_structured_llm(mock_llm, "test prompt", max_retries=5)
    
    # Should only call once, no retries
    assert mock_llm.invoke.call_count == 1


def test_regular_429_does_retry():
    """Test that regular 429 errors (not quota) do retry."""
    
    mock_llm = Mock()
    # First two calls fail with rate limit, third succeeds
    mock_llm.invoke.side_effect = [
        Exception("429 rate limit error"),
        Exception("429 rate limit error"),
        SimpleSchema(value="success"),
    ]
    
    result, error = invoke_structured_llm(mock_llm, "test prompt", max_retries=2)
    
    assert result is not None
    assert result.value == "success"
    assert error is None
    # Should have retried
    assert mock_llm.invoke.call_count == 3


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
