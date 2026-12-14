"""CLI for running the Talent Market Scout Agent."""

import sys
import os
import json
from typing import Any
from langgraph.types import Command

from scout.config import validate_config, LLM_PROVIDER, LLM_MODEL
from scout.graph import build_graph
from scout.llm import get_llm, QuotaExhaustedError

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
        Dictionary mapping question indices to answers (1-indexed)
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
        answers[str(i)] = answer  # Use string index as key
    
    return answers


def run_agent(request: str, thread_id: str | None = None, pre_answers: dict[str, str] | None = None) -> dict:
    """
    Run the agent with a hiring request.
    
    Handles interrupts for clarification questions.
    
    Args:
        request: The hiring request string (e.g., "Data Analyst, Bangalore")
        thread_id: Thread ID for the conversation (default: generate fresh uuid4)
        pre_answers: Optional dict of pre-supplied answers for non-interactive mode
    
    Returns:
        Final state dict
    """
    
    # Generate fresh thread_id if not provided
    if not thread_id:
        import uuid
        thread_id = str(uuid.uuid4())
    
    # Validate configuration
    try:
        validate_config()
    except ValueError as e:
        safe_print(f"\n❌ Configuration error: {e}")
        print("\nPlease set up your .env file with required API keys.")
        print("See .env.example for reference.")
        sys.exit(1)
    
    # Display LLM configuration and ping
    print_section("LLM CONFIGURATION")
    print(f"Provider: {LLM_PROVIDER}")
    print(f"Model: {LLM_MODEL}")
    
    try:
        llm = get_llm()
        # Ping the LLM with a minimal call
        from langchain_core.messages import HumanMessage
        response = llm.invoke([HumanMessage(content="ping")])
        safe_print("✓ LLM connection verified")
    except Exception as e:
        safe_print(f"⚠️  LLM ping failed: {e}")
        print("Continuing anyway...")
    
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
    
    # Timing instrumentation
    import time as time_module
    node_timings = {}
    start_time = time_module.time()
    
    # Run the graph
    state = None
    while True:
        # Stream events
        for event in graph.stream(initial_state if state is None else None, config, stream_mode="updates"):
            for node_name, node_output in event.items():
                # Record timing
                node_start = time_module.time()
                
                print(f"\n[{node_name}]", end=" ")
                
                # Print run notes if present
                if "run_notes" in node_output:
                    for note in node_output["run_notes"]:
                        safe_print(f"\n  📝 {note}")
                
                # Print RoleProfile details if this is the plan node
                if node_name == "plan" and "role_profile" in node_output:
                    profile = node_output["role_profile"]
                    print(f"\n  RoleProfile:")
                    print(f"    Core patterns ({len(profile.get('core_title_patterns', []))}): {', '.join(profile.get('core_title_patterns', [])[:5])}" + ("..." if len(profile.get('core_title_patterns', [])) > 5 else ""))
                    print(f"    Exclude terms ({len(profile.get('exclude_title_terms', []))}): {', '.join(profile.get('exclude_title_terms', []))}")
                
                # Print fetch notes if present
                if "fetch_notes" in node_output:
                    for note in node_output["fetch_notes"]:
                        safe_print(f"\n  🔍 {note}")
                
                # Record elapsed time for this node
                node_elapsed = time_module.time() - node_start
                if node_name not in node_timings:
                    node_timings[node_name] = []
                node_timings[node_name].append(node_elapsed)
                print(f" ({node_elapsed:.1f}s)", end="")
        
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
                        
                        # Use pre-supplied answers if available
                        if pre_answers:
                            print_section("USING PRE-SUPPLIED ANSWERS")
                            print(f"Reasoning: {interrupt_value.get('reasoning', 'N/A')}")
                            questions = interrupt_value.get("questions", [])
                            print(f"\nQuestions ({len(questions)}):")
                            for i, q in enumerate(questions, 1):
                                print(f"  {i}. {q}")
                            print(f"\nAnswers provided:")
                            for idx, a in pre_answers.items():
                                print(f"  {idx}. {a}")
                            answers = pre_answers
                        else:
                            answers = handle_interrupt(interrupt_value)
                        
                        # Resume with answers using Command(resume=...)
                        print_section("RESUMING EXECUTION")
                        # Clear initial_state so we don't re-invoke with it
                        initial_state = None
                        # Resume by invoking with Command(resume=answers)
                        # The next iteration will call graph.stream(None, config)
                        # which continues from the interrupt
                        graph.invoke(Command(resume=answers), config)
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
    total_elapsed = time_module.time() - start_time
    
    print_section("EXECUTION COMPLETE")
    safe_print(f"\n✅ Agent run finished in {total_elapsed:.1f}s")
    print(f"   Postings collected: {len(state.get('postings', []))}")
    print(f"   LLM calls made: {state.get('llm_calls', 0)}")
    
    # Print timing table
    print("\n" + "=" * 70)
    print("  NODE TIMINGS")
    print("=" * 70)
    for node_name, times in node_timings.items():
        total_time = sum(times)
        avg_time = total_time / len(times) if times else 0
        print(f"{node_name:20s}: {total_time:6.1f}s (avg {avg_time:.1f}s × {len(times)} calls)")
    print("=" * 70)
    
    # Print the markdown brief if available
    if "brief" in state and state["brief"]:
        from scout.nodes.brief import render_markdown
        
        print("\n" + "=" * 70)
        print("  MARKET BRIEF")
        print("=" * 70)
        print()
        
        markdown = render_markdown(state["brief"])
        print(markdown)
    
    if state.get("run_notes"):
        safe_print("\n📋 Run Notes:")
        for note in state["run_notes"]:
            print(f"   • {note}")
    
    return state


def save_transcript(state: dict, output_dir: str = ".") -> str:
    """
    Save a transcript of questions and answers to transcript.md.
    
    Args:
        state: Final graph state
        output_dir: Output directory for the transcript
    
    Returns:
        Path to saved transcript file
    """
    import os
    from pathlib import Path
    
    # Create output directory if it doesn't exist
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    
    transcript_path = os.path.join(output_dir, "transcript.md")
    
    parsed_request = state.get("parsed_request", {})
    answers = state.get("answers", {})
    
    # Get questions from run_notes in the brief
    brief = state.get("brief", {})
    run_notes = brief.get("run_notes", {}) if isinstance(brief, dict) else {}
    questions_asked = run_notes.get("questions_asked", [])
    
    with open(transcript_path, 'w', encoding='utf-8') as f:
        f.write("# Clarification Transcript\n\n")
        f.write(f"**Request**: {state.get('raw_request', 'N/A')}\n\n")
        
        if questions_asked and answers:
            f.write("## Questions Asked\n\n")
            for i, question in enumerate(questions_asked, 1):
                f.write(f"{i}. {question}\n")
            
            f.write("\n## Answers Given\n\n")
            for idx in sorted(answers.keys(), key=lambda x: int(x) if x.isdigit() else 0):
                f.write(f"{idx}. {answers[idx]}\n")
        else:
            f.write("No clarification needed.\n")
    
    return transcript_path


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
    parser.add_argument(
        "--answers",
        "-a",
        type=str,
        metavar="JSON",
        help='Answers to clarification questions as JSON by index, e.g., \'{"1": "Software", "2": "Austin", "3": "Senior"}\' or as a list \'["Software", "Austin", "Senior"]\''
    )
    parser.add_argument(
        "--answers-file",
        type=str,
        metavar="FILE",
        help="Path to JSON file with answers (list or object keyed by index)"
    )
    parser.add_argument(
        "--thread-id",
        "-t",
        type=str,
        default=None,
        help="Thread ID for conversation (default: generate fresh uuid4)"
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        metavar="DIR",
        help="Output directory for brief.json, brief.md, and transcript.md"
    )
    
    args = parser.parse_args()
    request = " ".join(args.request)
    
    # Generate fresh thread_id if not provided
    if not args.thread_id:
        import uuid
        thread_id = str(uuid.uuid4())
    else:
        thread_id = args.thread_id
    
    # Parse answers if provided
    pre_answers = None
    if args.answers:
        try:
            parsed = json.loads(args.answers)
            # Support both dict with string keys "1", "2", "3" and list
            if isinstance(parsed, list):
                pre_answers = {str(i+1): ans for i, ans in enumerate(parsed)}
            elif isinstance(parsed, dict):
                # Ensure keys are strings
                pre_answers = {str(k): v for k, v in parsed.items()}
            else:
                safe_print(f"❌ --answers must be a JSON object or array")
                sys.exit(1)
        except json.JSONDecodeError as e:
            safe_print(f"❌ Invalid JSON in --answers: {e}")
            sys.exit(1)
    elif args.answers_file:
        try:
            with open(args.answers_file, 'r', encoding='utf-8') as f:
                parsed = json.load(f)
            # Support both dict with string keys "1", "2", "3" and list
            if isinstance(parsed, list):
                pre_answers = {str(i+1): ans for i, ans in enumerate(parsed)}
            elif isinstance(parsed, dict):
                # Ensure keys are strings
                pre_answers = {str(k): v for k, v in parsed.items()}
            else:
                safe_print(f"❌ --answers-file must contain a JSON object or array")
                sys.exit(1)
        except FileNotFoundError:
            safe_print(f"❌ Answers file not found: {args.answers_file}")
            sys.exit(1)
        except json.JSONDecodeError as e:
            safe_print(f"❌ Invalid JSON in {args.answers_file}: {e}")
            sys.exit(1)
    
    try:
        final_state = run_agent(request, thread_id=thread_id, pre_answers=pre_answers)
        
        # Save results if --out-dir is provided
        if args.out_dir:
            import os
            from pathlib import Path
            
            # Create output directory
            Path(args.out_dir).mkdir(parents=True, exist_ok=True)
            
            # Save brief files if brief exists
            if "brief" in final_state and final_state["brief"]:
                from scout.nodes.brief import save_brief
                paths = save_brief(final_state["brief"], output_dir=args.out_dir)
                
                safe_print(f"\n✅ Files saved to {args.out_dir}:")
                safe_print(f"   {os.path.basename(paths['json'])}")
                safe_print(f"   {os.path.basename(paths['markdown'])}")
            
            # Save transcript
            transcript_path = save_transcript(final_state, output_dir=args.out_dir)
            safe_print(f"   {os.path.basename(transcript_path)}")
            
        # Legacy --save option (for full state)
        elif args.save:
            # Save brief files if brief exists
            if "brief" in final_state and final_state["brief"]:
                from scout.nodes.brief import save_brief
                import os
                
                # Determine output directory from save path
                save_dir = os.path.dirname(args.save) or "."
                paths = save_brief(final_state["brief"], output_dir=save_dir)
                
                safe_print(f"\n✅ Brief saved:")
                safe_print(f"   JSON: {paths['json']}")
                safe_print(f"   Markdown: {paths['markdown']}")
            
            # Also save full state
            with open(args.save, 'w', encoding='utf-8') as f:
                import json as json_module  # Avoid shadowing
                json_module.dump(final_state, f, indent=2, default=str)
            safe_print(f"   Full state: {args.save}")
        else:
            # Optionally save results interactively
            print("\n" + "=" * 70)
            try:
                save = input("Save results to file? (y/n): ").strip().lower()
                if save == 'y':
                    filename = input("Filename (default: results.json): ").strip() or "results.json"
                    
                    # Save brief files if brief exists
                    if "brief" in final_state and final_state["brief"]:
                        from scout.nodes.brief import save_brief
                        import os
                        
                        save_dir = os.path.dirname(filename) or "."
                        paths = save_brief(final_state["brief"], output_dir=save_dir)
                        
                        safe_print(f"✅ Brief saved:")
                        safe_print(f"   JSON: {paths['json']}")
                        safe_print(f"   Markdown: {paths['markdown']}")
                    
                    # Also save full state
                    with open(filename, 'w', encoding='utf-8') as f:
                        import json as json_module  # Avoid shadowing
                        json_module.dump(final_state, f, indent=2, default=str)
                    safe_print(f"   Full state: {filename}")
            except (EOFError, KeyboardInterrupt):
                # Non-interactive mode or user cancelled
                pass
    
    except KeyboardInterrupt:
        safe_print("\n\n⚠️  Interrupted by user.")
        sys.exit(0)
    except QuotaExhaustedError as e:
        safe_print(f"\n❌ LLM quota exhausted: switch key/provider")
        safe_print(f"   Details: {str(e)[:200]}")
        sys.exit(2)
    except Exception as e:
        # Check if this is a quota exhaustion error from any provider
        error_str = str(e).lower()
        error_type = type(e).__name__.lower()
        is_quota_error = (
            ("429" in error_str or "resource_exhausted" in error_str) and
            ("quota" in error_str or "per day" in error_str or "daily" in error_str)
        ) or (
            "ratelimiterror" in error_type and "quota" in error_str
        )
        
        if is_quota_error:
            safe_print(f"\n❌ LLM quota exhausted: switch key/provider")
            safe_print(f"   Details: {str(e)[:200]}")
            sys.exit(2)
        
        safe_print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
