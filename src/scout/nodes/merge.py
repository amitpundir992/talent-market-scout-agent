"""Merge node: compute stats from analysed postings using pure functions from Phase 2A.

Computes salary stats, demand stats, and skill counts only over is_relevant==True postings.
Stores results in state.analysis with n_relevant, n_analysed, and n_failed.
"""

import logging
from scout.state import GraphState
from scout.analysis.salary import compute_salary_stats
from scout.analysis.demand import compute_demand_stats
from scout.analysis.skills import count_skills

logger = logging.getLogger(__name__)


def merge_node(state: GraphState) -> dict:
    """
    Merge batch analysis results and compute statistics.
    
    Uses pure functions from Phase 2A to compute:
    - Salary stats (over relevant postings with disclosed salary)
    - Demand stats (over all relevant postings)
    - Skill counts (over all relevant postings)
    
    Args:
        state: Current graph state with posting_facts
    
    Returns:
        Updates: analysis (dict with stats), run_notes
    """
    posting_facts = state.get("posting_facts", [])
    parsed_request = state["parsed_request"]
    postings = state.get("postings", [])
    thin_data = state.get("thin_data", False)
    
    currency = parsed_request.get("currency", "USD")
    
    merge_notes = []
    
    # Count totals
    n_analysed = len(posting_facts)
    n_relevant = sum(1 for f in posting_facts if f.get("is_relevant") is True)
    n_failed = sum(1 for f in posting_facts if f.get("is_relevant") is None)
    
    # Count relevance tiers
    relevant_facts = [f for f in posting_facts if f.get("is_relevant") is True]
    n_core = sum(1 for f in relevant_facts if f.get("relevance_tier") == "core")
    n_adjacent = sum(1 for f in relevant_facts if f.get("relevance_tier") == "adjacent")
    
    # Count evidence quality
    n_title_only = sum(1 for f in relevant_facts if f.get("evidence_quality") == "title_only")
    n_title_and_desc = sum(1 for f in relevant_facts if f.get("evidence_quality") == "title_and_description")
    
    merge_notes.append(
        f"Analysis complete: {n_analysed} postings analyzed, "
        f"{n_relevant} relevant ({n_core} core, {n_adjacent} adjacent; "
        f"{n_title_and_desc} with duties, {n_title_only} title only), "
        f"{n_failed} failed"
    )
    
    if thin_data:
        merge_notes.append("⚠️  Thin data: zero relevant postings found after first analysis cycle")
    
    if n_failed > 0:
        merge_notes.append(f"⚠️  {n_failed} postings failed analysis (LLM errors or omissions)")
    
    if n_relevant == 0:
        # No relevant postings
        merge_notes.append("⚠️  No relevant postings found")
        logger.warning("No relevant postings after analysis")
        
        return {
            "analysis": {
                "n_relevant": 0,
                "n_analysed": n_analysed,
                "n_failed": n_failed,
                "n_core": 0,
                "n_adjacent": 0,
                "n_title_only": 0,
                "n_title_and_description": 0,
                "salary_stats": None,
                "demand_stats": None,
                "skill_counts": [],
            },
            "run_notes": merge_notes,
        }
    
    # Build mapping from posting_id to full posting data
    postings_by_id = {p.get("id"): p for p in postings}
    
    # Extract relevant postings (full data)
    relevant_postings = []
    for fact in relevant_facts:
        posting_id = fact.get("posting_id")
        if posting_id in postings_by_id:
            relevant_postings.append(postings_by_id[posting_id])
    
    # Compute salary stats (over relevant postings)
    salary_stats = compute_salary_stats(relevant_postings, currency)
    
    if salary_stats and salary_stats.median is not None:
        merge_notes.append(
            f"💰 Salary: median {currency} {salary_stats.median:,.0f}, "
            f"P25 {salary_stats.p25:,.0f}, P75 {salary_stats.p75:,.0f} "
            f"({salary_stats.n_disclosed}/{n_relevant} disclosed, "
            f"{salary_stats.disclosure_share:.0%})"
        )
    else:
        merge_notes.append(
            f"⚠️  Insufficient salary data: {salary_stats.n_disclosed}/{n_relevant} postings disclosed"
        )
    
    # Compute demand stats (over relevant postings)
    demand_stats = compute_demand_stats(relevant_postings)
    
    merge_notes.append(
        f"📊 Demand: {demand_stats.n_postings} postings, "
        f"{demand_stats.share_last_7d:.0%} in last 7 days, "
        f"{demand_stats.share_last_30d:.0%} in last 30 days"
    )
    
    # Compute skill counts (over relevant facts)
    # Extract skill lists from relevant_facts (only those with ≥1 skill)
    skill_lists = [f.get("skills", []) for f in relevant_facts if f.get("skills")]
    n_with_skills = len(skill_lists)
    
    skill_counts = count_skills(skill_lists, n_total_relevant=n_relevant, top_n=10)
    
    if n_with_skills > 0:
        merge_notes.append(
            f"🛠️  Top skills: {', '.join([sc.skill for sc in skill_counts[:5]])} "
            f"({n_with_skills}/{n_relevant} postings had extractable skills)"
        )
    else:
        merge_notes.append("⚠️  No skills extracted from relevant postings")
    
    # Convert to dicts for JSON serialization
    salary_stats_dict = salary_stats.model_dump() if salary_stats else None
    demand_stats_dict = demand_stats.model_dump() if demand_stats else None
    skill_counts_dict = [sc.model_dump() for sc in skill_counts]
    
    return {
        "analysis": {
            "n_relevant": n_relevant,
            "n_analysed": n_analysed,
            "n_failed": n_failed,
            "n_core": n_core,
            "n_adjacent": n_adjacent,
            "n_title_only": n_title_only,
            "n_title_and_description": n_title_and_desc,
            "n_with_skills": n_with_skills,
            "salary_stats": salary_stats_dict,
            "demand_stats": demand_stats_dict,
            "skill_counts": skill_counts_dict,
        },
        "run_notes": merge_notes,
    }
