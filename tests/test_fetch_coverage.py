"""Tests for fetch node coverage enforcement."""

import pytest
from unittest.mock import Mock, patch
from scout.nodes.fetch import fetch_node


def test_coverage_gap_filled_when_model_emits_partial_calls():
    """
    Test that when the model emits only 2 of 6 planned calls,
    the gap is filled and recorded in fetch_notes.
    """
    
    # State with 3 queries × 2 pages = 6 expected calls
    state = {
        "search_plan": {
            "queries": [
                {"what": "Data Analyst", "where": "Boston"},
                {"what": "Business Analyst", "where": "Boston"},
                {"what": "Analytics Associate", "where": "Boston"},
            ],
            "max_pages": 2,
            "max_days_old": 30,
        },
        "parsed_request": {
            "country": "us",
        },
    }
    
    # Mock the LLM to emit only 2 tool calls (Data Analyst p1-2)
    # and then stop (no more tool_calls)
    mock_model_response_round1 = Mock()
    mock_model_response_round1.tool_calls = [
        {
            "id": "call_1",
            "args": {
                "what": "Data Analyst",
                "where": "Boston",
                "country": "us",
                "page": 1,
            },
        },
        {
            "id": "call_2",
            "args": {
                "what": "Data Analyst",
                "where": "Boston",
                "country": "us",
                "page": 2,
            },
        },
    ]
    
    mock_model_response_round2 = Mock()
    mock_model_response_round2.tool_calls = []  # Model is done
    
    # Mock search_jobs tool to return fake results
    call_counter = [0]  # Mutable counter
    
    def fake_search_jobs(args):
        call_counter[0] += 1
        return {
            "results": [
                {
                    "id": f"job_{call_counter[0]}",  # Unique ID per call
                    "title": args["what"],
                    "description": f"Test job {call_counter[0]}",
                    "company": {"display_name": f"TestCo{call_counter[0]}"},
                    "location": {"display_name": args["where"]},
                }
            ],
            "count": 10,
        }
    
    with patch("scout.nodes.fetch.get_llm") as mock_get_llm, \
         patch("scout.nodes.fetch.search_jobs") as mock_search_tool, \
         patch("scout.nodes.fetch.time.sleep"):  # Skip delays in test
        
        # Setup mock LLM
        mock_llm = Mock()
        mock_llm_with_tools = Mock()
        mock_llm.bind_tools.return_value = mock_llm_with_tools
        mock_llm_with_tools.invoke.side_effect = [
            mock_model_response_round1,
            mock_model_response_round2,
        ]
        mock_get_llm.return_value = mock_llm
        
        # Setup mock search_jobs tool
        mock_search_tool.invoke.side_effect = fake_search_jobs
        
        # Execute fetch_node
        result = fetch_node(state)
    
    # Assertions
    fetch_notes = result["fetch_notes"]
    
    # Check that model made 2 calls
    model_calls = [n for n in fetch_notes if "🔧 Tool call:" in n and "Coverage gap" not in n]
    assert len(model_calls) == 2, f"Expected 2 model calls, got {len(model_calls)}"
    
    # Check that coverage gap was detected
    gap_detection = [n for n in fetch_notes if "Coverage gap detected:" in n]
    assert len(gap_detection) == 1, "Expected coverage gap detection"
    assert "4 of 6 calls missing" in gap_detection[0], f"Expected '4 of 6 calls missing', got: {gap_detection[0]}"
    
    # Check that 4 gap-fill calls were made
    gap_fills = [n for n in fetch_notes if "Coverage gap fill:" in n]
    assert len(gap_fills) == 4, f"Expected 4 gap-fill calls, got {len(gap_fills)}"
    
    # Check that final summary shows 100% coverage
    summary = result["run_notes"][0]
    assert "coverage: 6/6 = 100%" in summary, f"Expected 100% coverage, got: {summary}"
    
    # Check that we got 6 unique postings (1 per call)
    assert len(result["postings"]) == 6, f"Expected 6 postings, got {len(result['postings'])}"


def test_no_coverage_gap_when_model_completes_plan():
    """
    Test that when the model emits all planned calls,
    no gap-fill occurs.
    """
    
    state = {
        "search_plan": {
            "queries": [
                {"what": "Data Analyst", "where": "NYC"},
            ],
            "max_pages": 2,
        },
        "parsed_request": {
            "country": "us",
        },
    }
    
    # Mock the LLM to emit all 2 calls
    mock_model_response = Mock()
    mock_model_response.tool_calls = [
        {
            "id": "call_1",
            "args": {
                "what": "Data Analyst",
                "where": "NYC",
                "country": "us",
                "page": 1,
            },
        },
        {
            "id": "call_2",
            "args": {
                "what": "Data Analyst",
                "where": "NYC",
                "country": "us",
                "page": 2,
            },
        },
    ]
    
    mock_model_done = Mock()
    mock_model_done.tool_calls = []
    
    def fake_search_jobs(args):
        return {
            "results": [{"id": f"job_{args['page']}", "title": "Test"}],
            "count": 10,
        }
    
    with patch("scout.nodes.fetch.get_llm") as mock_get_llm, \
         patch("scout.nodes.fetch.search_jobs") as mock_search_tool, \
         patch("scout.nodes.fetch.time.sleep"):
        
        mock_llm = Mock()
        mock_llm_with_tools = Mock()
        mock_llm.bind_tools.return_value = mock_llm_with_tools
        mock_llm_with_tools.invoke.side_effect = [
            mock_model_response,
            mock_model_done,
        ]
        mock_get_llm.return_value = mock_llm
        
        mock_search_tool.invoke.side_effect = fake_search_jobs
        
        result = fetch_node(state)
    
    fetch_notes = result["fetch_notes"]
    
    # No coverage gap should be detected
    gap_detection = [n for n in fetch_notes if "Coverage gap detected:" in n]
    assert len(gap_detection) == 0, f"Did not expect coverage gap, but got: {gap_detection}"
    
    # No gap-fill calls
    gap_fills = [n for n in fetch_notes if "Coverage gap fill:" in n]
    assert len(gap_fills) == 0, f"Did not expect gap-fill calls, but got {len(gap_fills)}"
    
    # Summary shows 100% coverage
    summary = result["run_notes"][0]
    assert "coverage: 2/2 = 100%" in summary


def test_failed_api_call_recorded_in_fetch_notes():
    """
    Test that a failed API call (429, timeout, 5xx) is recorded
    as FAILED in fetch_notes after retries.
    """
    
    state = {
        "search_plan": {
            "queries": [
                {"what": "Analyst", "where": "SF"},
            ],
            "max_pages": 1,
        },
        "parsed_request": {
            "country": "us",
        },
    }
    
    # Mock the model to emit 1 call
    mock_model_response = Mock()
    mock_model_response.tool_calls = [
        {
            "id": "call_1",
            "args": {
                "what": "Analyst",
                "where": "SF",
                "country": "us",
                "page": 1,
            },
        },
    ]
    
    mock_model_done = Mock()
    mock_model_done.tool_calls = []
    
    # Mock search_jobs to always fail with 429
    def fake_search_jobs_429(args):
        return {"error": "API rate limit: 429 Too Many Requests"}
    
    with patch("scout.nodes.fetch.get_llm") as mock_get_llm, \
         patch("scout.nodes.fetch.search_jobs") as mock_search_tool, \
         patch("scout.nodes.fetch.time.sleep"):  # Skip backoff delays
        
        mock_llm = Mock()
        mock_llm_with_tools = Mock()
        mock_llm.bind_tools.return_value = mock_llm_with_tools
        mock_llm_with_tools.invoke.side_effect = [
            mock_model_response,
            mock_model_done,
        ]
        mock_get_llm.return_value = mock_llm
        
        mock_search_tool.invoke.side_effect = fake_search_jobs_429
        
        result = fetch_node(state)
    
    fetch_notes = result["fetch_notes"]
    
    # Check for retry attempts
    retries = [n for n in fetch_notes if "retrying in" in n]
    assert len(retries) >= 2, f"Expected at least 2 retry attempts, got {len(retries)}"
    
    # Check for FAILED record
    failures = [n for n in fetch_notes if "❌ FAILED:" in n and "Analyst/SF/page1" in n]
    assert len(failures) == 1, f"Expected 1 FAILED record, got {len(failures)}: {failures}"
    assert "429" in failures[0], f"Expected 429 in failure message, got: {failures[0]}"
    
    # Result should have 0 postings
    assert len(result["postings"]) == 0, "Expected 0 postings after failure"
