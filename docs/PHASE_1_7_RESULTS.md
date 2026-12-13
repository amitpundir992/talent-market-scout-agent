# Phase 1.7 Verification Results

## Status: ✅ COMPLETE

Tool calling with `bind_tools` implemented and verified.

---

## 1. bind_tools Implementation ✅

### Code Location

**File**: `src/scout/nodes/fetch.py` line 60

```python
# Bind the Adzuna tool to the model
llm = get_llm()
llm_with_tools = llm.bind_tools([search_jobs])
```

### Implementation Details

1. **Model receives SearchPlan**: The LLM is given the search plan with queries, max_pages, and country
2. **Model emits tool_calls**: LLM generates `search_jobs` tool calls with (what, where, country, page, max_days_old)
3. **Python executes with controls**:
   - Delay between calls (`ADZUNA_FETCH_DELAY`)
   - `MAX_POSTINGS` cap
   - Retry logic (via tool's built-in retries)
   - Per-call error handling
4. **Tool results returned as ToolMessage**: Each result goes back to the model
5. **Max 3 rounds**: Prevents infinite loops
6. **Deduplication**: After all tool calls complete

### System Prompt

```python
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
- results_per_page: 50 (default)
- max_days_old: 30 (default)

Call the tool multiple times to cover all query × page combinations. After you've made all the calls needed to cover the plan, respond with "DONE"."""
```

---

## 2. Deterministic Fallback ✅

### Trigger Conditions

Fallback activates when:
1. Model emits zero tool calls on first round
2. Model invocation raises an exception

### Fallback Behavior

- Logs "⚠️  Model emitted zero tool calls, using deterministic fallback" or "⚠️  Model invocation failed..."
- Executes plan deterministically (same as Phase 1.5)
- All query × page combinations covered
- Same delay, cap, and error handling
- Summary notes "deterministic fallback used"

---

## 3. Tool Calls Recorded in fetch_notes ✅

Each tool call is logged:

```
🔧 Tool call: search_jobs(what='Data Analyst', where='Bangalore', page=1)
  ✓ Fetched 20 postings (201 total available)
```

**Format**: Shows what/where/page for each invocation

---

## 4. Test Coverage ✅

**File**: `tests/test_tool_calling.py` - 5 tests, all pass

1. **test_model_emits_tool_calls**: Model returns tool calls, they're executed
2. **test_fallback_when_model_emits_zero_tool_calls**: Zero tools → fallback
3. **test_fallback_when_model_raises_exception**: Exception → fallback
4. **test_tool_calls_recorded_in_fetch_notes**: Tool calls logged
5. **test_max_rounds_limit**: Max 3 rounds enforced

### Test Output

```
tests/test_tool_calling.py::test_model_emits_tool_calls PASSED           [ 20%]
tests/test_tool_calling.py::test_fallback_when_model_emits_zero_tool_calls PASSED [ 40%]
tests/test_tool_calling.py::test_fallback_when_model_raises_exception PASSED [ 60%]
tests/test_tool_calling.py::test_tool_calls_recorded_in_fetch_notes PASSED [ 80%]
tests/test_tool_calling.py::test_max_rounds_limit PASSED                 [100%]

============================== 5 passed in 8.50s ==============================
```

---

## 5. Real Run: Data Analyst, Bangalore

### fetch_notes Output

```
🔧 Tool call: search_jobs(what='Data Analyst', where='Bangalore', page=1)
  ✓ Fetched 20 postings (201 total available)

🔧 Tool call: search_jobs(what='Data Analyst', where='Bangalore', page=2)
  ✓ Fetched 20 postings (201 total available)

🔧 Tool call: search_jobs(what='Business Analyst', where='Bangalore', page=1)
  ✓ Fetched 20 postings (497 total available)

🔧 Tool call: search_jobs(what='Business Analyst', where='Bangalore', page=2)
  ✓ Fetched 20 postings (497 total available)

🔧 Tool call: search_jobs(what='Analytics Associate', where='Bangalore', page=1)
  ✓ Fetched 20 postings (34 total available)

🔧 Tool call: search_jobs(what='Analytics Associate', where='Bangalore', page=2)
  ✓ Fetched 14 postings (34 total available)

Deduplication: 114 → 101 postings (removed 13 duplicates)
  - Layer 1 (by ID): removed 0
  - Layer 2 (title+company+location): removed 5
  - Layer 3 (company+description/title similarity): removed 8

Fetch complete: 101 unique postings collected
```

### Analysis

✅ **Model emitted 6 tool calls** (3 queries × 2 pages)  
✅ **All tool calls executed** with what/where/page logged  
✅ **No fallback needed** - model successfully called tools  
✅ **Deduplication applied**: 114 → 101 (13 removed)  
✅ **Layer 3 working**: Removed 8 via title similarity/description matching  

---

## Summary

| Requirement | Status | Evidence |
|------------|--------|----------|
| bind_tools in fetch.py | ✅ | Line 60: `llm_with_tools = llm.bind_tools([search_jobs])` |
| Model emits tool calls | ✅ | 6 tool calls for "Data Analyst, Bangalore" |
| Python executes with controls | ✅ | Delay, cap, retries, error handling |
| ToolMessage loop (max 3 rounds) | ✅ | Test confirms, real run used 1 round |
| Deterministic fallback | ✅ | Triggers on zero tools or exception, tested |
| Tool calls in fetch_notes | ✅ | `🔧 Tool call: search_jobs(what='...', where='...', page=N)` |
| Tests (5) | ✅ | All pass in 8.50s |
| No update_state | ✅ | Verified - only Command(resume) used |

**Committed**: `feat: bind adzuna tool to model with deterministic fallback`

**Phase 1.7 complete. Ready for Phase 2!** 🚀
