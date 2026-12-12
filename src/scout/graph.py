"""LangGraph StateGraph definition with conditional routing."""

from typing import Literal
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from scout.state import GraphState
from scout.nodes import intake_node, clarify_node, plan_node, fetch_node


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


def build_graph() -> StateGraph:
    """
    Build the LangGraph StateGraph.
    
    Flow for Phase 1:
    START -> intake -> clarify? -> plan -> fetch -> END
    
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
    
    # plan -> fetch -> END
    graph.add_edge("plan", "fetch")
    graph.add_edge("fetch", END)
    
    # Compile with checkpointer for interrupt/resume support
    checkpointer = MemorySaver()
    return graph.compile(checkpointer=checkpointer)
