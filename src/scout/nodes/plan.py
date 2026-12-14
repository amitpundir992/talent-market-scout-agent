"""Plan node: create a search plan for fetching job postings."""

from scout.state import GraphState
from scout.schemas import SearchPlan
from scout.llm import get_structured_llm
from scout.prompts import PLAN_SYSTEM, PLAN_PROMPT


def plan_node(state: GraphState) -> dict:
    """
    Generate a search plan for the Adzuna API.
    
    Args:
        state: Current graph state with parsed_request and optional answers
    
    Returns:
        Updates: search_plan, run_notes
    """
    
    raw_request = state["raw_request"]
    parsed_request = state["parsed_request"]
    answers = state.get("answers", {})
    
    # Generate search plan using structured output
    llm, fallback = get_structured_llm(SearchPlan, temperature=0.0)
    
    prompt = PLAN_PROMPT.format(
        raw_request=raw_request,
        parsed_request=parsed_request,
        answers=answers if answers else "None",
    )
    
    plan: SearchPlan = llm.invoke([
        {"role": "system", "content": PLAN_SYSTEM},
        {"role": "user", "content": prompt},
    ])
    
    # Log the plan
    query_summary = ", ".join([f"'{q.what}' in '{q.where}'" for q in plan.queries])
    
    return {
        "search_plan": plan.model_dump(),
        "run_notes": [
            f"Search plan created: {len(plan.queries)} queries, "
            f"up to {plan.max_pages} pages each. Queries: {query_summary}"
        ],
    }
