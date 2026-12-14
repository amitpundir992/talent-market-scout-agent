"""LangGraph StateGraph definition with conditional routing."""

from typing import Literal
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from scout.state import GraphState
from scout.nodes import intake_node, clarify_node, plan_node, fetch_node
from scout.nodes.analyse import analyse_node
from scout.nodes.merge import merge_node
from scout.nodes.broaden import broaden_node
from scout.nodes.brief import brief_node
from scout.config import MIN_POSTINGS, MIN_RELEVANT


def should_clarify(state: GraphState) -> Literal["clarify", "plan"]:
    """
    Conditional edge: decide if clarification is needed.
    
    If we already have answers or the request is clear, skip to planning.
    Otherwise, go to clarify node.
    """
    # If already clarified (has answers), skip clarification
    if state.get("answers"):
        return "plan"
    
    # If explicitly marked as not needing clarification, skip
    if state.get("needs_clarification") is False:
        return "plan"
    
    # Default: check if clarification might be needed
    # For Phase 1, we'll always try clarify node and let it decide
    return "clarify"


def should_continue_after_clarify(state: GraphState) -> Literal["plan", "__end__"]:
    """
    After clarify node, decide whether to proceed to planning.
    
    This is a simple pass-through for Phase 1.
    In Phase 2, we might add validation logic here.
    """
    return "plan"


def route_after_fetch(state: GraphState) -> Literal["analyse", "broaden"]:
    """
    Route after fetch node.
    
    Decision:
    - Enough postings (>= MIN_POSTINGS) → "analyse"
    - Too few postings and retry_count < 2 → "broaden"
    - Too few postings and retry_count >= 2 → "analyse" (thin data)
    
    Rationale: We check raw posting count here because relevance is unknown
    until after analysis. If we don't have enough raw postings, broaden the
    search before spending LLM calls on analysis.
    """
    postings = state.get("postings", [])
    retry_count = state.get("retry_count", 0)
    
    n_postings = len(postings)
    
    if n_postings >= MIN_POSTINGS:
        return "analyse"
    elif retry_count < 2:
        return "broaden"
    else:
        # Give up after 2 retries, proceed with thin data
        return "analyse"


def route_after_merge(state: GraphState) -> Literal["brief", "broaden"]:
    """
    Route after merge node.
    
    Decision:
    - Enough relevant postings (>= MIN_RELEVANT) → "brief" (generate brief)
    - Too few relevant and retry_count < 2 → "broaden"
    - Too few relevant and retry_count >= 2 → "brief" (thin data)
    
    Rationale: NOW we know relevance, so we can check if we have enough
    relevant postings. If not, broaden and re-fetch/re-analyse.
    """
    analysis = state.get("analysis", {})
    retry_count = state.get("retry_count", 0)
    
    n_relevant = analysis.get("n_relevant", 0)
    
    if n_relevant >= MIN_RELEVANT:
        return "brief"
    elif retry_count < 2:
        return "broaden"
    else:
        # Give up after 2 retries, proceed with thin data
        return "brief"


def build_graph() -> StateGraph:
    """
    Build the LangGraph StateGraph.
    
    Flow for Phase 2B-2:
    START -> intake -> clarify? -> plan -> fetch -> (route) 
       -> analyse_batch -> merge -> (route)
       -> broaden? (loop back to fetch) -> brief -> END
    
    Routing points:
    1. After fetch: check if we have enough postings (>= MIN_POSTINGS)
       - If yes → analyse
       - If no and retry_count < 2 → broaden → fetch again
       - If no and retry_count >= 2 → analyse with thin data
    
    2. After merge: check if we have enough RELEVANT postings (>= MIN_RELEVANT)
       - If yes → brief (generate brief)
       - If no and retry_count < 2 → broaden → fetch → analyse again
       - If no and retry_count >= 2 → brief (thin data)
    
    Returns:
        Compiled StateGraph with MemorySaver checkpointer
    """
    
    # Create graph
    graph = StateGraph(GraphState)
    
    # Add nodes
    graph.add_node("intake", intake_node)
    graph.add_node("clarify", clarify_node)
    graph.add_node("plan", plan_node)
    graph.add_node("fetch", fetch_node)
    graph.add_node("analyse", analyse_node)
    graph.add_node("merge", merge_node)
    graph.add_node("broaden", broaden_node)
    graph.add_node("brief", brief_node)
    
    # Add edges
    graph.add_edge(START, "intake")
    
    # Conditional: intake -> clarify or plan
    graph.add_conditional_edges(
        "intake",
        should_clarify,
        {
            "clarify": "clarify",
            "plan": "plan",
        }
    )
    
    # After clarify, go to plan
    graph.add_conditional_edges(
        "clarify",
        should_continue_after_clarify,
        {
            "plan": "plan",
            "__end__": END,
        }
    )
    
    # plan -> fetch
    graph.add_edge("plan", "fetch")
    
    # Conditional: fetch -> analyse or broaden
    # (broaden loops back to fetch)
    graph.add_conditional_edges(
        "fetch",
        route_after_fetch,
        {
            "analyse": "analyse",
            "broaden": "broaden",
        }
    )
    
    # broaden -> plan (re-plan with broader constraints) -> fetch
    graph.add_edge("broaden", "plan")
    
    # analyse -> merge
    graph.add_edge("analyse", "merge")
    
    # Conditional: merge -> brief or broaden
    graph.add_conditional_edges(
        "merge",
        route_after_merge,
        {
            "brief": "brief",
            "broaden": "broaden",
        }
    )
    
    # brief -> END
    graph.add_edge("brief", END)
    
    # Compile with checkpointer for interrupt/resume support
    checkpointer = MemorySaver()
    return graph.compile(checkpointer=checkpointer)

