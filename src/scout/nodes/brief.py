"""Brief generation node: produce final market brief from analysis."""

import json
import logging
from pathlib import Path

from scout.state import GraphState
from scout.schemas import Brief, Insight, Recommendations, HiringOutlook, RunNotes
from scout.llm import get_structured_llm, invoke_structured_llm
from scout.analysis.confidence import confidence_for
from scout.config import MIN_RELEVANT

logger = logging.getLogger(__name__)


BRIEF_SYSTEM_PROMPT = """You are a hiring market research analyst producing executive briefs.

You will receive precomputed market analysis as JSON. Your task is to write a narrative brief.

RULES:
1. Use ONLY numbers from the provided JSON. Do not invent or estimate figures.
2. When pay data is insufficient (n_disclosed < 10), do NOT mention median or percentiles.
3. For skills, quote share_of_postings_with_skills and state it's a lower bound.
4. Do NOT make "100% posted in last 30 days" an insight (search window is 30 days).
5. Report volume (n_core + n_adjacent) and 7-day share instead.
6. Lead with n_core (stable count) plus "about N adjacent roles (LLM-judged, varies run to run)" ONLY if n_adjacent > 0.
7. Never blend core and adjacent counts into one number.
8. Salary transparency insight confidence is based on n_disclosed like other insights.
9. Outlook reason uses demand volume and recency ONLY (not pay transparency).

HIRING OUTLOOK RUBRIC:
- **Favourable**: Low demand (<20 postings) OR most postings >7 days old (cooling market)
- **Competitive**: Moderate demand (20-50 postings) OR balanced recency
- **Hard to fill**: High demand (>50 postings) AND high 7-day share (>40%)
"""


def brief_node(state: GraphState) -> dict:
    """
    Generate final market brief from analysis.
    
    The LLM receives precomputed analysis as JSON and writes narrative.
    Post-validation ensures:
    - Every insight's n_postings <= n_relevant
    - Confidence overwritten by confidence_for(n_postings)
    - salary_band overwritten from P25-P75 or "Limited/Insufficient pay data"
    - top_skills restricted to computed skills
    - All overrides logged in run_notes
    
    Args:
        state: Current graph state with analysis, parsed_request, postings, etc.
    
    Returns:
        Updates: brief (dict), run_notes
    """
    
    analysis = state["analysis"]
    parsed_request = state["parsed_request"]
    search_plan = state["search_plan"]
    postings = state.get("postings", [])
    fetch_notes = state.get("fetch_notes", [])
    posting_facts = state.get("posting_facts", [])
    
    role = parsed_request.get("role", "")
    location = parsed_request.get("location", "")
    country = parsed_request.get("country", "")
    currency = parsed_request.get("currency", "USD")
    seniority = parsed_request.get("seniority")
    
    n_relevant = analysis["n_relevant"]
    n_analysed = analysis["n_analysed"]
    n_core = analysis.get("n_core", 0)
    n_adjacent = analysis.get("n_adjacent", 0)
    n_title_only = analysis.get("n_title_only", 0)
    n_with_skills = analysis.get("n_with_skills", 0)
    
    salary_stats = analysis.get("salary_stats")
    demand_stats = analysis.get("demand_stats")
    skill_counts = analysis.get("skill_counts", [])
    
    max_days_old = search_plan.get("max_days_old", 30)
    
    brief_notes = []
    
    # Check for insufficient data
    if n_relevant < MIN_RELEVANT:
        brief_notes.append(f"⚠️  Insufficient data: only {n_relevant} relevant postings (minimum {MIN_RELEVANT} required)")
        
        # Build minimal brief with "Insufficient data" verdict
        minimal_brief = {
            "summary": f"Market analysis for {role} in {location} yielded insufficient data ({n_relevant} relevant postings found, minimum {MIN_RELEVANT} required).",
            "insights": [
                {
                    "statement": f"Only {n_relevant} relevant postings found",
                    "confidence": "Low",
                    "n_postings": n_relevant,
                    "evidence": f"Analyzed {n_analysed} postings, only {n_relevant} matched {role} criteria",
                }
            ],
            "recommendations": {
                "job_title": role,
                "salary_band": "Insufficient data",
                "top_skills": [],
            },
            "hiring_outlook": {
                "verdict": "Insufficient data",
                "one_line_reason": f"Only {n_relevant} relevant postings found (minimum {MIN_RELEVANT} required for analysis)",
            },
            "run_notes": _build_run_notes(state, []),
        }
        
        return {
            "brief": minimal_brief,
            "run_notes": brief_notes,
        }
    
    # Build analysis summary for LLM
    analysis_json = {
        "request": {
            "role": role,
            "location": location,
            "country": country,
            "seniority": seniority,
        },
        "volume": {
            "n_core": n_core,
            "n_adjacent": n_adjacent,
            "n_relevant": n_relevant,
            "n_analysed": n_analysed,
        },
        "demand": demand_stats,
        "salary": salary_stats,
        "skills": skill_counts[:10],  # Top 10
        "n_with_skills": n_with_skills,
        "max_days_old": max_days_old,
    }
    
    # Build prompt
    prompt = f"""Generate a market brief for hiring {role} in {location}.

Here is the precomputed analysis (JSON):

```json
{json.dumps(analysis_json, indent=2)}
```

Write a brief with:

1. **summary**: 2-3 sentence overview of the market
   - Format salary numbers with thousands separators (e.g., "135,000 USD" not "135000 USD")
2. **insights**: 3-5 key insights (each with statement, confidence, n_postings, evidence)
   - Lead demand insight with n_core (stable) + "about N adjacent roles (LLM-judged, varies)" ONLY if n_adjacent > 0
   - If n_adjacent == 0, just state n_core or n_relevant without mentioning adjacent
   - DO NOT blend core and adjacent into one number
   - For skills, quote share_of_postings_with_skills and say it's a lower bound
   - Pay insights only if n_disclosed >= 10; otherwise note "Limited pay data"
   - Report 7-day share, NOT "100% in last 30 days" (search window is 30 days)
   - Salary transparency insight confidence is based on n_disclosed like other insights
3. **recommendations**:
   - job_title: single most common title (e.g., "Data Analyst")
   - salary_band: "To be validated" (will be overwritten)
   - top_skills: top 5-10 skills from the JSON
4. **hiring_outlook**:
   - verdict: "Favourable", "Competitive", or "Hard to fill"
   - one_line_reason: based on demand VOLUME and 7-day RECENCY only (NOT pay transparency)

Use the rubric in the system prompt to decide hiring outlook."""
    
    # Get structured LLM
    llm, fallback = get_structured_llm(Brief, temperature=0.3, max_retries=2)
    
    # Build messages with system prompt
    messages = [
        {"role": "system", "content": BRIEF_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    
    # Invoke with retry
    result, error = invoke_structured_llm(
        llm, messages, fallback_llm=fallback, max_retries=2
    )
    
    if error:
        brief_notes.append(f"❌ Brief generation failed: {error}")
        logger.error(f"Brief generation failed: {error}")
        
        # Return minimal brief
        return {
            "brief": {
                "summary": f"Market analysis for {role} in {location} failed.",
                "insights": [],
                "recommendations": {
                    "job_title": role,
                    "salary_band": "Insufficient data",
                    "top_skills": [],
                },
                "hiring_outlook": {
                    "verdict": "Competitive",
                    "one_line_reason": "Analysis failed",
                },
                "run_notes": _build_run_notes(state, brief_notes),
            },
            "run_notes": brief_notes,
        }
    
    # Post-validation and overrides
    brief: Brief = result
    overrides = []
    
    # 1. Validate and fix insights
    for insight in brief.insights:
        # Clamp n_postings to n_relevant
        if insight.n_postings > n_relevant:
            overrides.append(
                f"Insight n_postings clamped: {insight.n_postings} → {n_relevant}"
            )
            insight.n_postings = n_relevant
        
        # Force Low confidence for salary transparency insights only when n_disclosed < 10
        if any(keyword in insight.statement.lower() for keyword in ["salary", "pay", "compensation", "disclosed", "transparency"]):
            # Only force Low if we have insufficient salary data
            n_disclosed = salary_stats.get("n_disclosed", 0) if salary_stats else 0
            if n_disclosed < 10 and insight.confidence != "Low":
                overrides.append(
                    f"Salary transparency insight confidence forced to Low (was {insight.confidence}, n_disclosed={n_disclosed})"
                )
                insight.confidence = "Low"
        else:
            # Overwrite confidence based on n_postings for other insights
            computed_confidence = confidence_for(insight.n_postings)
            if insight.confidence != computed_confidence:
                overrides.append(
                    f"Insight confidence overwritten: {insight.confidence} → {computed_confidence} (n={insight.n_postings})"
                )
                insight.confidence = computed_confidence
    
    # 2. Overwrite salary_band
    if salary_stats and salary_stats.get("n_disclosed", 0) >= 10:
        # Sufficient data: use P25-P75
        p25 = salary_stats["p25"]
        p75 = salary_stats["p75"]
        
        if currency == "INR":
            salary_band = f"₹{p25/100000:.1f}L-₹{p75/100000:.1f}L annually"
        else:
            salary_band = f"{currency} {p25/1000:.0f}k-{p75/1000:.0f}k annually"
        
        overrides.append(f"salary_band overwritten: computed P25-P75")
    elif salary_stats and salary_stats.get("n_disclosed", 0) >= 3:
        # 3-9 disclosed: Limited data
        n_disclosed = salary_stats["n_disclosed"]
        min_seen = salary_stats.get("min_seen")
        max_seen = salary_stats.get("max_seen")
        
        if min_seen and max_seen:
            if currency == "INR":
                salary_band = f"Limited pay data (n={n_disclosed}): ₹{min_seen/100000:.1f}L-₹{max_seen/100000:.1f}L seen"
            else:
                salary_band = f"Limited pay data (n={n_disclosed}): {currency} {min_seen/1000:.0f}k-{max_seen/1000:.0f}k seen"
        else:
            salary_band = f"Limited pay data (n={n_disclosed})"
        
        overrides.append(f"salary_band overwritten: limited data (n={n_disclosed})")
    else:
        # < 3 disclosed: Insufficient
        n_disclosed = salary_stats.get("n_disclosed", 0) if salary_stats else 0
        salary_band = f"Insufficient pay data (n={n_disclosed})"
        overrides.append(f"salary_band overwritten: insufficient data (n={n_disclosed})")
    
    brief.recommendations.salary_band = salary_band
    
    # 3. Restrict top_skills to computed skills
    computed_skills = [sc["skill"] for sc in skill_counts[:10]]
    llm_skills = brief.recommendations.top_skills[:10]
    
    # Keep only skills that are in computed list
    restricted_skills = [s for s in llm_skills if s in computed_skills]
    
    # Fill up to 10 with computed skills not yet included
    for skill in computed_skills:
        if skill not in restricted_skills and len(restricted_skills) < 10:
            restricted_skills.append(skill)
    
    if set(restricted_skills) != set(llm_skills):
        overrides.append(f"top_skills restricted to computed skills: {len(restricted_skills)} of {len(llm_skills)}")
    
    brief.recommendations.top_skills = restricted_skills
    
    # 4. Validate hiring_outlook verdict
    valid_verdicts = ["Favourable", "Competitive", "Hard to fill", "Insufficient data"]
    if brief.hiring_outlook.verdict not in valid_verdicts:
        overrides.append(
            f"hiring_outlook.verdict invalid: '{brief.hiring_outlook.verdict}' → 'Competitive'"
        )
        brief.hiring_outlook.verdict = "Competitive"
    
    # Log overrides
    if overrides:
        brief_notes.append(f"ℹ️  Brief validation applied {len(overrides)} overrides:")
        for override in overrides:
            brief_notes.append(f"    - {override}")
    
    # Build run notes
    brief.run_notes = _build_run_notes(state, overrides)
    
    # Convert to dict
    brief_dict = brief.model_dump()
    
    brief_notes.append(f"✓ Brief generated successfully")
    
    return {
        "brief": brief_dict,
        "run_notes": brief_notes,
        "llm_calls": 1,  # 1 call to generate brief
    }


def _build_run_notes(state: GraphState, overrides: list[str]) -> RunNotes:
    """Build comprehensive run notes from state."""
    
    parsed_request = state["parsed_request"]
    search_plan = state["search_plan"]
    analysis = state.get("analysis", {})
    postings = state.get("postings", [])
    fetch_notes = state.get("fetch_notes", [])
    posting_facts = state.get("posting_facts", [])
    
    questions = state.get("questions", [])
    answers = state.get("answers", {})
    
    n_analysed = analysis.get("n_analysed", 0)
    n_relevant = analysis.get("n_relevant", 0)
    n_core = analysis.get("n_core", 0)
    n_adjacent = analysis.get("n_adjacent", 0)
    n_title_only = analysis.get("n_title_only", 0)
    n_with_skills = analysis.get("n_with_skills", 0)
    
    salary_stats = analysis.get("salary_stats")
    n_disclosed = salary_stats.get("n_disclosed", 0) if salary_stats else 0
    pay_confidence = salary_stats.get("pay_confidence") if salary_stats else None
    
    max_days_old = search_plan.get("max_days_old", 30)
    
    # Count tool calls and coverage gaps
    tool_calls = [n for n in fetch_notes if "🔧 Tool call:" in n or "🔧 Coverage gap fill:" in n]
    coverage_gaps = [n for n in fetch_notes if "Coverage gap fill:" in n]
    failed_fetches = [n for n in fetch_notes if "❌ FAILED:" in n]
    
    # Count dedupe layers
    dedupe_notes = [n for n in fetch_notes if "Layer 1 (by ID):" in n or "Layer 2 " in n or "Layer 3 " in n]
    
    if dedupe_notes:
        # Join all dedupe lines and parse
        dedupe_text = "\n".join(dedupe_notes)
        import re
        layer1_match = re.search(r"Layer 1.*?removed (\d+)", dedupe_text)
        layer2_match = re.search(r"Layer 2.*?removed (\d+)", dedupe_text)
        layer3_match = re.search(r"Layer 3.*?removed (\d+)", dedupe_text)
        
        layer1 = layer1_match.group(1) if layer1_match else "0"
        layer2 = layer2_match.group(1) if layer2_match else "0"
        layer3 = layer3_match.group(1) if layer3_match else "0"
        
        dedupe_summary = f"Layer 1: {layer1}, Layer 2: {layer2}, Layer 3: {layer3}"
    else:
        dedupe_summary = "not recorded"
    
    # Count relevance sources
    relevance_sources = {}
    for fact in posting_facts:
        source = fact.get("relevance_source")
        if source:
            relevance_sources[source] = relevance_sources.get(source, 0) + 1
    
    # Build assumptions list
    assumptions = []
    
    # Note on demand counts when many title-only
    if n_title_only > 0 and n_relevant > 0:
        title_only_pct = n_title_only / n_relevant
        if title_only_pct > 0.25:
            assumptions.append(
                f"{n_title_only} of {n_relevant} relevant postings were title-only "
                f"(description truncated or generic); demand counts rely on titles for these"
            )
    
    # Note on skills
    if n_with_skills == 0:
        assumptions.append("No skills extracted from relevant postings (descriptions truncated at 500 chars)")
    elif n_relevant > 0:
        assumptions.append(
            f"Skills extracted from {n_with_skills} of {n_relevant} postings; "
            f"skill shares are lower bounds (descriptions truncated at 500 chars)"
        )
    
    # Note on salary
    if pay_confidence:
        assumptions.append(f"Pay confidence: {pay_confidence} (n_disclosed={n_disclosed})")
    
    if n_disclosed == 0:
        assumptions.append("No salary data disclosed; pay insights omitted")
    elif n_disclosed < 3:
        assumptions.append(f"Only {n_disclosed} postings disclosed salary; insufficient for statistics")
    elif n_disclosed < 10:
        assumptions.append(f"Only {n_disclosed} postings disclosed salary; limited pay data (min/max only, no percentiles)")
    
    # Note on search window
    assumptions.append(f"Search limited to postings from last {max_days_old} days")
    
    # Note on pay in description text
    assumptions.append("Pay mentioned in description text ignored (Adzuna salary field only)")
    
    # Note on sequential batches
    assumptions.append("Analysis batches run sequentially due to API rate limits")
    
    # Note on API variance
    assumptions.append("Adzuna result sets shift slightly between calls; counts are a snapshot")
    
    # Note on overrides
    if overrides:
        assumptions.extend([f"Brief validation: {o}" for o in overrides])
    
    # Fetch issues
    fetch_issues = []
    
    if coverage_gaps:
        fetch_issues.append(f"{len(coverage_gaps)} coverage gap fills made")
    
    if failed_fetches:
        fetch_issues.extend(failed_fetches)
    
    return RunNotes(
        questions_asked=questions,
        answers_given=answers,
        postings_analyzed=n_analysed,
        assumptions=assumptions,
        fetch_issues=fetch_issues,
    )


def render_markdown(brief: dict) -> str:
    """
    Render brief as Markdown (deterministic).
    
    Args:
        brief: Brief dict (from brief.model_dump())
    
    Returns:
        Markdown string
    """
    
    lines = []
    
    # Title
    lines.append("# Market Brief")
    lines.append("")
    
    # Summary
    lines.append("## Summary")
    lines.append("")
    lines.append(brief["summary"])
    lines.append("")
    
    # Insights
    lines.append("## Key Insights")
    lines.append("")
    for i, insight in enumerate(brief["insights"], 1):
        confidence = insight["confidence"]
        n_postings = insight["n_postings"]
        lines.append(f"### {i}. {insight['statement']}")
        lines.append("")
        lines.append(f"**Confidence:** {confidence} (n={n_postings})")
        lines.append("")
        lines.append(f"**Evidence:** {insight['evidence']}")
        lines.append("")
    
    # Recommendations
    recs = brief["recommendations"]
    lines.append("## Recommendations")
    lines.append("")
    lines.append(f"**Job Title:** {recs['job_title']}")
    lines.append("")
    lines.append(f"**Salary Band:** {recs['salary_band']}")
    lines.append("")
    if recs["top_skills"]:
        lines.append(f"**Top Skills:** {', '.join(recs['top_skills'])}")
        lines.append("")
    
    # Hiring Outlook
    outlook = brief["hiring_outlook"]
    lines.append("## Hiring Outlook")
    lines.append("")
    lines.append(f"**Assessment:** {outlook['verdict']}")
    lines.append("")
    lines.append(f"**Reason:** {outlook['one_line_reason']}")
    lines.append("")
    
    # Run Notes
    run_notes = brief["run_notes"]
    lines.append("## Run Notes")
    lines.append("")
    
    if run_notes["questions_asked"]:
        lines.append("### Questions Asked")
        for q in run_notes["questions_asked"]:
            lines.append(f"- {q}")
        lines.append("")
    
    if run_notes["answers_given"]:
        lines.append("### Answers Given")
        for idx, answer in run_notes["answers_given"].items():
            lines.append(f"- {idx}: {answer}")
        lines.append("")
    
    lines.append(f"### Postings Analyzed")
    lines.append(f"{run_notes['postings_analyzed']} postings")
    lines.append("")
    
    if run_notes["assumptions"]:
        lines.append("### Assumptions & Notes")
        for assumption in run_notes["assumptions"]:
            lines.append(f"- {assumption}")
        lines.append("")
    
    if run_notes["fetch_issues"]:
        lines.append("### Fetch Issues")
        for issue in run_notes["fetch_issues"]:
            lines.append(f"- {issue}")
        lines.append("")
    
    return "\n".join(lines)


def save_brief(brief: dict, output_dir: Path | str = ".") -> dict[str, Path]:
    """
    Save brief as JSON and Markdown.
    
    Args:
        brief: Brief dict
        output_dir: Directory to save files (default: current directory)
    
    Returns:
        Dict with paths: {"json": Path, "markdown": Path}
    """
    
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    # Save JSON (UTF-8, ensure_ascii=False for proper Unicode)
    json_path = output_path / "brief.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(brief, f, indent=2, ensure_ascii=False)
    
    # Save Markdown (UTF-8)
    md_path = output_path / "brief.md"
    markdown = render_markdown(brief)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(markdown)
    
    return {"json": json_path, "markdown": md_path}
