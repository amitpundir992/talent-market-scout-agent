"""Fetch node: execute search plan using the Adzuna tool."""

from langchain_core.messages import HumanMessage, SystemMessage
from scout.state import GraphState
from scout.tools.adzuna import search_jobs, merge_and_dedupe
from scout.llm import get_llm
from scout.prompts import FETCH_SYSTEM, FETCH_PROMPT


def fetch_node(state: GraphState) -> dict:
    """
    Execute the search plan by calling the Adzuna API tool.
    
    The LLM decides how to call the tool based on the search plan.
    We bind the tool to the LLM and let it orchestrate the calls.
    
    Args:
        state: Current graph state with search_plan
    
    Returns:
        Updates: postings, fetch_notes
    """
    
    search_plan = state["search_plan"]
    country = state["parsed_request"]["country"]
    existing_postings = state.get("postings", [])
    
    # Bind the search_jobs tool to the LLM
    llm = get_llm(temperature=0.0)
    llm_with_tools = llm.bind_tools([search_jobs])
    
    prompt = FETCH_PROMPT.format(
        search_plan=search_plan,
        country=country,
    )
    
    messages = [
        SystemMessage(content=FETCH_SYSTEM),
        HumanMessage(content=prompt),
    ]
    
    # Let the LLM make tool calls
    all_postings = list(existing_postings)  # Keep existing postings
    fetch_notes = []
    errors = []
    
    # Invoke LLM - it will generate tool calls
    response = llm_with_tools.invoke(messages)
    
    # Execute tool calls if present
    if hasattr(response, "tool_calls") and response.tool_calls:
        for tool_call in response.tool_calls:
            if tool_call["name"] == "search_jobs":
                args = tool_call["args"]
                result = search_jobs.invoke(args)
                
                if "error" in result:
                    error_msg = f"Query '{args.get('what')}' page {args.get('page')}: {result['error']}"
                    errors.append(error_msg)
                    fetch_notes.append(error_msg)
                else:
                    postings = result.get("results", [])
                    count = result.get("count", 0)
                    all_postings.extend(postings)
                    fetch_notes.append(
                        f"Fetched {len(postings)} postings for '{args.get('what')}' "
                        f"in '{args.get('where')}' (page {args.get('page')}, {count} total available)"
                    )
    else:
        # Fallback: manually execute the plan if LLM didn't make tool calls
        queries = search_plan.get("queries", [])
        max_pages = search_plan.get("max_pages", 1)
        
        for query in queries:
            what = query.get("what", "")
            where = query.get("where", "")
            
            for page in range(1, max_pages + 1):
                result = search_jobs.invoke({
                    "what": what,
                    "where": where,
                    "country": country,
                    "page": page,
                })
                
                if "error" in result:
                    error_msg = f"Query '{what}' page {page}: {result['error']}"
                    errors.append(error_msg)
                    fetch_notes.append(error_msg)
                else:
                    postings = result.get("results", [])
                    count = result.get("count", 0)
                    all_postings.extend(postings)
                    fetch_notes.append(
                        f"Fetched {len(postings)} postings for '{what}' "
                        f"in '{where}' (page {page}, {count} total available)"
                    )
    
    # Deduplicate
    unique_postings = merge_and_dedupe([], all_postings)
    
    summary = (
        f"Fetch complete: {len(unique_postings)} unique postings "
        f"({len(all_postings)} total before deduplication)"
    )
    if errors:
        summary += f". Encountered {len(errors)} error(s)."
    
    return {
        "postings": unique_postings,
        "fetch_notes": fetch_notes + [summary],
        "run_notes": [summary],
    }
