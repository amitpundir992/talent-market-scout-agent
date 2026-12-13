"""CLI for running the Talent Market Scout Agent."""

import sys
import os
import json
from typing import Any
from langgraph.types import Command

from scout.config import validate_config
from scout.graph import build_graph

# Fix Windows console encoding for emoji
if sys.platform == "win32":
    os.system("chcp 65001 >nul 2>&1")
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass  # If reconfiguration fails, proceed without emoji


def safe_print(text: str) -> None:
    """Print text with fallback for encoding issues."""
    try:
        print(text)
    except UnicodeEncodeError:
        # Fallback: replace emoji with simple text
        replacements = {
            '✅': '[OK]',
            '❌': '[ERROR]',
            '⚠️': '[WARNING]',
            '📝': '[NOTE]',
            '🔍': '[FETCH]',
            '📋': '[NOTES]',
        }
        for emoji, replacement in replacements.items():
            text = text.replace(emoji, replacement)
        print(text)


def print_section(title: str, content: Any = None) -> None:
    """Print a formatted section."""
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print('=' * 70)
    if content:
        if isinstance(content, (dict, list)):
            print(json.dumps(content, indent=2))
        else:
            print(content)


def handle_interrupt(interrupt_value: dict) -> dict[str, str]:
    """
    Handle an interrupt by prompting the user for answers.
    
    Args:
        interrupt_value: The interrupt data from the graph
    
    Returns:
        Dictionary mapping questions to answers
    """
    print_section("CLARIFICATION NEEDED")
    
    print(f"\nReasoning: {interrupt_value.get('reasoning', 'N/A')}")
    questions = interrupt_value.get("questions", [])
    
    if not questions:
        print("No questions to answer.")
        return {}
    
    print(f"\nPlease answer the following {len(questions)} question(s):\n")
    
    answers = {}
    for i, question in enumerate(questions, 1):
        print(f"{i}. {question}")
        answer = input("   Your answer: ").strip()
        answers[question] = answer
    
    return answers


def run_agent(request: str, thread_id: str = "default") -> dict:
    """
    Run the agent with a hiring request.
    
    Handles interrupts for clarification questions.
    
    Args:
        request: The hiring request string (e.g., "Data Analyst, Bangalore")
        thread_id: Thread ID for the conversation (for checkpointer)
    
    Returns:
        Final state dict
    """
    
    # Validate configuration
    try:
        validate_config()
    except ValueError as e:
        safe_print(f"\n❌ Configuration error: {e}")
        print("\nPlease set up your .env file with required API keys.")
        print("See .env.example for reference.")
        sys.exit(1)
    
    # Build graph
    print_section("BUILDING GRAPH")
    print("Initializing Talent Market Scout Agent...")
    graph = build_graph()
    
    # Initial state
    initial_state = {
        "raw_request": request,
    }
    
    config = {
        "configurable": {
            "thread_id": thread_id,
        }
    }
    
    print_section("STARTING AGENT RUN")
    print(f"Request: {request}")
    print(f"Thread ID: {thread_id}")
    
    # Run the graph
    state = None
    while True:
        # Stream events
        for event in graph.stream(initial_state if state is None else None, config, stream_mode="updates"):
            for node_name, node_output in event.items():
                print(f"\n[{node_name}]", end=" ")
                
                # Print run notes if present
                if "run_notes" in node_output:
                    for note in node_output["run_notes"]:
                        safe_print(f"\n  📝 {note}")
                
                # Print fetch notes if present
                if "fetch_notes" in node_output:
                    for note in node_output["fetch_notes"]:
                        safe_print(f"\n  🔍 {note}")
        
        # Check if interrupted
        snapshot = graph.get_state(config)
        state = snapshot.values
        
        if snapshot.next:
            # Still has nodes to execute - check for interrupts
            if hasattr(snapshot, 'tasks') and snapshot.tasks:
                # Check if any task is an interrupt
                for task in snapshot.tasks:
                    if task.interrupts:
                        # Handle the interrupt
                        interrupt_value = task.interrupts[0].value
                        answers = handle_interrupt(interrupt_value)
                        
                        # Resume with answers
                        print_section("RESUMING EXECUTION")
                        graph.update_state(
                            config,
                            {"answers": answers},
                        )
                        break
                else:
                    # No interrupts, but has next nodes - shouldn't happen in normal flow
                    break
            else:
                # No tasks but has next - shouldn't happen
                break
        else:
            # Execution complete
            break
    
    # Print final state summary
    print_section("EXECUTION COMPLETE")
    safe_print(f"\n✅ Agent run finished.")
    print(f"   Postings collected: {len(state.get('postings', []))}")
    
    if state.get("run_notes"):
        safe_print("\n📋 Run Notes:")
        for note in state["run_notes"]:
            print(f"   • {note}")
    
    return state


def main() -> None:
    """Main CLI entry point."""
    
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Talent Market Scout Agent - Hiring market research"
    )
    parser.add_argument(
        "request",
        nargs="+",
        help='Hiring request, e.g., "Data Analyst, Bangalore"'
    )
    parser.add_argument(
        "--save",
        "-s",
        type=str,
        metavar="FILE",
        help="Save results to file (e.g., results.json)"
    )
    
    args = parser.parse_args()
    request = " ".join(args.request)
    
    try:
        final_state = run_agent(request)
        
        # Save results if requested
        if args.save:
            with open(args.save, 'w', encoding='utf-8') as f:
                json.dump(final_state, f, indent=2, default=str)
            safe_print(f"\n✅ Results saved to {args.save}")
        else:
            # Optionally save results interactively
            print("\n" + "=" * 70)
            try:
                save = input("Save results to file? (y/n): ").strip().lower()
                if save == 'y':
                    filename = input("Filename (default: results.json): ").strip() or "results.json"
                    with open(filename, 'w', encoding='utf-8') as f:
                        json.dump(final_state, f, indent=2, default=str)
                    safe_print(f"✅ Results saved to {filename}")
            except (EOFError, KeyboardInterrupt):
                # Non-interactive mode or user cancelled
                pass
    
    except KeyboardInterrupt:
        safe_print("\n\n⚠️  Interrupted by user.")
        sys.exit(0)
    except Exception as e:
        safe_print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
