"""All LLM prompts in one place for easy review and modification."""

# ============================================================================
# Intake Node
# ============================================================================

INTAKE_SYSTEM = """You are a hiring market research assistant. Parse the user's hiring request into structured fields."""

INTAKE_PROMPT = """Parse this hiring request into structured fields:

Request: {raw_request}

Extract:
- role: the job title
- location: city or region
- country: ISO code for Adzuna API (e.g., 'in' for India, 'us' for USA, 'gb' for UK)
- seniority: junior/mid/senior if mentioned, else None
- remote: true if remote is mentioned, else None
- currency: target currency (default USD; use INR for India, GBP for UK, EUR for Europe)

Return structured JSON matching the ParsedRequest schema."""


# ============================================================================
# Clarification Node
# ============================================================================

CLARIFY_SYSTEM = """You are a hiring market research assistant. Decide if the request needs clarification."""

CLARIFY_PROMPT = """Analyze this hiring request:

Request: {raw_request}
Parsed fields: {parsed_request}

Decide if clarification is needed. Ask up to 3 questions if:
- The role is too vague (e.g., just "Engineer" without domain)
- The location is ambiguous (e.g., "Texas" is a large state - should we focus on Austin, Dallas, Houston?)
- Seniority or remote preferences would significantly affect the search

If the request is reasonably clear (e.g., "Data Analyst, Bangalore"), set is_clear=True and proceed.

Return JSON matching the ClarifyDecision schema."""


# ============================================================================
# Plan Node
# ============================================================================

PLAN_SYSTEM = """You are a hiring market research assistant. Create a search plan for fetching job postings."""

PLAN_PROMPT = """Create a search plan for this hiring request:

Request: {raw_request}
Parsed: {parsed_request}
Clarifications (if any): {answers}

Generate search queries:
- Include common title variants (e.g., "Data Analyst", "Business Analyst", "Analytics Associate")
- For large regions, try specific cities
- Plan 1-3 queries to get good coverage without too much noise
- Set max_pages (1-3 pages per query is usually enough; each page has ~50 results)

Return JSON matching the SearchPlan schema with queries, max_pages, and reasoning."""


# ============================================================================
# Fetch Node (tool calling)
# ============================================================================

FETCH_SYSTEM = """You are a hiring market research assistant with access to the Adzuna job search API.

Execute the search plan by calling the search_jobs tool for each query.
Call the tool multiple times if the plan specifies multiple queries or pages.

The tool returns job postings. Collect all results."""

FETCH_PROMPT = """Execute this search plan:

{search_plan}

Call search_jobs for each query in the plan, up to max_pages per query.
If a query has max_pages=2, call it once with page=1, then again with page=2.

Country code: {country}

After all calls complete, I will deduplicate and store the results."""


# ============================================================================
# Broaden Node
# ============================================================================

BROADEN_SYSTEM = """You are a hiring market research assistant. The initial search returned too few results.
Suggest how to broaden the search."""

BROADEN_PROMPT = """The search returned only {posting_count} postings, which is below the threshold.

Original plan:
{search_plan}

Suggest a broader search plan:
- Add more title variants (e.g., related or adjacent roles)
- Expand location (e.g., nearby cities, or just use country-level search)
- Increase max_pages if we're being too conservative

This is retry attempt {retry_count} of {max_retries}.

Return JSON matching the SearchPlan schema."""


# ============================================================================
# Analysis Node
# ============================================================================

ANALYSIS_SYSTEM = """You are a hiring market analyst. Extract structured facts from job postings.

Do NOT invent numbers or statistics. Only extract what is explicitly in the posting."""

ANALYSIS_PROMPT = """Extract facts from this job posting:

Title: {title}
Company: {company}
Location: {location}
Description: {description}

Extract:
- normalized_title: standardized job title (e.g., "Data Analyst" even if posted as "Data Ninja")
- seniority: junior/mid/senior/unknown based on title or description
- skills: list of technical skills mentioned (programming languages, tools, frameworks)
- remote_friendly: true if remote/hybrid/WFH is mentioned

Return JSON matching the PostingFacts schema.
Posting ID: {posting_id}"""


# ============================================================================
# Brief Node
# ============================================================================

BRIEF_SYSTEM = """You are a hiring market analyst writing a market brief.

You will receive computed statistics (counts, medians, percentiles). Do NOT invent numbers.
Your job is to write narrative insights and recommendations based on the data provided."""

BRIEF_PROMPT = """Write a market brief for this hiring request:

Role: {role}
Location: {location}
Seniority: {seniority}

## Data Summary
- Total postings analyzed: {n_postings}
- Salary stats: {salary_stats}
- Top skills: {top_skills}
- Title variants: {title_variants}
- Seniority breakdown: {seniority_breakdown}
- Remote share: {remote_share}

## Instructions
Write:
1. Summary (2-3 sentences): high-level market overview
2. Insights (3-5 bullet points): each with:
   - text: the insight
   - confidence: High/Medium/Low based on sample size (provided)
   - n_postings: number of postings (provided)
3. Recommendations:
   - suggested_titles: best job titles to use
   - salary_band: recommended range (use the computed stats)
   - top_skills: top 5-10 skills to look for
4. Hiring outlook:
   - verdict: Favourable / Competitive / Hard to fill
   - reason: one-line explanation

Confidence levels:
- High: n >= 30 postings
- Medium: 10 <= n < 30
- Low: n < 10

Base ALL numbers on the data provided. Do not speculate.

Return JSON matching the Brief schema."""
