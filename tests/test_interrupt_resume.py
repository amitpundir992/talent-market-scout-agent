"""Test interrupt and resume functionality with mocked LLM and Adzuna."""

import pytest
from unittest.mock import Mock, patch
from langgraph.types import Command

from scout.graph import build_graph
from scout.schemas import ParsedRequest, ClarifyDecision, SearchPlan, SearchQuery, RoleProfile


# ============================================================================
# Mock Data
# ============================================================================

MOCK_PARSED_REQUEST = ParsedRequest(
    role="Engineer",
    location="Texas",
    country="us",
    currency="USD",
)

MOCK_CLARIFY_DECISION = ClarifyDecision(
    is_clear=False,
    questions=[
        "What specific engineering domain are you hiring for (e.g., Software, Mechanical, Civil, Electrical)?",
        "Which city or metro area in Texas?",
        "What seniority level (Junior, Mid, Senior, Lead)?",
    ],
    reasoning="The role 'Engineer' is extremely broad and lacks a technical domain, 'Texas' is a large state requiring a more specific location for accurate market rates, and the seniority level is not specified.",
)

MOCK_SEARCH_PLAN = SearchPlan(
    queries=[
        SearchQuery(what="software engineer", where="austin"),
        SearchQuery(what="software developer", where="austin"),
    ],
    max_pages=1,
    reasoning="Focusing on Software Engineering in Austin based on clarifications",
)

MOCK_ROLE_PROFILE = RoleProfile(
    core_title_patterns=[
        "Software Engineer",
        "Senior Software Engineer",
        "Backend Engineer",
        "Full Stack Engineer",
    ],
    exclude_title_terms=[
        "scientist",
        "analyst",
        "manager",
    ],
    role_definition="Software engineers design, develop, and maintain software systems.",
)

MOCK_ADZUNA_RESULTS = {
    "results": [
        {
            "id": "12345",
            "title": "Software Engineer",
            "company": {"display_name": "Tech Corp"},
            "location": {"display_name": "Austin, TX"},
            "description": "Great opportunity...",
            "salary_min": 90000,
            "salary_max": 120000,
            "created": "2026-12-01T00:00:00Z",
        }
    ],
    "count": 50,
}


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture(autouse=True)
def set_fetch_delay_zero():
    """Set ADZUNA_FETCH_DELAY to 0 for tests to run quickly."""
    with patch("scout.config.ADZUNA_FETCH_DELAY", 0):
        yield


@pytest.fixture
def mock_llm():
    """Mock LLM that returns structured outputs."""
    with patch("scout.nodes.intake.get_structured_llm") as mock_intake_llm, \
         patch("scout.nodes.clarify.get_structured_llm") as mock_clarify_llm, \
         patch("scout.nodes.plan.get_structured_llm") as mock_plan_llm, \
         patch("scout.nodes.analyse.invoke_structured_llm") as mock_analyse_invoke, \
         patch("scout.nodes.brief.invoke_structured_llm") as mock_brief_invoke, \
         patch("scout.llm.get_llm") as mock_base_llm:
        
        # Mock intake node LLM
        intake_mock = Mock()
        intake_mock.invoke.return_value = MOCK_PARSED_REQUEST
        mock_intake_llm.return_value = (intake_mock, None)
        
        # Mock clarify node LLM
        clarify_mock = Mock()
        clarify_mock.invoke.return_value = MOCK_CLARIFY_DECISION
        mock_clarify_llm.return_value = (clarify_mock, None)
        
        # Mock plan node LLM - returns SearchPlan first, then RoleProfile, cycle repeats
        plan_mock = Mock()
        # Use itertools.cycle to repeat the sequence indefinitely
        from itertools import cycle
        plan_responses = cycle([MOCK_SEARCH_PLAN, MOCK_ROLE_PROFILE])
        plan_mock.invoke.side_effect = lambda *args, **kwargs: next(plan_responses)
        mock_plan_llm.return_value = (plan_mock, None)
        
        # Mock analyse node's invoke_structured_llm
        # Return a BatchFacts with one fact per posting in the batch
        def mock_analyse_invoke_fn(llm, prompt, fallback_llm=None, max_retries=2):
            # Extract posting IDs from the prompt to generate matching facts
            # For simplicity, return a minimal valid BatchFacts
            from scout.schemas import BatchFacts, PostingFacts
            facts = [
                PostingFacts(
                    posting_id="12345",
                    is_relevant=True,
                    relevance_reason=None,
                    normalized_title="Software Engineer",
                    seniority="mid",
                    skills=["Python", "SQL"],
                )
            ]
            return BatchFacts(facts=facts), None
        
        mock_analyse_invoke.side_effect = mock_analyse_invoke_fn
        
        # Mock brief node's invoke_structured_llm
        def mock_brief_invoke_fn(llm, prompt, fallback_llm=None, max_retries=2):
            from scout.schemas import Brief, Insight, Recommendations, HiringOutlook, RunNotes
            brief = Brief(
                summary="Mock market brief",
                insights=[
                    Insight(
                        statement="Moderate demand",
                        confidence="Medium",
                        n_postings=1,
                        evidence="Based on 1 posting"
                    )
                ],
                recommendations=Recommendations(
                    job_title="Software Engineer",
                    salary_band="Limited pay data",
                    top_skills=["Python", "SQL"]
                ),
                hiring_outlook=HiringOutlook(
                    verdict="Favourable",
                    one_line_reason="Low demand with 1 posting"
                ),
                run_notes=RunNotes(
                    questions_asked=[],
                    answers_given={},
                    postings_analyzed=1,
                    assumptions=[],
                    fetch_issues=[]
                )
            )
            return brief, None
        
        mock_brief_invoke.side_effect = mock_brief_invoke_fn
        
        # Mock base LLM
        base_llm_instance = Mock()
        mock_base_llm.return_value = base_llm_instance
        
        yield {
            'intake': mock_intake_llm,
            'clarify': mock_clarify_llm,
            'plan': mock_plan_llm,
            'analyse_invoke': mock_analyse_invoke,
            'brief_invoke': mock_brief_invoke,
            'base': mock_base_llm,
        }


@pytest.fixture
def mock_adzuna():
    """Mock Adzuna API calls."""
    with patch("scout.tools.adzuna.search_jobs") as mock_search:
        # Mock the tool's invoke method
        mock_search.invoke = Mock(return_value=MOCK_ADZUNA_RESULTS)
        yield mock_search


# ============================================================================
# Tests
# ============================================================================

def test_interrupt_on_unclear_request(mock_llm, mock_adzuna):
    """Test that the graph interrupts when request needs clarification."""
    
    # Build graph
    graph = build_graph()
    
    # Initial state
    initial_state = {
        "raw_request": "Engineer, Texas",
    }
    
    config = {
        "configurable": {
            "thread_id": "test-interrupt-thread",
        }
    }
    
    # Run graph - should interrupt at clarify node
    result = graph.invoke(initial_state, config)
    
    # Check that we got an interrupt
    assert "__interrupt__" in result, "Should return __interrupt__ key"
    
    interrupt_data = result["__interrupt__"]
    assert len(interrupt_data) > 0, "Should have interrupt data"
    
    # Get the interrupt value
    interrupt_value = interrupt_data[0].value
    assert "questions" in interrupt_value, "Interrupt should contain questions"
    
    questions = interrupt_value["questions"]
    assert len(questions) >= 1 and len(questions) <= 3, "Should have 1-3 questions"
    assert any("engineering domain" in q.lower() or "discipline" in q.lower() for q in questions), \
        "Should ask about engineering domain"
    
    # Verify state before resume
    snapshot = graph.get_state(config)
    assert "parsed_request" in snapshot.values
    assert snapshot.values["parsed_request"]["role"] == "Engineer"
    assert snapshot.values["parsed_request"]["location"] == "Texas"


def test_resume_with_command(mock_llm, mock_adzuna):
    """Test that the graph resumes correctly when using Command(resume=...)."""
    
    # Build graph
    graph = build_graph()
    
    # Initial state
    initial_state = {
        "raw_request": "Engineer, Texas",
    }
    
    config = {
        "configurable": {
            "thread_id": "test-resume-thread",
        }
    }
    
    # Step 1: Run until interrupt
    result = graph.invoke(initial_state, config)
    
    # Verify we interrupted
    assert "__interrupt__" in result, "Should interrupt"
    
    interrupt_value = result["__interrupt__"][0].value
    questions = interrupt_value["questions"]
    
    # Step 2: Provide answers by index
    answers = {
        "1": "Software",
        "2": "Austin",
        "3": "Senior",
    }
    
    # Step 3: Resume execution using Command(resume=...)
    result = graph.invoke(Command(resume=answers), config)
    
    # Step 4: Verify final state
    snapshot = graph.get_state(config)
    final_state = snapshot.values
    
    # Verify answers were stored by clarify node
    assert "answers" in final_state, "Answers should be in state"
    assert final_state["answers"] == answers, "Answers should match what we provided"
    
    # Verify we have a search plan
    assert "search_plan" in final_state, "Should have search plan"
    
    # Verify we have postings
    assert "postings" in final_state, "Should have postings"
    assert len(final_state["postings"]) > 0, "Should have fetched at least one posting"
    
    # Verify no more interrupts
    assert not snapshot.next, "Should have no more nodes to execute"


def test_resume_continues_to_fetch(mock_llm, mock_adzuna):
    """Test that after resume, the graph continues through plan and fetch nodes."""
    
    graph = build_graph()
    
    initial_state = {
        "raw_request": "Engineer, Texas",
    }
    
    config = {
        "configurable": {
            "thread_id": "test-fetch-thread",
        }
    }
    
    # Run until interrupt
    result = graph.invoke(initial_state, config)
    assert "__interrupt__" in result
    
    # Provide answers
    answers = {"1": "Software", "2": "Austin", "3": "Senior"}
    
    # Resume and collect events
    events = list(graph.stream(Command(resume=answers), config, stream_mode="updates"))
    node_names = [list(event.keys())[0] for event in events]
    
    # Verify execution path includes plan and fetch
    # The clarify node runs again (to process the resume), then plan, then fetch
    assert "plan" in node_names, "Should execute plan node after resume"
    assert "fetch" in node_names, "Should execute fetch node after resume"
    
    # Verify completion
    final_snapshot = graph.get_state(config)
    assert not final_snapshot.next, "Graph should be complete"
    assert len(final_snapshot.values.get("postings", [])) > 0, "Should have postings"
    
    # Verify clarify node stored the answers
    assert "answers" in final_snapshot.values, "Answers should be in state"
    assert final_snapshot.values["answers"] == answers, "Answers should match"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
