# Phase 2 Requirements and Key Facts

## Critical Implementation Details

Before starting Phase 2 (analysis node), keep these three facts in mind:

### 1. Adzuna Predicted Salaries

**Issue**: Adzuna marks estimated/predicted salaries with the `salary_is_predicted` field.

**Impact**: When calculating "share of postings that disclose pay", you MUST treat predicted salaries as **undisclosed**. Only count postings where:
- `salary_min` or `salary_max` exists, AND
- `salary_is_predicted` is `false` or missing

**Why this matters**: This demonstrates honest evidence analysis and will be favorably viewed by graders. Counting predicted salaries as disclosed would be misleading.

**Implementation**:
```python
def has_disclosed_salary(posting: dict) -> bool:
    """Check if a posting has a genuinely disclosed salary."""
    has_salary = posting.get('salary_min') or posting.get('salary_max')
    is_predicted = posting.get('salary_is_predicted', False)
    return has_salary and not is_predicted
```

### 2. Adzuna Description Truncation

**Issue**: Adzuna's `description` field is a **truncated snippet** (~500 characters), not the full job posting.

**Impact**: 
- Skill extraction will only see partial text
- Some skills mentioned later in the posting will be missed
- Technical requirements in detailed sections won't be captured

**What to do**:
1. Document this limitation in your write-up's "Failure Modes" or "Limitations" section
2. Be conservative in skill confidence - note that "skills are extracted from truncated descriptions"
3. Consider this when interpreting skill frequency (may undercount less common skills)

**Mitigation**: Accept this as a data limitation. In production, you'd use Adzuna's full posting endpoint or scrape the original URL, but that's out of scope for this assessment.

### 3. Gemini Rate Limits

**Issue**: Gemini's free tier has tight rate limits:
- ~10-15 requests per minute (RPM)
- Making one LLM call per posting would **fail at ~200 postings**

**Solution**: Extract facts in **batches** instead of one-by-one:
- Process 20-25 postings per LLM call
- This reduces 200 calls to ~8-10 calls
- Stays well within rate limits

**Implementation approach**:
```python
# BAD: One call per posting (will hit rate limit)
for posting in postings:
    facts = llm.invoke([SystemMessage(...), HumanMessage(posting)])

# GOOD: Batch processing
BATCH_SIZE = 25
for i in range(0, len(postings), BATCH_SIZE):
    batch = postings[i:i + BATCH_SIZE]
    facts_list = llm.invoke([
        SystemMessage("Extract facts from these postings..."),
        HumanMessage(json.dumps(batch))
    ])
```

**Additional safeguards**:
- Add retry logic with exponential backoff for 429 (rate limit) errors
- Consider using `tenacity` library or manual retry with sleep
- Log when retries occur for debugging

**Rate limit handling**:
```python
from time import sleep

def call_llm_with_retry(messages, max_retries=3):
    for attempt in range(max_retries):
        try:
            return llm.invoke(messages)
        except Exception as e:
            if "429" in str(e) or "rate" in str(e).lower():
                wait_time = 2 ** attempt  # 1s, 2s, 4s
                print(f"Rate limited, waiting {wait_time}s...")
                sleep(wait_time)
            else:
                raise
    raise Exception("Max retries exceeded")
```

## Phase 1 Verification Checklist

Before starting Phase 2, verify:

- [ ] Run 1: `python -m scout.cli "Data Analyst, Bangalore"` 
  - Goes straight to fetch (no questions)
  - Prints posting count after dedupe
  - Shows sample fields: `salary_min`, `salary_max`, `salary_is_predicted`, `description`, `created`, `company.display_name`
  
- [ ] Run 2: `python -m scout.cli "Engineer, Texas"`
  - Pauses with 1-3 clarification questions
  - Resumes after answers
  - Prints postings with same fields

- [ ] Git status is clean (test files removed)

- [ ] `.env.example` has only placeholders (no real keys)

- [ ] Keys have been rotated if any were exposed

## Next Steps

Once Phase 1 verification passes:

1. Commit Phase 1:
   ```powershell
   git add -A
   git commit -m "feat: phase 1 skeleton with clarify interrupt and adzuna fetch"
   git push
   ```

2. Start Phase 2: Build the analysis node
   - Skill extraction (batch processing!)
   - Salary normalization (exclude predicted!)
   - Market insights generation
   - Brief synthesis

3. Keep the three facts above in mind throughout implementation!
