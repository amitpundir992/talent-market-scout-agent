"""Fetch node: execute search plan using the Adzuna tool bound to the model."""

import time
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


def fetch_node(state: GraphState) -> dict:
    """
    Execute the search plan using the Adzuna tool bound to the model.
    
    The model receives the search plan and emits tool_calls for search_jobs.
    Python executes them with delay, cap, retries, and error handling.
    
    If the model fails or emits zero tool calls, falls back to deterministic execution.
    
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
    fallback_used = False
    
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
                # No tool calls - check if we got anything yet
                if round_num == 1:
                    # First round with no tool calls = model failure, use fallback
                    fetch_notes.append("⚠️  Model emitted zero tool calls, using deterministic fallback")
                    fallback_used = True
                    break
                else:
                    # Model is done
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
                    
                    # Record the tool call
                    fetch_notes.append(f"🔧 Tool call: search_jobs(what='{what}', where='{where}', page={page})")
                    
                    result = search_jobs.invoke(tool_args)
                    
                    if "error" in result:
                        error_msg = f"❌ Tool call failed: {result['error']}"
                        fetch_notes.append(error_msg)
                        # Return error as ToolMessage
                        messages.append(
                            ToolMessage(
                                content=error_msg,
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
        fetch_notes.append(f"⚠️  Model invocation failed: {str(e)}, using deterministic fallback")
        fallback_used = True
    
    # Fallback: deterministic execution if model failed or emitted zero tool calls
    if fallback_used:
        fetch_notes.append("📋 Executing plan deterministically...")
        
        for query_idx, query in enumerate(queries, 1):
            what = query.get("what", "")
            where = query.get("where", "")
            
            query_postings_count = 0
            
            for page in range(1, max_pages + 1):
                # Check cap
                if total_fetched >= MAX_POSTINGS:
                    fetch_notes.append(f"⚠️  Reached MAX_POSTINGS cap ({MAX_POSTINGS}), stopping")
                    capped = True
                    break
                
                # Add delay
                if total_fetched > 0:
                    time.sleep(ADZUNA_FETCH_DELAY)
                
                # Make API call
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
                        error_msg = f"❌ Query {query_idx} '{what}' in '{where}' page {page}: {result['error']}"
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
                    fetch_notes.append(error_msg)
            
            # Log per-query summary
            if query_postings_count > 0:
                fetch_notes.append(f"  → Query {query_idx} total: {query_postings_count} postings")
            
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
            f"  - Layer 3 (company+description/title similarity): removed {dedupe_stats['layer3_removed']}"
        )
        fetch_notes.append(layer_details)
    
    # Summary
    summary = f"Fetch complete: {len(unique_postings)} unique postings collected"
    if fallback_used:
        summary += " (deterministic fallback used)"
    if capped:
        summary += f" [capped at {MAX_POSTINGS}]"
    
    fetch_notes.append(summary)
    
    return {
        "postings": unique_postings,
        "fetch_notes": fetch_notes,
        "run_notes": [summary],
    }
