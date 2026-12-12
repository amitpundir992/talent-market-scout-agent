"""Quick test script for Phase 1 functionality."""

import sys
import os

# Fix Windows console encoding for emoji
if sys.platform == "win32":
    os.system("chcp 65001 >nul 2>&1")
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

sys.path.insert(0, 'src')

from scout.config import validate_config

def test_imports():
    """Test that all modules import successfully."""
    print("Testing imports...")
    
    try:
        from scout import config
        print("  ✅ config")
        
        from scout import state
        print("  ✅ state")
        
        from scout import schemas
        print("  ✅ schemas")
        
        from scout import prompts
        print("  ✅ prompts")
        
        from scout import llm
        print("  ✅ llm")
        
        from scout.tools import adzuna
        print("  ✅ tools.adzuna")
        
        from scout.nodes import intake, clarify, plan, fetch
        print("  ✅ nodes (intake, clarify, plan, fetch)")
        
        from scout import graph
        print("  ✅ graph")
        
        from scout import cli
        print("  ✅ cli")
        
        print("\n✅ All imports successful!")
        return True
        
    except Exception as e:
        print(f"\n❌ Import failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_config():
    """Test configuration validation."""
    print("\nTesting configuration...")
    
    try:
        validate_config()
        print("  ✅ Configuration valid!")
        return True
    except ValueError as e:
        print(f"  ⚠️  Configuration incomplete: {e}")
        print("  (This is expected if .env is not set up yet)")
        return False


def test_schemas():
    """Test that Pydantic models work."""
    print("\nTesting Pydantic schemas...")
    
    try:
        from scout.schemas import (
            ParsedRequest, ClarifyDecision, SearchPlan, 
            SearchQuery, PostingFacts, Brief
        )
        
        # Test ParsedRequest
        req = ParsedRequest(
            role="Data Analyst",
            location="Bangalore",
            country="in",
            currency="INR",
        )
        print(f"  ✅ ParsedRequest: {req.role} in {req.location}")
        
        # Test ClarifyDecision
        decision = ClarifyDecision(
            is_clear=True,
            questions=[],
            reasoning="Request is specific enough",
        )
        print(f"  ✅ ClarifyDecision: is_clear={decision.is_clear}")
        
        # Test SearchPlan
        plan = SearchPlan(
            queries=[
                SearchQuery(what="data analyst", where="bangalore"),
            ],
            max_pages=2,
            reasoning="Single focused query",
        )
        print(f"  ✅ SearchPlan: {len(plan.queries)} queries")
        
        print("\n✅ All schemas work!")
        return True
        
    except Exception as e:
        print(f"\n❌ Schema test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_graph_build():
    """Test that the graph builds without errors."""
    print("\nTesting graph construction...")
    
    try:
        from scout.graph import build_graph
        
        graph = build_graph()
        print("  ✅ Graph compiled successfully!")
        
        # Check nodes
        nodes = list(graph.nodes.keys())
        print(f"  ✅ Nodes: {', '.join(nodes)}")
        
        return True
        
    except Exception as e:
        print(f"\n❌ Graph build failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all tests."""
    print("=" * 70)
    print("  PHASE 1 VERIFICATION")
    print("=" * 70)
    
    results = []
    
    results.append(("Imports", test_imports()))
    results.append(("Configuration", test_config()))
    results.append(("Schemas", test_schemas()))
    results.append(("Graph Build", test_graph_build()))
    
    print("\n" + "=" * 70)
    print("  SUMMARY")
    print("=" * 70)
    
    for name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {status}: {name}")
    
    # Configuration failure is OK if .env not set up yet
    critical_results = [(name, passed) for name, passed in results if name != "Configuration"]
    all_passed = all(passed for _, passed in critical_results)
    
    if all_passed:
        print("\n🎉 Phase 1 setup complete!")
        print("\nNext steps:")
        print("  1. Set up your .env file with API keys")
        print("  2. Test with: python -m scout.cli \"Data Analyst, Bangalore\"")
    else:
        print("\n⚠️  Some tests failed. Check errors above.")
        sys.exit(1)


if __name__ == "__main__":
    main()
