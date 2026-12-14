"""Plan node: create a search plan and role profile for fetching job postings."""

from scout.state import GraphState
from scout.schemas import SearchPlan, RoleProfile
from scout.llm import get_structured_llm
from scout.prompts import PLAN_SYSTEM, PLAN_PROMPT


def plan_node(state: GraphState) -> dict:
    """
    Generate a search plan and role profile for the Adzuna API.
    
    Args:
        state: Current graph state with parsed_request and optional answers
    
    Returns:
        Updates: search_plan, role_profile, run_notes
    """
    
    raw_request = state["raw_request"]
    parsed_request = state["parsed_request"]
    answers = state.get("answers", {})
    role = parsed_request.get("role", "")
    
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
    
    # Generate role profile for deterministic classification
    profile_llm, profile_fallback = get_structured_llm(RoleProfile, temperature=0.0)
    
    profile_prompt = f"""Generate a role profile for: {role}

Provide:
1. **core_title_patterns**: List of title strings that mean the SAME job as "{role}".
   Include exact title, common variants, abbreviations, seniority levels.
   These will be used for substring matching on lowercased normalized titles.
   
   Examples for "Data Analyst":
   - data analyst, senior data analyst, junior data analyst, lead data analyst
   - bi analyst, business intelligence analyst
   - reporting analyst, insights analyst, analytics analyst
   
2. **exclude_title_terms**: Terms that signal a DIFFERENT function (not this role).
   Be specific - only include terms that clearly indicate a different job family.
   
   Examples for "Data Analyst":
   - scientist (data scientist is different)
   - clinical, gis, procurement (domain-specific roles)
   - salesforce, servicenow (tool-specific admins)
   
   IMPORTANT: Do NOT include terms that appear in the role itself!
   For "Software Engineer", do NOT exclude "engineer" or "software".
   
3. **role_definition**: One-line definition (max 200 chars) for LLM to judge borderline cases."""
    
    profile: RoleProfile = profile_llm.invoke([
        {"role": "system", "content": "You are an HR job classification expert."},
        {"role": "user", "content": profile_prompt},
    ])
    
    # Safeguard: Validate exclude terms don't appear in the requested role
    role_words = set(role.lower().split())
    invalid_excludes = []
    valid_excludes = []
    
    for term in profile.exclude_title_terms:
        term_lower = term.lower()
        # Check if exclude term appears as a word in the role
        if any(term_lower == word or term_lower in word for word in role_words):
            invalid_excludes.append(term)
        else:
            valid_excludes.append(term)
    
    # Log dropped terms
    plan_notes = []
    if invalid_excludes:
        plan_notes.append(
            f"Dropped invalid exclude terms that overlap with role: {', '.join(invalid_excludes)}"
        )
    
    # Update profile with validated excludes
    profile.exclude_title_terms = valid_excludes
    
    # Log the plan and profile
    query_summary = ", ".join([f"'{q.what}' in '{q.where}'" for q in plan.queries])
    
    plan_notes.append(
        f"Search plan created: {len(plan.queries)} queries, "
        f"up to {plan.max_pages} pages each. Queries: {query_summary}"
    )
    plan_notes.append(
        f"Role profile: {len(profile.core_title_patterns)} core patterns, "
        f"{len(profile.exclude_title_terms)} exclude terms"
    )
    
    return {
        "search_plan": plan.model_dump(),
        "role_profile": profile.model_dump(),
        "thin_data": False,  # Initialize
        "run_notes": plan_notes,
        "llm_calls": 2,  # 1 call for SearchPlan + 1 call for RoleProfile
    }
