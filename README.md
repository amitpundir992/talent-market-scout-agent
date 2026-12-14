# Talent Market Scout Agent

An AI-powered hiring market research agent built with LangGraph that analyzes job postings to generate comprehensive market briefs. It handles ambiguous requests through human-in-the-loop clarification, searches job boards, analyzes postings with LLM-powered relevance filtering, and produces executive summaries with salary insights, demand metrics, and skill analysis.

## Architecture

```mermaid
graph TD
    Start([Start]) --> Intake[intake: Parse request]
    Intake --> Clarify[clarify: Check clarity]
    
    Clarify -->|is_clear=True| Plan[plan: Generate SearchPlan + RoleProfile]
    Clarify -->|is_clear=False| Interrupt{Interrupt for answers}
    Interrupt --> Plan
    
    Plan --> Fetch[fetch: Execute searches with tool calling]
    Fetch --> Analyse[analyse: Batch LLM relevance + facts]
    Analyse --> Enough{n_relevant >= 15?}
    
    Enough -->|Yes| Merge[merge: Aggregate analysis]
    Enough -->|No, retry < 2| Plan
    Enough -->|No, retry >= 2| Merge
    
    Merge --> Brief[brief: Generate market brief]
    Brief --> End([End])
    
    style Interrupt fill:#ffe6e6
    style Enough fill:#fff4e6
```

## What It Does

1. **Parses** ambiguous hiring requests (e.g., "Engineer, Texas")
2. **Clarifies** via human-in-the-loop interrupt if needed (domain, location, seniority)
3. **Plans** search queries and builds a RoleProfile with core title patterns and exclude terms
4. **Fetches** job postings from Adzuna API (with LLM tool calling + deterministic coverage gap fill)
5. **Analyzes** postings in batches using title-based rules (core/exclude) + LLM judgment for borderline cases
6. **Generates** a market brief with:
   - Demand metrics (n_core, n_adjacent, 7-day recency)
   - Salary insights (percentiles when n_disclosed ≥ 10, else min/max or insufficient)
   - Top skills extracted from descriptions
   - Hiring outlook (Favourable, Competitive, Hard to fill)

## Setup

### Requirements
- **Python**: 3.11+
- **Dependencies**: Install with:
  ```bash
  pip install -e .
  ```

### Configuration
1. Copy `.env.example` to `.env`
2. Add your API keys:
   - **Adzuna**: Get keys from [https://developer.adzuna.com/](https://developer.adzuna.com/)
   - **LLM Provider**: Set `LLM_PROVIDER` (google/anthropic/openai) and the corresponding API key

Example `.env`:
```env
ADZUNA_APP_ID=your_app_id_here
ADZUNA_APP_KEY=your_app_key_here

LLM_PROVIDER=google
GOOGLE_API_KEY=your_google_api_key_here
LLM_MODEL=gemini-2.0-flash-exp
```

## Usage

### Basic Run (Clear Request)
```bash
python -m scout.cli "Data Analyst, Bangalore"
```

If the request is clear, the agent proceeds directly to search.

### Ambiguous Request (Pre-supplied Answers)
```bash
python -m scout.cli "Engineer, Texas" --answers-file answers.json
```

**answers.json** (list or object):
```json
["Software Engineer", "Austin", "Senior"]
```

or

```json
{
  "1": "Software Engineer",
  "2": "Austin",
  "3": "Senior"
}
```

### Save Output to Directory
```bash
python -m scout.cli "Data Analyst, Bangalore" --out-dir output/
```

Saves:
- `brief.json` - Structured market brief
- `brief.md` - Markdown report
- `transcript.md` - Questions asked and answers given (or "No clarification needed")

## Typed State

| Field | Type | Description |
|-------|------|-------------|
| `raw_request` | str | Original user request |
| `parsed_request` | dict | Structured fields: role, location, country, currency |
| `needs_clarification` | bool | True if request is ambiguous |
| `questions` | list[str] | Clarifying questions (max 3) |
| `answers` | dict[str, str] | User answers by question index |
| `search_plan` | dict | LLM-generated queries, max_pages |
| `role_profile` | dict | core_title_patterns, exclude_title_terms, role_definition |
| `postings` | list[dict] | Fetched job postings |
| `posting_facts` | list[dict] | Analyzed facts per posting (relevance, title, seniority, skills) |
| `analysis` | dict | Aggregated stats: n_core, n_adjacent, salary_stats, skill_counts |
| `brief` | dict | Final market brief |
| `run_notes` | list[str] | Log messages from each node |
| `fetch_notes` | list[str] | Fetch-specific logs |
| `thin_data` | bool | True if n_relevant < 15 (triggers retry) |
| `retry_count` | int | Search broadening attempts |
| `llm_calls` | int | Total LLM API calls made |

## Confidence Thresholds

Insight confidence is based on sample size (n_postings):

| Confidence | n_postings | Rationale |
|------------|------------|-----------|
| **High** | ≥ 30 | Large enough for stable market signal |
| **Medium** | 10-29 | Directional signal, some variance |
| **Low** | < 10 | Noisy, unreliable |

Salary transparency insights always use **Low** confidence (disclosure is behavior, not demand).

## Salary Rules

- **Percentiles (P25-P75)**: Only when `n_disclosed ≥ 10` (sufficient data)
- **Min-Max range**: When `3 ≤ n_disclosed < 10` (limited data)
- **Insufficient**: When `n_disclosed < 3`

This prevents reporting unreliable percentiles from tiny samples.

## Known Limitations

1. **500-char description truncation**: Adzuna descriptions are truncated to reduce LLM costs, so skill extraction is a lower bound.
2. **LLM variance**: Adjacent role counts vary between runs (~±20%) due to model non-determinism.
3. **Adzuna salary sparsity**: In India, only ~4% of postings disclose salary (vs ~15-25% in US/UK).
4. **Sequential batches**: Analyze node runs sequentially (not parallel) to stay within free-tier rate limits.
5. **No Send fan-out**: Fetch and analyse are single-threaded; could parallelize with LangGraph Send.
6. **Title-based relevance**: Postings are judged by normalized title + LLM for borderline cases. Full-text semantic search not implemented.
7. **No web UI**: CLI only (Streamlit UI planned).

## Running Tests

Run the full test suite:
```bash
pytest
```

Quick run (no verbose output):
```bash
pytest -q
```

Run specific test file:
```bash
pytest tests/test_quota_detection.py -v
```

## Examples

See `samples/` for example outputs:
- **run1_clear_data-analyst-bangalore/**: Clear request, no clarification
- **run2_ambiguous_engineer-texas/**: Ambiguous request, 3 questions asked

## License

MIT
