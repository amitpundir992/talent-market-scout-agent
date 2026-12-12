"""Clarify node: ask clarifying questions if needed, using interrupt()."""

from langgraph.types import interrupt, Command
from scout.state import GraphState
from scout.schemas import ClarifyDecision
from scout.llm import get_structured_llm
from scout.prompts import CLARIFY_SYSTEM, CLARIFY_PROMPT


def clarify_node(state: GraphState) -> dict:
    """
    Decide if clarification is needed and ask questions if so.
    
    Uses interrupt() to pause execution and wait for user input.
    When resumed with Command(resume=...), the answers are merged into state.
    
    Args:
        state: Current graph state
    
    Returns:
        Updates: needs_clarification, questions, answers (after resume), run_notes
    """
    
    raw_request = state["raw_request"]
    parsed_request = state["parsed_request"]
    
    # Check if we already have answers (resumed after interrupt)
    if state.get("answers"):
        # Already clarified, proceed
        return {
            "needs_clarification": False,
            "run_notes": [
                f"Clarification complete. Received {len(state['answers'])} answer(s)."
            ],
        }
    
    # Decide if clarification is needed
    llm = get_structured_llm(ClarifyDecision, temperature=0.0)
    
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
        }
    
    # Clarification needed - interrupt and wait for user
    # Store the questions in state
    questions = decision.questions[:3]  # Max 3 questions
    
    # Interrupt execution and wait for answers
    # The answers will be provided when resuming with Command(resume=...)
    answers = interrupt({
        "type": "clarification_needed",
        "questions": questions,
        "reasoning": decision.reasoning,
    })
    
    # When resumed, answers will be a dict[str, str] mapping question -> answer
    return {
        "needs_clarification": True,
        "questions": questions,
        "answers": answers or {},
        "run_notes": [
            f"Asked {len(questions)} clarifying question(s): {decision.reasoning}"
        ],
    }
