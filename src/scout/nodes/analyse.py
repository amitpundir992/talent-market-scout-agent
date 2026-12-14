"""Analyse node: extract facts from job postings using LLM in batches.

Processes postings in batches of ANALYSE_BATCH_SIZE (25 by default for Gemini free-tier).
For each batch, makes one LLM call to extract: relevance, normalized title, seniority, and skills.

Postings the model omits are marked with is_relevant=None and counted in run_notes.
"""

import time
import logging

from scout.state import GraphState
from scout.schemas import BatchFacts, PostingFacts
from scout.llm import get_structured_llm, invoke_structured_llm
from scout.config import ANALYSE_BATCH_SIZE, ANALYSE_BATCH_DELAY

logger = logging.getLogger(__name__)


def analyse_node(state: GraphState) -> dict:
    """
    Analyse all postings in batches.
    
    Sequential to respect Gemini free-tier rate limits; Send fan-out is a future improvement.
    
    Processes postings sequentially in batches (for simplicity and rate limit control).
    
    Args:
        state: Current graph state with postings and parsed_request
    
    Returns:
        Updates: posting_facts (list), run_notes
    """
    postings = state.get("postings", [])
    parsed_request = state["parsed_request"]
    
    role = parsed_request.get("role", "")
    seniority = parsed_request.get("seniority")
    
    # Create batches
    batches = []
    for i in range(0, len(postings), ANALYSE_BATCH_SIZE):
        batch = postings[i:i + ANALYSE_BATCH_SIZE]
        batches.append(batch)
    
    logger.info(f"Analysing {len(postings)} postings in {len(batches)} batches of up to {ANALYSE_BATCH_SIZE}")
    
    all_facts = []
    all_notes = []
    
    all_notes.append(f"📊 Analysing {len(postings)} postings in {len(batches)} batches...")
    
    # Process each batch sequentially
    for batch_idx, batch in enumerate(batches):
        result = analyse_batch(
            batch=batch,
            request=parsed_request,
            batch_index=batch_idx,
            total_batches=len(batches),
        )
        
        all_facts.extend(result["posting_facts"])
        all_notes.extend(result["run_notes"])
        
        # Delay between batches (except after last)
        if batch_idx < len(batches) - 1:
            time.sleep(ANALYSE_BATCH_DELAY)
    
    # Summary
    n_relevant = sum(1 for f in all_facts if f.get("is_relevant") is True)
    n_failed = sum(1 for f in all_facts if f.get("is_relevant") is None)
    n_with_skills = sum(1 for f in all_facts if f.get("is_relevant") is True and f.get("skills"))
    
    all_notes.append(
        f"✓ Analysis complete: {len(all_facts)} postings analyzed, "
        f"{n_relevant} relevant, {n_failed} failed"
    )
    
    all_notes.append(
        f"ℹ️  Descriptions are truncated at 500 chars; "
        f"{n_with_skills} of {n_relevant} relevant postings had extractable skills"
    )
    
    return {
        "posting_facts": all_facts,
        "run_notes": all_notes,
    }


def analyse_batch(
    batch: list[dict],
    request: dict,
    batch_index: int,
    total_batches: int,
) -> dict:
    """
    Analyse a single batch of postings using LLM.
    
    Extracts: is_relevant, relevance_reason, normalized_title, seniority, skills.
    
    Args:
        batch: List of posting dicts
        request: Parsed request with role, seniority
        batch_index: 0-indexed batch number
        total_batches: Total number of batches
    
    Returns:
        Dict with posting_facts (list) and run_notes (list)
    """
    
    role = request.get("role", "")
    seniority = request.get("seniority")
    
    batch_notes = []
    
    # Build prompt
    # Remind the model that descriptions are truncated to 500 chars
    prompt = f"""You are analyzing job postings for relevance and extracting key facts.

Target Role: {role}
Target Seniority: {seniority or "any"}

You will receive {len(batch)} job postings. For each one:

1. **is_relevant**: Does this posting match the target role AND job family?
   - Relevant means the SAME job family and function as the requested role
   - For Data Analyst: roles in data analysis, BI, business intelligence, analytics
   - NOT relevant: different job families even if they have "analyst" in the title:
     * Salesforce/CRM Admin or Business Analyst (CRM configuration, not data analysis)
     * GIS Analyst (geographic mapping, not data analysis)
     * ServiceNow/ITSM Analyst (IT service management, not data analysis)
     * Procurement Analyst (supply chain, not data analysis)
     * HR Systems Analyst (Workday/HR admin, not data analysis)
     * Clinical Data Management (pharma/trials, not BI/analytics)
     * Data Engineer (builds pipelines, not analysis)
     * Data Scientist (ML/modeling, not BI/analytics)
   - If seniority is specified, check if it matches (junior/mid/senior)
   - Set to true only if BOTH role family AND seniority match

2. **relevance_reason**: If not relevant, briefly explain why (1 sentence). If relevant, leave empty or null.

3. **normalized_title**: Standardize the job title (e.g., "Data Ninja" → "Data Analyst")

4. **seniority**: Infer from title and description: junior, mid, senior, or unknown

5. **skills**: Extract technical skills mentioned literally in the description.
   - Max 12 skills per posting
   - Extract only what is explicitly stated (e.g., "Python", "SQL", "Tableau")
   - Do NOT infer or add skills not mentioned

**Important**: 
- Descriptions are truncated to 500 characters - work with what's provided.
- Extract skills as-is from the text; canonicalization happens later.
- You must return exactly {len(batch)} PostingFacts, one per posting, in the same order.

---

Postings (batch {batch_index + 1}/{total_batches}):

"""
    
    for idx, posting in enumerate(batch):
        posting_id = posting.get("id", f"unknown-{idx}")
        title = posting.get("title", "")
        description = posting.get("description", "")[:500]  # Truncate
        company = posting.get("company", {})
        company_name = company.get("display_name", "") if isinstance(company, dict) else ""
        
        prompt += f"\n{idx + 1}. ID: {posting_id}\n"
        prompt += f"   Title: {title}\n"
        prompt += f"   Company: {company_name}\n"
        prompt += f"   Description: {description}\n"
    
    prompt += f"\n\nReturn a BatchFacts object with exactly {len(batch)} PostingFacts, one per posting, in order."
    
    # Get structured LLM
    llm, fallback = get_structured_llm(BatchFacts, temperature=0.0, max_retries=2)
    
    # Invoke with retry logic
    result, error = invoke_structured_llm(llm, prompt, fallback_llm=fallback, max_retries=2)
    
    if error:
        # Batch failed
        batch_notes.append(
            f"❌ Batch {batch_index + 1}/{total_batches} failed: {error}. "
            f"Marking {len(batch)} postings as analysis_failed."
        )
        logger.error(f"Batch {batch_index + 1} failed: {error}")
        
        # Mark all postings in this batch as failed
        failed_facts = []
        for posting in batch:
            posting_id = posting.get("id", "unknown")
            failed_facts.append({
                "posting_id": posting_id,
                "is_relevant": None,
                "relevance_reason": "Analysis failed due to LLM error",
                "normalized_title": "Unknown",
                "seniority": "unknown",
                "skills": [],
            })
        
        return {
            "posting_facts": failed_facts,
            "run_notes": batch_notes,
        }
    
    # Success - extract facts
    batch_facts: BatchFacts = result
    facts_list = batch_facts.facts
    
    # Match results back to postings by posting_id
    # Build a dict for quick lookup
    facts_by_id = {fact.posting_id: fact for fact in facts_list}
    
    # Ensure all postings are covered
    matched_facts = []
    n_omitted = 0
    
    for posting in batch:
        posting_id = posting.get("id", "unknown")
        
        if posting_id in facts_by_id:
            fact = facts_by_id[posting_id]
            # Convert to dict
            matched_facts.append(fact.model_dump())
        else:
            # Model omitted this posting
            n_omitted += 1
            matched_facts.append({
                "posting_id": posting_id,
                "is_relevant": None,
                "relevance_reason": "Omitted by model",
                "normalized_title": "Unknown",
                "seniority": "unknown",
                "skills": [],
            })
    
    # Log batch completion
    n_relevant = sum(1 for f in matched_facts if f.get("is_relevant") is True)
    batch_notes.append(
        f"✓ Batch {batch_index + 1}/{total_batches}: "
        f"analyzed {len(matched_facts)} postings, "
        f"{n_relevant} relevant"
    )
    
    if n_omitted > 0:
        batch_notes.append(f"  ⚠️  Model omitted {n_omitted} postings")
        logger.warning(f"Batch {batch_index + 1}: model omitted {n_omitted} postings")
    
    return {
        "posting_facts": matched_facts,
        "run_notes": batch_notes,
    }

