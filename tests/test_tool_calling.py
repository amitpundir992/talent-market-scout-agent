"""Test tool calling with bind_tools."""

import pytest
from unittest.mock import Mock, patch, MagicMock
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from scout.graph import build_graph
from scout.schemas import ParsedRequest, ClarifyDecision, SearchPlan, SearchQuery, RoleProfile


# ============================================================================
# Mock Data
# ============================================================================

MOCK_PARSED_REQUEST = ParsedRequest(
    role="Data Analyst",
    location="Bangalore",
    country="in",
    currency="INR",
)

MOCK_CLARIFY_DECISION_CLEAR = ClarifyDecision(
    is_clear=True,
    questions=[],
    reasoning="Request is clear and specific",
)

MOCK_SEARCH_PLAN = SearchPlan(
    queries=[
        SearchQuery(what="data analyst", where="bangalore"),
        SearchQuery(what="business analyst", where="bangalore"),
    ],
    max_pages=2,
    reasoning="Searching for Data Analyst roles in Bangalore",
)

MOCK_ROLE_PROFILE = RoleProfile(
    core_title_patterns=[
        "Data Analyst",
        "Senior Data Analyst",
        "BI Analyst",
        "Business Intelligence Analyst",
    ],
    exclude_title_terms=[
        "engineer",
        "scientist",
        "clinical",
    ],
    role_definition="Data analysts analyze data and provide insights for business decisions.",
)

MOCK_ADZUNA_RESULTS = {
    "results": [
        {
            "id": f"100{i}",
            "title": "Data Analyst",
            "company": {"display_name": f"Tech Corp {i}"},
            "location": {"display_name": "Bangalore, Karnataka"},
            "description": f"Looking for a data analyst...{i}",
            "created": "2026-12-01T00:00:00Z",
        }
        for i in range(35)  # Return 35 postings to exceed MIN_POSTINGS (30)
    ],
    "count": 50,
}


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture(autouse=True)
def set_fetch_delay_zero():
    """Set ADZUNA_FETCH_DELAY to 0 for fast tests."""
    with patch("scout.config.ADZUNA_FETCH_DELAY", 0):
        yield


@pytest.fixture
def mock_llm_nodes():
    """Mock LLM for intake, clarify, plan, analyse, and brief nodes."""
    with patch("scout.nodes.intake.get_structured_llm") as mock_intake, \
         patch("scout.nodes.clarify.get_structured_llm") as mock_clarify, \
         patch("scout.nodes.plan.get_structured_llm") as mock_plan, \
         patch("scout.nodes.analyse.invoke_structured_llm") as mock_analyse_invoke, \
         patch("scout.nodes.brief.invoke_structured_llm") as mock_brief_invoke:
        
        # Mock intake
        intake_mock = Mock()
        intake_mock.invoke.return_value = MOCK_PARSED_REQUEST
        mock_intake.return_value = (intake_mock, None)
        
        # Mock clarify
        clarify_mock = Mock()
        clarify_mock.invoke.return_value = MOCK_CLARIFY_DECISION_CLEAR
        mock_clarify.return_value = (clarify_mock, None)
        
        # Mock plan
        plan_mock = Mock()
        from itertools import cycle
        plan_responses = cycle([MOCK_SEARCH_PLAN, MOCK_ROLE_PROFILE])
        plan_mock.invoke.side_effect = lambda *args, **kwargs: next(plan_responses)
        mock_plan.return_value = (plan_mock, None)
        
        # Mock analyse node's invoke_structured_llm
        # Return facts for all 35 postings, all marked as relevant to satisfy MIN_RELEVANT (15)
        def mock_analyse_invoke_fn(llm, prompt, fallback_llm=None, max_retries=2):
            from scout.schemas import BatchFacts, PostingFacts
            facts = [
                PostingFacts(
                    posting_id=f"100{i}",
                    is_relevant=True,
                    relevance_reason=None,
                    normalized_title="Data Analyst",
                    seniority="mid",
                    skills=["SQL", "Python"],
                )
                for i in range(35)
            ]
            return BatchFacts(facts=facts), None
        
        mock_analyse_invoke.side_effect = mock_analyse_invoke_fn
        
        # Mock brief node's invoke_structured_llm
        def mock_brief_invoke_fn(llm, prompt, fallback_llm=None, max_retries=2):
            from scout.schemas import Brief, Insight, Recommendations, HiringOutlook, RunNotes
            brief = Brief(
                summary="Mock market brief for Data Analyst in Bangalore",
                insights=[
                    Insight(
                        statement="High demand for Data Analysts",
                        confidence="High",
                        n_postings=35,
                        evidence="Based on 35 relevant postings"
                    )
                ],
                recommendations=Recommendations(
                    job_title="Data Analyst",
                    salary_band="Limited pay data",
                    top_skills=["SQL", "Python"]
                ),
                hiring_outlook=HiringOutlook(
                    verdict="Competitive",
                    one_line_reason="Moderate demand with 35 postings"
                ),
                run_notes=RunNotes(
                    questions_asked=[],
                    answers_given={},
                    postings_analyzed=35,
                    assumptions=[],
                    fetch_issues=[]
                )
            )
            return brief, None
        
        mock_brief_invoke.side_effect = mock_brief_invoke_fn
        
        yield


@pytest.fixture
def mock_adzuna():
    """Mock Adzuna tool."""
    with patch("scout.nodes.fetch.search_jobs") as mock_search:
        mock_search.invoke = Mock(return_value=MOCK_ADZUNA_RESULTS)
        yield mock_search


def test_model_emits_tool_calls(mock_llm_nodes, mock_adzuna):
    """Test that the model emits tool calls and they are executed."""
    
    # Create a fake LLM that returns tool calls
    fake_llm = MagicMock()
    
    # First call: model returns tool calls
    tool_call_1 = {
        "name": "search_jobs",
        "args": {"what": "data analyst", "where": "bangalore", "country": "in", "page": 1},
        "id": "call_1",
    }
    tool_call_2 = {
        "name": "search_jobs",
        "args": {"what": "data analyst", "where": "bangalore", "country": "in", "page": 2},
        "id": "call_2",
    }
    
    response_1 = AIMessage(content="", tool_calls=[tool_call_1, tool_call_2])
    
    # Second call: model is done
    response_2 = AIMessage(content="DONE", tool_calls=[])
    
    fake_llm.invoke.side_effect = [response_1, response_2]
    
    # Mock bind_tools to return our fake LLM
    fake_llm.bind_tools = Mock(return_value=fake_llm)
    
    # Patch get_llm to return our fake LLM
    with patch("scout.nodes.fetch.get_llm", return_value=fake_llm):
        # Build and run graph
        graph = build_graph()
        
        config = {"configurable": {"thread_id": "test-tool-calls"}}
        
        result = graph.invoke({
            "raw_request": "Data Analyst, Bangalore",
        }, config)
        
        # Verify search_jobs was called with the tool call arguments
        assert mock_adzuna.invoke.call_count >= 2, "Should have called search_jobs at least twice"
        
        # Check the call arguments
        call_args_list = [call[0][0] for call in mock_adzuna.invoke.call_args_list]
        
        # Should have been called with the args from tool calls
        assert any(
            args.get("what") == "data analyst" and 
            args.get("where") == "bangalore" and 
            args.get("page") == 1
            for args in call_args_list
        ), "Should have called with page 1"
        
        assert any(
            args.get("what") == "data analyst" and 
            args.get("where") == "bangalore" and 
            args.get("page") == 2
            for args in call_args_list
        ), "Should have called with page 2"
        
        # Verify fetch_notes contain tool call records
        fetch_notes = result.get("fetch_notes", [])
        tool_call_notes = [note for note in fetch_notes if "Tool call" in note or "🔧" in note]
        assert len(tool_call_notes) >= 2, f"Should have recorded tool calls, got: {tool_call_notes}"


def test_fallback_when_model_emits_zero_tool_calls(mock_llm_nodes, mock_adzuna):
    """Test fallback to deterministic execution when model emits zero tool calls."""
    
    # Create a fake LLM that returns NO tool calls
    fake_llm = MagicMock()
    
    # Model returns no tool calls on first invocation
    response = AIMessage(content="I cannot help with that", tool_calls=[])
    fake_llm.invoke.return_value = response
    fake_llm.bind_tools = Mock(return_value=fake_llm)
    
    # Patch get_llm
    with patch("scout.nodes.fetch.get_llm", return_value=fake_llm):
        # Build and run graph
        graph = build_graph()
        
        config = {"configurable": {"thread_id": "test-fallback-zero"}}
        
        result = graph.invoke({
            "raw_request": "Data Analyst, Bangalore",
        }, config)
        
        # Verify coverage gap fill was used (the deterministic fallback)
        fetch_notes = result.get("fetch_notes", [])
        gap_fill_notes = [note for note in fetch_notes if "coverage gap" in note.lower() or "gap fill" in note.lower()]
        assert len(gap_fill_notes) > 0, f"Should have used coverage gap fill, got {len(fetch_notes)} notes"
        
        # Verify deterministic execution happened
        assert mock_adzuna.invoke.call_count > 0, "Should have called search_jobs via fallback"
        
        # Check that we got postings
        postings = result.get("postings", [])
        assert len(postings) > 0, "Should have fetched postings via fallback"


def test_fallback_when_model_raises_exception(mock_llm_nodes, mock_adzuna):
    """Test fallback when model invocation raises an exception."""
    
    # Create a fake LLM that raises an exception
    fake_llm = MagicMock()
    fake_llm.invoke.side_effect = Exception("Model invocation failed")
    fake_llm.bind_tools = Mock(return_value=fake_llm)
    
    # Patch get_llm
    with patch("scout.nodes.fetch.get_llm", return_value=fake_llm):
        # Build and run graph
        graph = build_graph()
        
        config = {"configurable": {"thread_id": "test-fallback-exception"}}
        
        result = graph.invoke({
            "raw_request": "Data Analyst, Bangalore",
        }, config)
        
        # Verify coverage gap fill was used after exception
        fetch_notes = result.get("fetch_notes", [])
        gap_fill_notes = [note for note in fetch_notes if "coverage gap" in note.lower() or "gap fill" in note.lower()]
        assert len(gap_fill_notes) > 0, "Should have used coverage gap fill after exception"
        
        # Verify we still got results
        postings = result.get("postings", [])
        assert len(postings) > 0, "Should have fetched postings via fallback"


def test_tool_calls_recorded_in_fetch_notes(mock_llm_nodes, mock_adzuna):
    """Test that tool calls are recorded in fetch_notes."""
    
    fake_llm = MagicMock()
    
    tool_call = {
        "name": "search_jobs",
        "args": {"what": "data analyst", "where": "bangalore", "country": "in", "page": 1},
        "id": "call_1",
    }
    
    response_1 = AIMessage(content="", tool_calls=[tool_call])
    response_2 = AIMessage(content="DONE", tool_calls=[])
    
    fake_llm.invoke.side_effect = [response_1, response_2]
    fake_llm.bind_tools = Mock(return_value=fake_llm)
    
    with patch("scout.nodes.fetch.get_llm", return_value=fake_llm):
        graph = build_graph()
        
        config = {"configurable": {"thread_id": "test-tool-notes"}}
        
        result = graph.invoke({
            "raw_request": "Data Analyst, Bangalore",
        }, config)
        
        fetch_notes = result.get("fetch_notes", [])
        
        # Should have a tool call record
        tool_call_note = None
        for note in fetch_notes:
            if "Tool call" in note and "data analyst" in note.lower():
                tool_call_note = note
                break
        
        assert tool_call_note is not None, f"Should record tool call in fetch_notes. Got: {fetch_notes}"
        assert "bangalore" in tool_call_note.lower(), "Tool call note should contain location"
        assert "page=1" in tool_call_note, "Tool call note should contain page number"


def test_max_rounds_limit(mock_llm_nodes, mock_adzuna):
    """Test that the model is limited to max 3 rounds of tool calls."""
    
    fake_llm = MagicMock()
    fake_llm_with_tools = MagicMock()
    
    # Model keeps returning tool calls (would loop forever without limit)
    tool_call = {
        "name": "search_jobs",
        "args": {"what": "data analyst", "where": "bangalore", "country": "in", "page": 1},
        "id": "call_x",
    }
    
    # Return tool calls indefinitely
    fake_llm_with_tools.invoke.return_value = AIMessage(content="", tool_calls=[tool_call])
    fake_llm.bind_tools = Mock(return_value=fake_llm_with_tools)
    
    with patch("scout.nodes.fetch.get_llm", return_value=fake_llm):
        graph = build_graph()
        
        config = {"configurable": {"thread_id": "test-max-rounds"}}
        
        result = graph.invoke({
            "raw_request": "Data Analyst, Bangalore",
        }, config)
        
        # The LLM with tools should have been invoked at most 3 times (max_rounds)
        # We check fake_llm_with_tools, not fake_llm, since only the tool-bound version is used in the loop
        assert fake_llm_with_tools.invoke.call_count <= 3, f"Should limit to 3 rounds, got {fake_llm_with_tools.invoke.call_count}"
        
        # Should still have results
        postings = result.get("postings", [])
        assert len(postings) > 0, "Should have fetched postings"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
