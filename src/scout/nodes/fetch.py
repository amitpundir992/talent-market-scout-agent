"""Fetch node: execute search plan using the Adzuna tool."""

import time
from scout.state import GraphState
from scout.tools.adzuna import search_jobs, merge_and_dedupe
from scout.config import ADZUNA_FETCH_DELAY, MAX_POSTINGS


def fetch_node(state: GraphState) -> dict:
    """
    Execute the FULL search plan by calling Adzuna API for every query x pages 1..max_pages.
    
    - Executes every query in the plan for pages 1 through max_pages
    - Small delay between calls to be respectful to API
    - Caps total postings at MAX_POSTINGS
    - Per-call error handling: records failures in fetch_notes and continues
    - Logs per-query counts in fetch_notes
    - 3-layer deduplication with stats logging
    
    Args:
        state: Current graph state with search_plan
    
    Returns:
        Updates: postings, fetch_notes, run_notes
    """
    
    search_plan = state["search_plan"]
    country = state["parsed_request"]["country"]
    existing_postings = state.get("postings", [])
    
    queries = search_plan.get("queries", [])
    max_pages = search_plan.get("max_pages", 1)
    
    all_postings = list(existing_postings)
    fetch_notes = []
    errors = []
    
    total_fetched = 0
    capped = False
    
    # Execute FULL search plan: every query x every page
    for query_idx, query in enumerate(queries, 1):
        what = query.get("what", "")
        where = query.get("where", "")
        
        query_postings_count = 0
        
        for page in range(1, max_pages + 1):
            # Check if we've hit the cap
            if total_fetched >= MAX_POSTINGS:
                fetch_notes.append(
                    f"⚠️  Reached MAX_POSTINGS cap ({MAX_POSTINGS}), stopping fetch"
                )
                capped = True
                break
            
            # Add delay between calls (except first call)
            if total_fetched > 0:
                time.sleep(ADZUNA_FETCH_DELAY)
            
            # Make API call
            try:
                result = search_jobs.invoke({
                    "what": what,
                    "where": where,
                    "country": country,
                    "page": page,
                })
                
                if "error" in result:
                    error_msg = f"❌ Query {query_idx} '{what}' in '{where}' page {page}: {result['error']}"
                    errors.append(error_msg)
                    fetch_notes.append(error_msg)
                else:
                    postings = result.get("results", [])
                    count_available = result.get("count", 0)
                    all_postings.extend(postings)
                    total_fetched += len(postings)
                    query_postings_count += len(postings)
                    
                    fetch_notes.append(
                        f"✓ Query {query_idx}/{len(queries)} '{what}' in '{where}' page {page}: "
                        f"fetched {len(postings)} postings ({count_available} total available)"
                    )
            
            except Exception as e:
                error_msg = f"❌ Query {query_idx} '{what}' in '{where}' page {page}: Exception: {str(e)}"
                errors.append(error_msg)
                fetch_notes.append(error_msg)
        
        # Log per-query summary
        if query_postings_count > 0:
            fetch_notes.append(
                f"  → Query {query_idx} total: {query_postings_count} postings"
            )
        
        if capped:
            break
    
    # 3-layer deduplication
    unique_postings, dedupe_stats = merge_and_dedupe([], all_postings)
    
    # Log dedupe stats
    total_before = len(all_postings)
    total_after = len(unique_postings)
    total_removed = total_before - total_after
    
    dedupe_note = (
        f"Deduplication: {total_before} → {total_after} postings "
        f"(removed {total_removed} duplicates)"
    )
    fetch_notes.append(dedupe_note)
    
    if any(dedupe_stats.values()):
        layer_details = (
            f"  - Layer 1 (by ID): removed {dedupe_stats['layer1_removed']}\n"
            f"  - Layer 2 (title+company+location): removed {dedupe_stats['layer2_removed']}\n"
            f"  - Layer 3 (company+description prefix): removed {dedupe_stats['layer3_removed']}"
        )
        fetch_notes.append(layer_details)
    
    # Summary
    summary = f"Fetch complete: {len(unique_postings)} unique postings collected"
    if errors:
        summary += f" ({len(errors)} error(s) encountered)"
    if capped:
        summary += f" [capped at {MAX_POSTINGS}]"
    
    fetch_notes.append(summary)
    
    return {
        "postings": unique_postings,
        "fetch_notes": fetch_notes,
        "run_notes": [summary],
    }
