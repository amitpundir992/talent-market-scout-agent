"""Tests for analyse node with fake LLMs.

Tests:
- Batching count (230 postings → 10 batches)
- Omitted postings handling
- Failed batch handling
- Routing outcomes
"""

import pytest
from unittest.mock import Mock, patch
from scout.schemas import BatchFacts, PostingFacts
from scout.config import ANALYSE_BATCH_SIZE


class TestAnalyseBatching:
    """Test that batching works correctly."""
    
    def test_batching_with_230_postings(self):
        """230 postings should create 10 batches (9×25 + 1×5)."""
        # Create 230 fake postings
        postings = [{"id": f"post-{i}", "title": f"Title {i}"} for i in range(230)]
        
        # Count how many batches would be created
        n_batches = (len(postings) + ANALYSE_BATCH_SIZE - 1) // ANALYSE_BATCH_SIZE
        
        assert n_batches == 10
        
        # Verify batch sizes
        batches = []
        for i in range(0, len(postings), ANALYSE_BATCH_SIZE):
            batch = postings[i:i + ANALYSE_BATCH_SIZE]
            batches.append(batch)
        
        assert len(batches) == 10
        assert len(batches[0]) == 25
        assert len(batches[8]) == 25
        assert len(batches[9]) == 5  # Last batch has remainder
    
    def test_batching_with_exact_multiple(self):
        """50 postings (2×25) should create exactly 2 batches."""
        postings = [{"id": f"post-{i}"} for i in range(50)]
        n_batches = (len(postings) + ANALYSE_BATCH_SIZE - 1) // ANALYSE_BATCH_SIZE
        assert n_batches == 2
    
    def test_batching_with_fewer_than_batch_size(self):
        """10 postings should create 1 batch."""
        postings = [{"id": f"post-{i}"} for i in range(10)]
        n_batches = (len(postings) + ANALYSE_BATCH_SIZE - 1) // ANALYSE_BATCH_SIZE
        assert n_batches == 1


class TestAnalyseBatchNode:
    """Test the analyse_batch function with mocked LLM."""
    
    @patch("scout.nodes.analyse.get_structured_llm")
    @patch("scout.nodes.analyse.invoke_structured_llm")
    def test_successful_batch_analysis(self, mock_invoke, mock_get_llm):
        """Test successful batch analysis."""
        from scout.nodes.analyse import analyse_batch
        
        # Mock LLM to return valid BatchFacts
        mock_facts = BatchFacts(
            facts=[
                PostingFacts(
                    posting_id="post-1",
                    is_relevant=True,
                    relevance_reason=None,
                    normalized_title="Data Analyst",
                    seniority="mid",
                    skills=["Python", "SQL", "Tableau"],
                ),
                PostingFacts(
                    posting_id="post-2",
                    is_relevant=False,
                    relevance_reason="Senior role, not mid-level",
                    normalized_title="Senior Data Scientist",
                    seniority="senior",
                    skills=["Python", "Machine Learning"],
                ),
            ]
        )
        
        mock_invoke.return_value = (mock_facts, None)
        mock_get_llm.return_value = (Mock(), None)
        
        batch = [
            {"id": "post-1", "title": "Data Analyst", "description": "Analyze data"},
            {"id": "post-2", "title": "Senior Data Scientist", "description": "Build models"},
        ]
        request = {"role": "Data Analyst", "seniority": "mid"}
        
        result = analyse_batch(
            batch=batch,
            request=request,
            batch_index=0,
            total_batches=1,
        )
        
        assert "posting_facts" in result
        assert len(result["posting_facts"]) == 2
        assert result["posting_facts"][0]["posting_id"] == "post-1"
        assert result["posting_facts"][0]["is_relevant"] is True
        assert result["posting_facts"][1]["is_relevant"] is False
    
    @patch("scout.nodes.analyse.get_structured_llm")
    @patch("scout.nodes.analyse.invoke_structured_llm")
    def test_model_omits_posting(self, mock_invoke, mock_get_llm):
        """Test handling when model omits a posting."""
        from scout.nodes.analyse import analyse_batch
        
        # Mock LLM to return only 1 fact instead of 2
        mock_facts = BatchFacts(
            facts=[
                PostingFacts(
                    posting_id="post-1",
                    is_relevant=True,
                    relevance_reason=None,
                    normalized_title="Data Analyst",
                    seniority="mid",
                    skills=["Python", "SQL"],
                ),
                # post-2 is omitted
            ]
        )
        
        mock_invoke.return_value = (mock_facts, None)
        mock_get_llm.return_value = (Mock(), None)
        
        batch = [
            {"id": "post-1", "title": "Data Analyst", "description": "Analyze data"},
            {"id": "post-2", "title": "Data Engineer", "description": "Build pipelines"},
        ]
        request = {"role": "Data Analyst", "seniority": "mid"}
        
        result = analyse_batch(
            batch=batch,
            request=request,
            batch_index=0,
            total_batches=1,
        )
        
        assert len(result["posting_facts"]) == 2
        assert result["posting_facts"][0]["posting_id"] == "post-1"
        assert result["posting_facts"][0]["is_relevant"] is True
        
        # Second posting should be marked as omitted
        assert result["posting_facts"][1]["posting_id"] == "post-2"
        assert result["posting_facts"][1]["is_relevant"] is None
        assert "omitted" in result["posting_facts"][1]["relevance_reason"].lower()
        
        # run_notes should mention the omission
        assert any("omitted" in note.lower() for note in result["run_notes"])
    
    @patch("scout.nodes.analyse.get_structured_llm")
    @patch("scout.nodes.analyse.invoke_structured_llm")
    def test_failed_batch(self, mock_invoke, mock_get_llm):
        """Test handling when batch fails."""
        from scout.nodes.analyse import analyse_batch
        
        # Mock LLM to return an error
        mock_invoke.return_value = (None, "LLM error: rate limit exceeded")
        mock_get_llm.return_value = (Mock(), None)
        
        batch = [
            {"id": "post-1", "title": "Data Analyst", "description": "Analyze data"},
            {"id": "post-2", "title": "Data Engineer", "description": "Build pipelines"},
        ]
        request = {"role": "Data Analyst", "seniority": "mid"}
        
        result = analyse_batch(
            batch=batch,
            request=request,
            batch_index=0,
            total_batches=1,
        )
        
        # All postings should be marked as failed
        assert len(result["posting_facts"]) == 2
        assert result["posting_facts"][0]["is_relevant"] is None
        assert result["posting_facts"][1]["is_relevant"] is None
        assert "failed" in result["posting_facts"][0]["relevance_reason"].lower()
        
        # run_notes should mention the failure
        assert any("failed" in note.lower() for note in result["run_notes"])


class TestBroadenNode:
    """Test the broaden node."""
    
    def test_first_retry_adds_title_variants(self):
        """First retry should add title variants."""
        from scout.nodes.broaden import broaden_node
        
        state = {
            "retry_count": 0,
            "parsed_request": {"role": "data analyst", "seniority": "mid"},
            "search_plan": {
                "queries": [{"what": "data analyst", "where": "bangalore"}],
                "max_pages": 2,
            },
        }
        
        result = broaden_node(state)
        
        assert result["retry_count"] == 1
        
        # Should have added variant queries
        new_queries = result["search_plan"]["queries"]
        assert len(new_queries) > 1
        
        # run_notes should mention variants
        assert any("variant" in note.lower() for note in result["run_notes"])
    
    def test_second_retry_widens_time_window(self):
        """Second retry should widen max_days_old."""
        from scout.nodes.broaden import broaden_node
        
        state = {
            "retry_count": 1,
            "parsed_request": {"role": "data analyst", "seniority": "mid"},
            "search_plan": {
                "queries": [{"what": "data analyst", "where": "bangalore"}],
                "max_pages": 2,
                "max_days_old": 30,
            },
        }
        
        result = broaden_node(state)
        
        assert result["retry_count"] == 2
        assert result["search_plan"]["max_days_old"] == 90
        
        # run_notes should mention time window
        assert any("days" in note.lower() for note in result["run_notes"])
    
    def test_stops_at_max_retries(self):
        """Should stop broadening after retry_count=2."""
        from scout.nodes.broaden import broaden_node
        
        state = {
            "retry_count": 2,
            "parsed_request": {"role": "data analyst", "seniority": None},
            "search_plan": {
                "queries": [{"what": "data analyst", "where": "bangalore"}],
                "max_pages": 2,
                "max_days_old": 90,
            },
        }
        
        result = broaden_node(state)
        
        assert result["retry_count"] == 3
        
        # run_notes should mention no further relaxations
        assert any("no further" in note.lower() for note in result["run_notes"])
