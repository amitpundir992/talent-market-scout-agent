"""Quick test script to run "Data Analyst, Bangalore" and show results."""

import json
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from scout.cli import run_agent


def main():
    """Run the agent for Data Analyst, Bangalore."""
    
    print("=" * 80)
    print("Testing: Data Analyst, Bangalore")
    print("=" * 80)
    
    # Run the agent
    state = run_agent("Data Analyst, Bangalore", thread_id="test-bangalore")
    
    # Extract key metrics
    postings = state.get("postings", [])
    analysis = state.get("analysis", {})
    run_notes = state.get("run_notes", [])
    
    n_fetched = len(postings)
    n_relevant = analysis.get("n_relevant", 0)
    n_analysed = analysis.get("n_analysed", 0)
    n_failed = analysis.get("n_failed", 0)
    
    salary_stats = analysis.get("salary_stats")
    skill_counts = analysis.get("skill_counts", [])
    demand_stats = analysis.get("demand_stats")
    
    # Print summary
    print("\n" + "=" * 80)
    print("RESULTS SUMMARY")
    print("=" * 80)
    
    print(f"\n📊 Postings:")
    print(f"  - Fetched: {n_fetched}")
    print(f"  - Analyzed: {n_analysed}")
    print(f"  - Relevant: {n_relevant}")
    print(f"  - Failed: {n_failed}")
    
    if salary_stats:
        print(f"\n💰 Salary Stats ({salary_stats.get('currency', 'N/A')}):")
        if salary_stats.get('median'):
            print(f"  - Median: {salary_stats['median']:,.0f}")
            print(f"  - P25: {salary_stats['p25']:,.0f}")
            print(f"  - P75: {salary_stats['p75']:,.0f}")
            print(f"  - Disclosure: {salary_stats['disclosure_share']:.0%} ({salary_stats['n_disclosed']}/{salary_stats['n_total']})")
            if salary_stats.get('n_outliers_dropped', 0) > 0:
                print(f"  - Outliers removed: {salary_stats['n_outliers_dropped']}")
        else:
            print(f"  - Insufficient data ({salary_stats.get('n_disclosed', 0)} disclosed)")
    else:
        print(f"\n💰 Salary Stats: Not available")
    
    if skill_counts:
        print(f"\n🛠️  Top 10 Skills:")
        for i, skill in enumerate(skill_counts[:10], 1):
            skill_name = skill.get('skill', 'Unknown')
            count = skill.get('count', 0)
            share = skill.get('share', 0)
            print(f"  {i}. {skill_name:30s} - {count:3d} postings ({share:.0%})")
    else:
        print(f"\n🛠️  Top Skills: Not available")
    
    if demand_stats:
        print(f"\n📈 Demand Stats:")
        print(f"  - Total postings: {demand_stats.get('n_postings', 0)}")
        print(f"  - Last 7 days: {demand_stats.get('share_last_7d', 0):.0%}")
        print(f"  - Last 30 days: {demand_stats.get('share_last_30d', 0):.0%}")
        
        top_employers = demand_stats.get('top_employers', [])
        if top_employers:
            print(f"\n  Top 5 Employers:")
            for i, (company, count) in enumerate(top_employers[:5], 1):
                print(f"    {i}. {company:40s} - {count} postings")
    
    print(f"\n📝 Run Notes:")
    for note in run_notes:
        print(f"  • {note}")
    
    # Save to file
    output_file = "results_bangalore_test.json"
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=2, default=str, ensure_ascii=False)
    
    print(f"\n✓ Full results saved to {output_file}")
    print("=" * 80)


if __name__ == "__main__":
    main()
