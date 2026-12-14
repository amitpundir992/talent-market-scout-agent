"""Intake node: parse the raw request into structured fields."""

from scout.state import GraphState
from scout.schemas import ParsedRequest
from scout.llm import get_structured_llm
from scout.prompts import INTAKE_SYSTEM, INTAKE_PROMPT


def intake_node(state: GraphState) -> dict:
    """
    Parse the raw hiring request into structured fields.
    
    Args:
        state: Current graph state with raw_request
    
    Returns:
        Updates: parsed_request, retry_count=0, run_notes
    """
    
    raw_request = state["raw_request"]
    
    # Use LLM with structured output to parse the request
    llm, fallback = get_structured_llm(ParsedRequest, temperature=0.0)
    
    prompt = INTAKE_PROMPT.format(raw_request=raw_request)
    parsed: ParsedRequest = llm.invoke([
        {"role": "system", "content": INTAKE_SYSTEM},
        {"role": "user", "content": prompt},
    ])
    
    return {
        "parsed_request": parsed.model_dump(),
        "retry_count": 0,
        "run_notes": [f"Parsed request: {parsed.role} in {parsed.location} ({parsed.country})"],
        "postings": [],  # Initialize empty
        "posting_facts": [],  # Initialize empty
        "fetch_notes": [],  # Initialize empty
        "answers": {},  # Initialize empty
        "llm_calls": 1,  # 1 call to parse request
    }
