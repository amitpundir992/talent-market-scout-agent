# Talent Market Scout Agent - Technical Write-up

## Architecture

### Graph Design

The agent is built as a **LangGraph StateGraph** with 7 nodes and 2 key routing decisions:

1. **intake** → **clarify** → **[interrupt or proceed]** → **plan** → **fetch** → **analyse** → **[enough data or retry]** → **merge** → **brief**

The graph uses a **typed GraphState** (TypedDict) that flows through every node. Each node reads from and writes to specific state fields, enabling composability and testability. Nodes return partial state updates (dicts), and LangGraph merges them using the `Annotated` reducer pattern (e.g., `run_notes` uses `add` to append).

### Why LangGraph?

- **Human-in-the-loop**: Built-in `interrupt()` and `Command(resume=...)` for clarification flows.
- **Stateful execution**: MemorySaver checkpoints allow pause/resume across sessions.
- **Conditional routing**: `clarify_or_skip` and `retry_or_proceed` edges enable dynamic flows based on runtime state.
- **Tool calling**: Native support for binding tools to LLMs and executing them in a loop (fetch node).

### Key Nodes

- **plan**: Makes **2 LLM calls** (SearchPlan + RoleProfile) to generate queries and define core title patterns + exclude terms.
- **fetch**: Uses **LLM tool calling** to execute Adzuna searches, with **deterministic coverage gap fill** as fallback when the model skips tool calls.
- **analyse**: Batches postings (25 per batch) and applies **title-based rules first** (core/exclude patterns from RoleProfile), then LLM judgment for borderline cases. This reduces hallucination and ensures stable "core" counts across runs.
- **brief**: Validates LLM-generated brief by overwriting confidence (based on n_postings) and salary_band (based on n_disclosed).

## Human-in-the-Loop

### Interrupt Mechanism

When the **clarify** node detects ambiguity (e.g., "Engineer" is too broad), it calls:

```python
answers = interrupt({
    "type": "clarification_needed",
    "questions": ["What domain?", "Which city?", "Seniority?"],
    "reasoning": "Role is too broad..."
})
```

This **pauses graph execution** and returns control to the CLI. The user (or `--answers-file`) provides answers, and the CLI resumes with:

```python
graph.invoke(Command(resume=answers), config)
```

The `interrupt()` call **blocks** until `Command(resume=...)` is invoked. This requires:
1. **MemorySaver** checkpointer (stores state to disk or memory)
2. **thread_id** in config (identifies the conversation to resume)

### Why This Works

LangGraph checkpoints the state **before** the interrupt. When resumed, it restores the exact state and continues from that node, with `interrupt()` returning the resume value. This enables:
- **Async workflows** (pause, wait hours, resume)
- **Multi-turn conversations** (ask follow-up questions)
- **Approval gates** (e.g., approve search plan before fetching)

## Failure Modes (Lessons Learned)

### 1. Hardcoded-Role Bug (Fixed with RoleProfile)

**Problem**: Early implementation hardcoded role patterns in the analyse node (e.g., `"data analyst" in title.lower()`). This broke for every other role.

**Fix**: Moved role definition to the **plan node**, which generates a **RoleProfile** with:
- `core_title_patterns`: ["Data Analyst", "Senior Data Analyst", "BI Analyst", ...]
- `exclude_title_terms`: ["scientist", "clinical", "gis", ...]
- `role_definition`: One-line description for LLM to judge borderline cases

The analyse node now applies these patterns **deterministically** before calling the LLM. This ensures "core" counts are stable and role-agnostic.

**Safeguard**: The plan node validates that exclude terms don't overlap with the requested role (e.g., "Engineer" exclude terms must NOT include "engineer").

### 2. Model Skipping Tool Calls (Fixed with Coverage Gap Fill)

**Problem**: When the fetch node used LLM tool calling, the model sometimes returned **zero tool calls** on the first round (refusal, misunderstanding, or bad prompt).

**Fix**: After the tool-calling loop, the fetch node enforces **full coverage** by tracking which `(query_idx, page)` pairs were executed. Any missing pairs are filled **deterministically**:

```python
missing_coverage = expected_coverage - executed_coverage
for query_idx, page in sorted(missing_coverage):
    # Execute search_jobs directly
```

This guarantees that the search plan is fully executed, even if the model fails. It also handles **partial success** (e.g., model calls 2 of 4 queries).

### 3. 500-Char Description Truncation

**Problem**: Full Adzuna descriptions can be 2000+ chars. Sending all 195 postings × 2000 chars = 390k tokens per run, which exceeds free-tier context windows and costs.

**Trade-off**: Truncate descriptions to **500 chars** before sending to the LLM. This:
- ✅ Reduces cost by ~75%
- ✅ Fits within context window
- ❌ Skill extraction is a **lower bound** (some skills are cut off)
- ❌ LLM has less context for relevance judgment (relies more on title)

**Mitigation**: The brief explicitly states: "Skills extracted from X of Y postings; skill shares are lower bounds (descriptions truncated at 500 chars)."

### 4. Run-to-Run Variance of Adjacent Counts

**Problem**: "Adjacent" roles (judged by LLM, e.g., "Business Analyst" for a "Data Analyst" search) vary ±20% between runs due to model non-determinism.

**Why It Happens**:
- LLM uses temperature=0.0, but still has sampling noise
- Adzuna result sets shift slightly (new postings, deduplication order changes)
- The 500-char truncation sometimes cuts mid-sentence, changing LLM perception

**Mitigation**:
- **Core counts are stable** (title-based rules, deterministic)
- Brief states: "about N adjacent roles (LLM-judged, varies run to run)"
- Confidence is based on **total relevant (core + adjacent)**, not just core

### 5. India Salary Disclosure (~4%)

**Problem**: In India, only **~4% of postings** disclose salary (vs ~15-25% in US/UK). This makes percentile-based salary insights unreliable.

**Fix**: The brief node enforces:
- **P25-P75 percentiles** only when `n_disclosed ≥ 10`
- **Min-max range** when `3 ≤ n_disclosed < 10`
- **"Insufficient pay data"** when `n_disclosed < 3`

For India, most briefs will show "Limited" or "Insufficient" pay data, which is honest and correct.

## What's Next

### 1. Send Fan-Out for Parallelization

Currently, the **fetch** and **analyse** nodes run sequentially:
- Fetch: 6 Adzuna API calls (one per query × page)
- Analyse: 8 LLM calls (one per batch of 25 postings)

LangGraph **Send** can parallelize these:
```python
def fetch_node(state):
    queries = state["search_plan"]["queries"]
    return [Send("fetch_one", {"query": q, "page": p}) for q in queries for p in range(1, max_pages+1)]
```

This would reduce total runtime from ~90s to ~15s (6x speedup).

**Blocker**: Free-tier rate limits (60 requests/min). Would need paid tier or batching logic.

### 2. Second Human-in-the-Loop Pause (Plan Approval)

Add an optional interrupt **after the plan node**:
```python
approved = interrupt({
    "type": "plan_approval",
    "search_plan": plan,
    "role_profile": profile,
})
```

This lets the user review and edit:
- Search queries (add/remove cities, synonyms)
- Max pages (increase if data is thin)
- RoleProfile patterns (refine core/exclude terms)

Useful for power users who want fine-grained control.

### 3. Streamlit Web UI

Build a **Streamlit app** with:
- Input form (role, location, seniority dropdowns)
- Real-time progress (node execution, postings fetched)
- Interactive clarification (render questions as form fields)
- Brief viewer (collapsible sections, charts for skills/salary)
- History (list of past runs, re-run with different params)

### 4. Full-Text Description Fetch

Currently, Adzuna API returns truncated descriptions. To get **full text**:
- Scrape the job posting URL (from `redirect_url` field)
- Extract full description from HTML
- Store in a separate `full_descriptions` table (avoid re-fetching)

This would improve skill extraction from ~20% to ~60% coverage, but adds complexity (rate limits, anti-scraping measures, HTML parsing).

### 5. Long-Term Memory with LangGraph Store

Use **LangGraph Store** to persist:
- **Search history** (past queries, results)
- **Skill taxonomy** (canonicalized skill names, e.g., "React.js" → "React")
- **Company profiles** (hiring activity over time, avg salary by company)

This enables:
- **Trend analysis** ("Data Analyst demand up 15% vs last month")
- **Personalized insights** ("This role pays 20% above your past searches")
- **Skill normalization** (ML-based clustering of skill variants)

Requires a **Store** backend (Postgres, Redis) and schema design for temporal queries.

---

## Conclusion

This agent demonstrates **production-ready LangGraph patterns**:
- ✅ Typed state for reliability
- ✅ Human-in-the-loop with interrupt/resume
- ✅ Fallback strategies (coverage gap fill)
- ✅ Validation and safeguards (confidence overwrite, exclude term check)
- ✅ Honest limitations (truncation, variance, pay sparsity)

The core architecture is **extensible** (add nodes, tools, routing) and **testable** (mock LLM calls, inject state). The identified failure modes have been mitigated, and the roadmap targets **parallelization, UI, and memory** to scale from prototype to production.
