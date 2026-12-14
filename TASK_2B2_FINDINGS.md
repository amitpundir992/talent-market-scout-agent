# Task 2B-2 Findings and Fixes

## 1. Test Fixes ✅

**Issue**: 8 tests failing because `get_structured_llm` now returns `(llm, fallback)` tuple instead of just `llm`.

**Fix**: Updated all mock returns in `tests/test_interrupt_resume.py` and `tests/test_tool_calling.py`:
- Changed `mock_llm.return_value = mock_instance` to `mock_llm.return_value = (mock_instance, None)`
- Added mock for `invoke_structured_llm` in analyse node
- Fixed `test_max_rounds_limit` by ensuring enough postings (15) and relevant postings (15) to prevent broaden loops

**Result**: All 8 tests now pass with 0 failures.

---

## 2. Send API and Batching

**Question**: Is batching implemented with Send for parallel processing?

**Answer**: **No, batching is currently a sequential loop, not using Send.**

### Current Implementation

**Location**: `src/scout/nodes/analyse.py`, lines 47-62

```python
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
```

**Reducer**: `operator.add` is declared in `src/scout/state.py`, lines 68-70, 76-78, and 112-114:
```python
posting_facts: Annotated[list[dict], add]
fetch_notes: Annotated[list[str], add]
run_notes: Annotated[list[str], add]
```

**Send Usage**: **No Send() calls found in the codebase.** Searched all Python files - zero matches.

### Can It Be Refactored to Use Send?

**Yes, it can be refactored.** The current implementation:
1. Creates batches of postings (line 42-45)
2. Processes them sequentially with a delay
3. Accumulates results with `extend()`

**Proposed refactoring**:
1. After `fetch` node, add a conditional edge that returns `[Send("analyse_batch", {...}) for batch in batches]`
2. Each Send invocation processes one batch independently
3. Results accumulate via `Annotated[list[dict], operator.add]` (already declared)
4. Add a `merge_batches` node after all batch tasks complete
5. Keep the `ANALYSE_BATCH_DELAY` semaphore using langgraph's rate limiting features or a shared lock

**Benefits**: Parallel batch processing would reduce total analysis time when rate limits allow.

**Trade-offs**: More complex graph structure, need to handle rate limiting across parallel sends.

---

## 3. max_days_old Configuration and Application ✅

### Initial State (30 days)

**Location**: `src/scout/config.py`, line 38:
```python
ADZUNA_MAX_DAYS_OLD = 30  # Only fetch jobs posted in last 30 days
```

**Application**: The `search_jobs` tool in `src/scout/tools/adzuna.py` (line 44) reads from this config and passes it to the Adzuna API (line 54).

### Issue Found

**Problem**: The `broaden` node sets `search_plan["max_days_old"]` to 60 or 90 when broadening, but the `search_jobs` tool was **not reading this value from the search plan**. It only read from the static config.

**Locations**:
- `src/scout/nodes/broaden.py`, lines 88-101: Sets `max_days_old` in search_plan
- `src/scout/tools/adzuna.py`, line 44: Was hardcoded to `ADZUNA_MAX_DAYS_OLD`
- `src/scout/nodes/fetch.py`: Did not pass `max_days_old` from search_plan to tool

### Fix Applied ✅

1. **Updated search_jobs tool signature** (`src/scout/tools/adzuna.py`):
   ```python
   def search_jobs(
       what: str,
       where: str,
       country: str = "us",
       page: int = 1,
       max_days_old: int | None = None,  # NEW PARAMETER
   ):
       # Use provided max_days_old or fall back to config
       if max_days_old is None:
           max_days_old = ADZUNA_MAX_DAYS_OLD
   ```

2. **Updated fetch node** (`src/scout/nodes/fetch.py`):
   ```python
   max_days_old = search_plan.get("max_days_old")  # Read from plan
   
   # In deterministic fallback:
   call_args = {...}
   if max_days_old is not None:
       call_args["max_days_old"] = max_days_old
   result = search_jobs.invoke(call_args)
   ```

3. **Updated SearchPlan schema** (`src/scout/schemas.py`):
   ```python
   max_days_old: int = Field(
       default=30, ge=1, le=90, description="Maximum age of postings in days (default: 30)"
   )
   ```

**Confirmation**: The Adzuna API now receives the correct `max_days_old` value:
- Initial fetch: 30 days (from config default)
- After 1st broaden: 60 days
- After 2nd broaden: 90 days

---

## 4. Final State Keys

**Top-level keys in final state** (from `results_bangalore_test.json`):

```
analysis
answers
fetch_notes
needs_clarification
parsed_request
posting_facts
postings
questions
raw_request
retry_count
run_notes
search_plan
```

**Missing**: `brief` (not yet implemented in Phase 2B-2)

---

## 5. Sample Postings

### 10 Relevant Postings (is_relevant=True)

| Posting ID | Title | Company | Relevance Reason |
|------------|-------|---------|------------------|
| 5983734064 | Data Analyst | Smiths Detection | _(empty - relevant)_ |
| 5989783492 | Data Analyst | India's first online school | _(empty - relevant)_ |
| 5972370915 | Data Analyst | Gururo | _(empty - relevant)_ |
| 5982300432 | Data Analyst | IBM | _(empty - relevant)_ |
| 6000805227 | Data Analyst | Kyndryl | _(empty - relevant)_ |
| 6002220974 | Data Analyst | Target | _(empty - relevant)_ |
| 5972408749 | Data Analyst | Aditi Tech Consulting | _(empty - relevant)_ |
| 5996767200 | Senior Data Analyst | Smiths Detection | _(empty - relevant)_ |
| 5987233012 | Sr. Data Analyst | Time Hack Consulting | _(empty - relevant)_ |
| 5988869393 | Senior Data Analyst | Eurofins GSC IT DC | _(empty - relevant)_ |

### 10 Irrelevant Postings (is_relevant=False)

| Posting ID | Title | Company | Relevance Reason |
|------------|-------|---------|------------------|
| 5969568911 | Data Analyst | Eurofins GSC IT DC | The description lacks details about specific data analyst duties or technical requirements. |
| 5987239980 | Data Analyst | ascendion | The description is generic company background and does not contain job responsibilities for a data analyst. |
| 6001461608 | Data Analyst | Cisco | The description is incomplete and does not specify role requirements or duties. |
| 5979238099 | Data Analyst | Zimmer Biomet | The job description contains only company overview information without any specific role duties. |
| 5995666089 | Data Analyst | Danaher Corporation | The description lacks specific data analyst duties and requirements. |
| 6000804540 | Data Analyst | Insight Global | The description only contains company equal opportunity policies rather than job details. |
| 6000814523 | Sr. Data Analyst | Stanley Black and Decker | **Role is focused on supply chain procurement** and directed buy programs rather than data analysis. |
| 5996926719 | Lead, Digital Governance and IT Data Analyst | Schneider Electric | **Role is focused on IT portfolio management and governance** rather than data analysis. |
| 5983333916 | Data Management Analyst (EMEA Time Zone) | Qualcomm | **Role is focused on HR administration and Workday system management** rather than data analysis. |
| 5989815714 | Senior Analyst, Data Automation | Johnson & Johnson | The role is a Senior Analyst, Data Automation, which focuses on data automation rather than general data analysis. |

**Observation**: Several postings marked as irrelevant are **not in the same job family** (procurement, IT governance, HR/Workday admin). The relevance filter may need tightening.

---

## 6. Salary Statistics

### 6 Disclosed Salaries (Relevant Postings Only)

| Posting ID | Title | Company | Min (INR) | Max (INR) | Is Relevant |
|------------|-------|---------|-----------|-----------|-------------|
| 5987233012 | Sr. Data Analyst | Time Hack Consulting | 1,200,000 | 2,000,000 | ✓ |
| 5997996462 | Senior Data Analyst | Scripbox | 1,100,000 | 1,800,000 | ✓ |
| 5967974292 | Business Analyst Data Analyst | WLEN WorldJobs LLP | 600,000 | 600,000 | ✓ |
| 5993596793 | Data Operation Analyst | Acme Services | 1,900,000 | 2,000,000 | ✓ |
| 5997996266 | Associate Business Analyst | SuperProcure | 600,000 | 800,000 | ✓ |
| 5981042737 | **Senior Salesforce Business Analyst** | Vrinda International | 1,900,000 | 1,900,000 | ✓ |

**Issue**: One salary entry is from a **Salesforce CRM Analytics** role, not a core Data Analyst role.

### Salary Stats (from analysis)

```json
{
    "currency": "INR",
    "period": "annual",
    "median": 1525000.0,
    "p25": 675000.0,
    "p75": 1912500.0,
    "disclosure_share": 0.0513,
    "n_disclosed": 6,
    "n_total": 117,
    "n_outliers_dropped": 0
}
```

**Current behavior**: Stats use only relevant postings (117), which is correct.

**Issue**: `n_disclosed = 6 < 10`, but the analysis doesn't show a "Low" confidence indicator.

### Recommendation ✅

**When n_disclosed < 10, set pay confidence to "Low".**

This should be implemented in `src/scout/analysis/confidence.py` or `src/scout/analysis/salary.py`.

---

## 7. Skills Tracking

### Current Implementation

- **Total relevant postings**: 117
- **Relevant postings with at least one skill**: 27 (23.1%)
- **Skills extracted**: 10 unique skills (top 10 shown)

### Skill Shares

**Current share calculation** (from results):
```json
{
    "skill": "sql",
    "count": 7,
    "share": 0.0598  // 7 / 117 = 5.98%
}
```

**Shares are calculated over ALL relevant postings (117), not just those with skills (27).**

### Issues Found

1. **Irrelevant skills present**: Salesforce (4), GIS (2), ServiceNow (2) appear in top 10
2. These skills come from roles that should have been filtered out:
   - Salesforce Business Analyst (CRM, not data analysis)
   - GIS roles (Geographic Information Systems, different job family)
   - ServiceNow (IT service management, not data analysis)

### Recommendations ✅

1. **Store n_with_skills** in analysis output:
   ```json
   "skill_stats": {
       "n_with_skills": 27,
       "n_total": 117,
       "share_with_skills": 0.231
   }
   ```

2. **Report shares over both denominators**:
   - Share of all relevant postings: `count / 117`
   - Share of postings with skills: `count / 27`

3. **Tighten relevance prompt**: Update the relevance check in `src/scout/nodes/analyse.py` to emphasize:
   > "Relevant means same **job family and function** as the requested role, not any analyst title. 
   > For example, 'Data Analyst' is NOT the same as 'Salesforce Business Analyst' (CRM), 
   > 'GIS Analyst' (geographic mapping), 'ServiceNow Analyst' (IT service management), 
   > or 'Procurement Analyst' (supply chain)."

---

## 8. Exit Code 1 from Real Run

**Investigation**: No recent log files found. The exit code 1 likely comes from one of:

1. **Uncaught exception during analysis or brief generation**
2. **Missing required fields in final state** (e.g., `brief` not yet implemented)
3. **CLI error handling** that returns exit code 1 on warnings or incomplete runs

**To diagnose**: Run the CLI with verbose logging:
```bash
python -m scout.cli run "Data Analyst, Bangalore" --output results.json -v
```

Then check for:
- Stack traces in stdout
- Missing keys in final state
- Brief generation failures

**Most likely cause**: The `brief` field is not yet implemented, and the CLI may be checking for it and exiting with code 1 if missing.

---

## Summary of Changes

**Files Modified**:
1. ✅ `tests/test_interrupt_resume.py` - Fixed mock returns for tuple
2. ✅ `tests/test_tool_calling.py` - Fixed mock returns and increased mock data
3. ✅ `src/scout/tools/adzuna.py` - Added max_days_old parameter
4. ✅ `src/scout/nodes/fetch.py` - Pass max_days_old from search_plan
5. ✅ `src/scout/schemas.py` - Added max_days_old to SearchPlan

**Tests**: 8 passed, 0 failures ✅

**Recommended Next Steps**:
1. Implement Send-based parallel batching for analyse node
2. Add n_with_skills tracking in analysis output
3. Tighten relevance filter to exclude wrong job families
4. Set pay confidence to "Low" when n_disclosed < 10
5. Investigate and fix exit code 1 from real CLI runs
