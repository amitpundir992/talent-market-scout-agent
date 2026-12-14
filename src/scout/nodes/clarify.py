"""Clarify node: ask clarifying questions if needed, using interrupt()."""

from langgraph.types import interrupt
from scout.state import GraphState
from scout.schemas import ClarifyDecision
from scout.llm import get_structured_llm
from scout.prompts import CLARIFY_SYSTEM, CLARIFY_PROMPT


def clarify_node(state: GraphState) -> dict:
    """
    Decide if clarification is needed and ask questions if so.
    
    Uses interrupt() to pause execution and wait for user input.
    When resumed with Command(resume=...), the interrupt() returns the answers.
    
    Args:
        state: Current graph state
    
    Returns:
        Updates: needs_clarification, questions, answers (from resume), run_notes
    """
    
    raw_request = state["raw_request"]
    parsed_request = state["parsed_request"]
    
    # Decide if clarification is needed
    llm, fallback = get_structured_llm(ClarifyDecision, temperature=0.0)
    
    prompt = CLARIFY_PROMPT.format(
        raw_request=raw_request,
        parsed_request=parsed_request,
    )
    
    decision: ClarifyDecision = llm.invoke([
        {"role": "system", "content": CLARIFY_SYSTEM},
        {"role": "user", "content": prompt},
    ])
    
    if decision.is_clear:
        # No clarification needed, proceed
        return {
            "needs_clarification": False,
            "questions": [],
            "run_notes": [f"Request is clear: {decision.reasoning}"],
            "llm_calls": 1,  # 1 call to check clarity
        }
    
    # Clarification needed - interrupt and wait for user
    questions = decision.questions[:3]  # Max 3 questions
    
    # Interrupt execution and wait for answers
    # The answers will be provided when resuming with Command(resume=...)
    # interrupt() returns the resume value when the graph is resumed
    answers = interrupt({
        "type": "clarification_needed",
        "questions": questions,
        "reasoning": decision.reasoning,
    })
    
    # When resumed, answers is the value from Command(resume=...)
    # This line only executes after resume
    return {
        "needs_clarification": True,
        "questions": questions,
        "answers": answers or {},
        "run_notes": [
            f"Clarification complete. Received {len(answers)} answer(s)." if answers else "No answers provided."
        ],
        "llm_calls": 1,  # 1 call to check clarity
    }
