"""Test that validates coverage gap filling when model emits partial calls."""

import pytest
from unittest.mock import Mock, patch
from scout.nodes.fetch import fetch_node


def test_model_emits_2_of_6_planned_calls():
    """
    Requirement: When a fake model emits only 2 of 6 planned calls,
    assert the gap is filled and recorded in fetch_notes.
    
    This is the exact scenario from the requirements:
    - 3 queries × 2 pages = 6 expected calls
    - Model emits only 2 calls
    - Gap filler should execute the remaining 4
    - All gaps should be recorded in fetch_notes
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
    mock_model_response_round2.tool_calls = []  # Model stops
    
    # Mock search_jobs tool to return unique results per call
    call_log = []
    
    def fake_search_jobs(args):
        call_info = f"{args['what']}/{args['where']}/page{args['page']}"
        call_log.append(call_info)
        return {
            "results": [
                {
                    "id": f"job_{len(call_log)}",  # Unique ID per call
                    "title": args["what"],
                    "description": f"Test job {len(call_log)}",
                    "company": {"display_name": f"TestCo{len(call_log)}"},
                    "location": {"display_name": args["where"]},
                }
            ],
            "count": 10,
        }
    
    with patch("scout.nodes.fetch.get_llm") as mock_get_llm, \
         patch("scout.nodes.fetch.search_jobs") as mock_search_tool, \
         patch("scout.nodes.fetch.time.sleep"):  # Skip delays
        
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
    
    # ASSERTIONS
    
    # 1. Check that 6 API calls were made (2 by model + 4 gap fills)
    assert len(call_log) == 6, f"Expected 6 total API calls, got {len(call_log)}: {call_log}"
    
    # 2. Verify all 6 expected (query, page) pairs were executed
    expected_calls = {
        "Data Analyst/Boston/page1",
        "Data Analyst/Boston/page2",
        "Business Analyst/Boston/page1",
        "Business Analyst/Boston/page2",
        "Analytics Associate/Boston/page1",
        "Analytics Associate/Boston/page2",
    }
    actual_calls = set(call_log)
    assert actual_calls == expected_calls, f"Missing or unexpected calls. Expected: {expected_calls}, Got: {actual_calls}"
    
    # 3. Check fetch_notes for coverage gap detection
    fetch_notes = result["fetch_notes"]
    
    gap_detection = [n for n in fetch_notes if "Coverage gap detected:" in n]
    assert len(gap_detection) == 1, f"Expected 1 coverage gap detection, got {len(gap_detection)}"
    assert "4 of 6 calls missing" in gap_detection[0], f"Expected '4 of 6 calls missing', got: {gap_detection[0]}"
    
    # 4. Check that 4 gap-fill calls were recorded
    gap_fills = [n for n in fetch_notes if "Coverage gap fill:" in n]
    assert len(gap_fills) == 4, f"Expected 4 gap-fill calls recorded, got {len(gap_fills)}"
    
    # 5. Verify 100% coverage in summary
    summary = result["run_notes"][0]
    assert "coverage: 6/6 = 100%" in summary, f"Expected 100% coverage, got: {summary}"
    
    # 6. Check that we got 6 unique postings (1 per call, no duplicates)
    assert len(result["postings"]) == 6, f"Expected 6 unique postings, got {len(result['postings'])}"
    
    # 7. Verify the order: model calls first, then gap fills
    model_calls = [n for n in fetch_notes if "🔧 Tool call:" in n and "Coverage gap" not in n]
    assert len(model_calls) == 2, f"Expected 2 model tool calls recorded, got {len(model_calls)}"
    
    print("\n✓ All assertions passed:")
    print(f"  - Model emitted 2 calls")
    print(f"  - Gap filler executed 4 missing calls")
    print(f"  - All 6 expected (query, page) pairs covered")
    print(f"  - Coverage: 100%")
    print(f"  - Fetch notes correctly recorded the gap")


def test_no_gap_when_model_completes_full_plan():
    """
    Verify that when model emits all planned calls, no gap-fill occurs.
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
    
    # Model emits all 2 calls
    mock_model_response = Mock()
    mock_model_response.tool_calls = [
        {"id": "call_1", "args": {"what": "Data Analyst", "where": "NYC", "country": "us", "page": 1}},
        {"id": "call_2", "args": {"what": "Data Analyst", "where": "NYC", "country": "us", "page": 2}},
    ]
    
    mock_model_done = Mock()
    mock_model_done.tool_calls = []
    
    call_log = []
    
    def fake_search_jobs(args):
        call_log.append(f"{args['what']}/{args['where']}/page{args['page']}")
        return {"results": [{"id": f"job_{len(call_log)}", "title": "Test"}], "count": 10}
    
    with patch("scout.nodes.fetch.get_llm") as mock_get_llm, \
         patch("scout.nodes.fetch.search_jobs") as mock_search_tool, \
         patch("scout.nodes.fetch.time.sleep"):
        
        mock_llm = Mock()
        mock_llm_with_tools = Mock()
        mock_llm.bind_tools.return_value = mock_llm_with_tools
        mock_llm_with_tools.invoke.side_effect = [mock_model_response, mock_model_done]
        mock_get_llm.return_value = mock_llm
        
        mock_search_tool.invoke.side_effect = fake_search_jobs
        
        result = fetch_node(state)
    
    fetch_notes = result["fetch_notes"]
    
    # No coverage gap should be detected
    gap_detection = [n for n in fetch_notes if "Coverage gap detected:" in n]
    assert len(gap_detection) == 0, f"Did not expect coverage gap, got: {gap_detection}"
    
    # No gap-fill calls
    gap_fills = [n for n in fetch_notes if "Coverage gap fill:" in n]
    assert len(gap_fills) == 0, f"Did not expect gap-fill calls, got {len(gap_fills)}"
    
    # 100% coverage
    summary = result["run_notes"][0]
    assert "coverage: 2/2 = 100%" in summary
    
    # Exactly 2 calls made
    assert len(call_log) == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
