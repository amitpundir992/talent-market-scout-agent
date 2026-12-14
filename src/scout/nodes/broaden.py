"""Broaden node: relax search constraints to find more postings.

Increments retry_count and applies relaxations in order:
1. Add title variants (e.g., "Data Analyst" → "Business Analyst", "Analytics")
2. Widen max_days_old (30 → 60 → 90)
3. Drop seniority filter

Each change is recorded in run_notes.
"""

import logging
from scout.state import GraphState

logger = logging.getLogger(__name__)


# Title variants for common roles
TITLE_VARIANTS = {
    "data analyst": ["business analyst", "analytics specialist", "data specialist"],
    "data scientist": ["machine learning engineer", "ai engineer", "research scientist"],
    "data engineer": ["etl developer", "data pipeline engineer", "big data engineer"],
    "software engineer": ["software developer", "backend engineer", "full stack developer"],
    "product manager": ["product owner", "technical product manager", "product lead"],
    "frontend developer": ["ui developer", "react developer", "web developer"],
    "devops engineer": ["site reliability engineer", "platform engineer", "cloud engineer"],
    # Add more as needed
}


def broaden_node(state: GraphState) -> dict:
    """
    Broaden the search plan to find more postings.
    
    Applies relaxations in order:
    1. Add title variants
    2. Widen max_days_old (30 → 60 → 90)
    3. Drop seniority filter from parsed_request
    
    If retry_count == 0 and n_relevant == 0, broaden once and set thin_data=True
    to signal that we should stop after the next analysis cycle.
    
    Args:
        state: Current graph state with parsed_request, search_plan, retry_count, posting_facts
    
    Returns:
        Updates: retry_count, search_plan, parsed_request (if seniority dropped), 
                 thin_data (if n_relevant==0 on first retry), run_notes
    """
    retry_count = state.get("retry_count", 0)
    parsed_request = state["parsed_request"]
    search_plan = state["search_plan"]
    posting_facts = state.get("posting_facts", [])
    
    new_retry_count = retry_count + 1
    broaden_notes = []
    updates = {}
    
    # Check if we have zero relevant postings after first analysis
    n_relevant = sum(1 for f in posting_facts if f.get("is_relevant") is True)
    
    if retry_count == 0 and n_relevant == 0:
        # Zero relevant after first analysis - broaden once and mark as thin data
        broaden_notes.append(f"⚠️  Zero relevant postings found. Will broaden once and mark as thin data.")
        updates["thin_data"] = True
    
    role = parsed_request.get("role", "").lower()
    seniority = parsed_request.get("seniority")
    
    broaden_notes.append(f"🔄 Broadening search (attempt {new_retry_count})...")
    
    # Determine which relaxation to apply based on retry_count
    if retry_count == 0:
        # First retry: add title variants
        variants = TITLE_VARIANTS.get(role, [])
        
        if variants:
            # Add variant queries to the search plan
            existing_queries = search_plan.get("queries", [])
            new_queries = []
            
            for query in existing_queries:
                where = query.get("where", "")
                # Add a query for each variant
                for variant in variants:
                    new_queries.append({"what": variant, "where": where})
            
            # Merge with existing
            all_queries = existing_queries + new_queries
            
            search_plan["queries"] = all_queries
            search_plan["reasoning"] = (
                f"Broadened search with title variants: {', '.join(variants)}"
            )
            
            broaden_notes.append(
                f"  ✓ Added {len(variants)} title variants: {', '.join(variants)}"
            )
            logger.info(f"Added title variants: {variants}")
        else:
            # No variants available, widen time window instead
            broaden_notes.append(f"  ℹ️  No title variants available for '{role}', widening time window")
            search_plan["max_days_old"] = 60
            broaden_notes.append("  ✓ Widened max_days_old: 30 → 60 days")
            logger.info("Widened max_days_old to 60")
    
    elif retry_count == 1:
        # Second retry: widen max_days_old or drop seniority
        current_max_days = search_plan.get("max_days_old", 30)
        
        if current_max_days < 90:
            # Widen time window
            new_max_days = 90
            search_plan["max_days_old"] = new_max_days
            broaden_notes.append(f"  ✓ Widened max_days_old: {current_max_days} → {new_max_days} days")
            logger.info(f"Widened max_days_old to {new_max_days}")
        else:
            # Drop seniority
            if seniority:
                parsed_request["seniority"] = None
                broaden_notes.append(f"  ✓ Dropped seniority filter (was: {seniority})")
                logger.info(f"Dropped seniority filter: {seniority}")
            else:
                broaden_notes.append("  ℹ️  No seniority filter to drop")
    
    else:
        # Third+ retry: no more relaxations, just log
        broaden_notes.append("  ⚠️  No further relaxations available, will proceed with thin data")
        logger.warning("No further broadening possible after 2 retries")
    
    updates.update({
        "retry_count": new_retry_count,
        "search_plan": search_plan,
        "parsed_request": parsed_request,
        "run_notes": broaden_notes,
    })
    
    return updates
