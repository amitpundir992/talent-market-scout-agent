"""Fetch node: execute search plan using the Adzuna tool bound to the model."""

import time
from typing import Set, Tuple
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from scout.state import GraphState
from scout.tools.adzuna import search_jobs, merge_and_dedupe
from scout.config import ADZUNA_FETCH_DELAY, MAX_POSTINGS
from scout.llm import get_llm


FETCH_SYSTEM_PROMPT = """You are a job market research assistant. Your task is to execute a search plan by calling the search_jobs tool.

You will receive a SearchPlan with:
- queries: list of {what, where} search terms
- max_pages: maximum pages to fetch per query
- country: target country code

For each query, call search_jobs for pages 1 through max_pages:
- what: the job title or keywords
- where: the location
- country: the country code (from the plan)
- page: the page number (1-indexed)

Call the tool multiple times to cover all query × page combinations. After you've made all the calls needed to cover the plan, respond with "DONE"."""


def _execute_search_call(
    what: str,
    where: str,
    country: str,
    page: int,
    max_days_old: int | None,
    fetch_notes: list[str],
    max_retries: int = 3,
) -> dict | None:
    """
    Execute a single search_jobs call with retry logic.
    
    Returns:
        result dict on success, None on failure after retries
    """
    backoff_delays = [1, 2, 4]  # seconds
    
    for attempt in range(1, max_retries + 1):
        try:
            call_args = {
                "what": what,
                "where": where,
                "country": country,
                "page": page,
            }
            if max_days_old is not None:
                call_args["max_days_old"] = max_days_old
            
            result = search_jobs.invoke(call_args)
            
            if "error" in result:
                error_msg = result["error"]
                # Check if it's a retryable error (429, timeout, 5xx)
                is_retryable = any(
                    code in error_msg.lower() 
                    for code in ["429", "timeout", "500", "502", "503", "504"]
                )
                
                if is_retryable and attempt < max_retries:
                    backoff = backoff_delays[attempt - 1]
                    fetch_notes.append(
                        f"  ⚠️  Attempt {attempt} failed: {error_msg}, retrying in {backoff}s..."
                    )
                    time.sleep(backoff)
                    continue
                else:
                    # Non-retryable or final attempt
                    fetch_notes.append(
                        f"  ❌ FAILED: {what}/{where}/page{page}: {error_msg}"
                    )
                    return None
            else:
                # Success
                return result
        
        except Exception as e:
            if attempt < max_retries:
                backoff = backoff_delays[attempt - 1]
                fetch_notes.append(
                    f"  ⚠️  Attempt {attempt} exception: {str(e)}, retrying in {backoff}s..."
                )
                time.sleep(backoff)
                continue
            else:
                fetch_notes.append(
                    f"  ❌ FAILED: {what}/{where}/page{page}: Exception: {str(e)}"
                )
                return None
    
    return None


def fetch_node(state: GraphState) -> dict:
    """
    Execute the search plan using the Adzuna tool bound to the model.
    
    The model receives the search plan and emits tool_calls for search_jobs.
    Python executes them with delay, cap, retries, and error handling.
    
    After model tool calls, enforces full coverage: any missing (query, page)
    pairs from the plan are executed deterministically and recorded as
    "coverage gap filled".
    
    Args:
        state: Current graph state with search_plan
    
    Returns:
        Updates: postings, fetch_notes, run_notes
    """
    
    search_plan = state["search_plan"]
    country = state["parsed_request"]["country"]
    
    queries = search_plan.get("queries", [])
    max_pages = search_plan.get("max_pages", 1)
    max_days_old = search_plan.get("max_days_old")  # May be None, will use default from config
    
    fetch_notes = []
    all_postings = []
    total_fetched = 0
    capped = False
    
    # Track which (query_idx, page) pairs have been executed
    executed_coverage: Set[Tuple[int, int]] = set()
    
    try:
        # Bind the Adzuna tool to the model
        llm = get_llm()
        llm_with_tools = llm.bind_tools([search_jobs])
        
        # Build the prompt
        plan_summary = f"SearchPlan with {len(queries)} queries, up to {max_pages} pages each:\n"
        for i, q in enumerate(queries, 1):
            plan_summary += f"  Query {i}: what='{q['what']}', where='{q['where']}'\n"
        plan_summary += f"Country: {country}\n"
        plan_summary += f"\nCall search_jobs for each query × pages 1..{max_pages}."
        
        messages = [
            HumanMessage(content=plan_summary)
        ]
        
        # Execute tool calls with the model (max 3 rounds)
        max_rounds = 3
        for round_num in range(1, max_rounds + 1):
            # Invoke the model
            response = llm_with_tools.invoke(messages)
            messages.append(response)
            
            # Check if model wants to call tools
            if not response.tool_calls or len(response.tool_calls) == 0:
                # No tool calls - model is done or failed on first round
                break
            
            # Execute each tool call
            for tool_call in response.tool_calls:
                # Check cap
                if total_fetched >= MAX_POSTINGS:
                    fetch_notes.append(f"⚠️  Reached MAX_POSTINGS cap ({MAX_POSTINGS}), stopping")
                    capped = True
                    break
                
                # Add delay between calls (except first)
                if total_fetched > 0:
                    time.sleep(ADZUNA_FETCH_DELAY)
                
                # Execute the tool call
                try:
                    tool_args = tool_call.get("args", {})
                    what = tool_args.get("what", "")
                    where = tool_args.get("where", "")
                    page = tool_args.get("page", 1)
                    
                    # Find which query this matches (by what/where)
                    query_idx = None
                    for idx, q in enumerate(queries):
                        if q["what"].lower() == what.lower() and q["where"].lower() == where.lower():
                            query_idx = idx
                            break
                    
                    # Record coverage if we can identify the query
                    if query_idx is not None:
                        executed_coverage.add((query_idx, page))
                    
                    # Record the tool call
                    fetch_notes.append(f"🔧 Tool call: search_jobs(what='{what}', where='{where}', page={page})")
                    
                    result = _execute_search_call(
                        what=what,
                        where=where,
                        country=country,
                        page=page,
                        max_days_old=max_days_old,
                        fetch_notes=fetch_notes,
                    )
                    
                    if result is None:
                        # Failure already logged in fetch_notes by _execute_search_call
                        messages.append(
                            ToolMessage(
                                content="❌ Call failed (see fetch_notes)",
                                tool_call_id=tool_call.get("id", "unknown"),
                            )
                        )
                    else:
                        postings = result.get("results", [])
                        count_available = result.get("count", 0)
                        all_postings.extend(postings)
                        total_fetched += len(postings)
                        
                        success_msg = f"✓ Fetched {len(postings)} postings ({count_available} total available)"
                        fetch_notes.append(f"  {success_msg}")
                        
                        # Return success as ToolMessage
                        messages.append(
                            ToolMessage(
                                content=success_msg,
                                tool_call_id=tool_call.get("id", "unknown"),
                            )
                        )
                
                except Exception as e:
                    error_msg = f"❌ Exception executing tool call: {str(e)}"
                    fetch_notes.append(error_msg)
                    messages.append(
                        ToolMessage(
                            content=error_msg,
                            tool_call_id=tool_call.get("id", "unknown"),
                        )
                    )
            
            if capped:
                break
        
    except Exception as e:
        # Model invocation failed
        fetch_notes.append(f"⚠️  Model invocation failed: {str(e)}")
    
    # Coverage enforcement: fill any gaps in the search plan
    expected_coverage = {
        (query_idx, page)
        for query_idx in range(len(queries))
        for page in range(1, max_pages + 1)
    }
    
    missing_coverage = expected_coverage - executed_coverage
    
    if missing_coverage and not capped:
        fetch_notes.append(
            f"📋 Coverage gap detected: {len(missing_coverage)} of {len(expected_coverage)} calls missing, filling..."
        )
        
        # Sort missing by (query_idx, page) for deterministic order
        for query_idx, page in sorted(missing_coverage):
            # Check cap
            if total_fetched >= MAX_POSTINGS:
                fetch_notes.append(f"⚠️  Reached MAX_POSTINGS cap ({MAX_POSTINGS}), stopping gap fill")
                capped = True
                break
            
            query = queries[query_idx]
            what = query["what"]
            where = query["where"]
            
            # Add delay
            if total_fetched > 0:
                time.sleep(ADZUNA_FETCH_DELAY)
            
            fetch_notes.append(
                f"🔧 Coverage gap fill: search_jobs(what='{what}', where='{where}', page={page})"
            )
            
            result = _execute_search_call(
                what=what,
                where=where,
                country=country,
                page=page,
                max_days_old=max_days_old,
                fetch_notes=fetch_notes,
            )
            
            if result is not None:
                postings = result.get("results", [])
                count_available = result.get("count", 0)
                all_postings.extend(postings)
                total_fetched += len(postings)
                
                fetch_notes.append(
                    f"  ✓ Fetched {len(postings)} postings ({count_available} total available)"
                )
                
                # Mark this call as executed
                executed_coverage.add((query_idx, page))
    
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
            f"  - Layer 3 (company+description/title similarity): removed {dedupe_stats['layer3_removed']}"
        )
        fetch_notes.append(layer_details)
    
    # Summary
    coverage_pct = len(executed_coverage) / len(expected_coverage) * 100 if expected_coverage else 100
    summary = (
        f"Fetch complete: {len(unique_postings)} unique postings collected "
        f"(coverage: {len(executed_coverage)}/{len(expected_coverage)} = {coverage_pct:.0f}%)"
    )
    if capped:
        summary += f" [capped at {MAX_POSTINGS}]"
    
    fetch_notes.append(summary)
    
    return {
        "postings": unique_postings,
        "fetch_notes": fetch_notes,
        "run_notes": [summary],
    }
