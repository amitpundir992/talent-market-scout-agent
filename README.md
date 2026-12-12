# Talent Market Scout Agent

> Human-in-the-loop LangGraph agent that turns a hiring request into an evidence-backed talent market brief.

## Overview

This agent uses LangGraph and LangChain to research the talent market for a given role and location. It:

1. **Parses** your hiring request (role, location, seniority, etc.)
2. **Asks clarifying questions** if needed (human-in-the-loop via `interrupt()`)
3. **Fetches real job postings** from the Adzuna API
4. **Analyzes** the data (demand, compensation, skills)
5. **Generates** a structured market brief (JSON + Markdown)

Built for a take-home assessment, emphasizing:
- **Typed, readable code** with comments
- **Structured output** via Pydantic (no free-text parsing)
- **Deterministic statistics** (Python computes all numbers; LLM only writes narrative)
- **Graceful error handling** (rate limits, retries, backoff)

---

## Setup

### Prerequisites

- Python 3.10+
- API keys:
  - [Adzuna API](https://developer.adzuna.com) (free, get `app_id` + `app_key`)
  - LLM provider: [Anthropic](https://console.anthropic.com), [OpenAI](https://platform.openai.com), or [Google](https://ai.google.dev)

### Installation

1. **Clone and navigate**:
   ```powershell
   git clone <your-repo-url>
   cd talent-market-scout-agent
   ```

2. **Create virtual environment**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies**:
   ```powershell
   pip install -e .
   ```

4. **Configure environment**:
   ```powershell
   cp .env.example .env
   # Edit .env with your API keys
   ```

---

## Usage

### CLI

```powershell
python -m scout.cli "Data Analyst, Bangalore"
```

The agent will:
- Parse the request
- Ask clarifying questions if needed (you answer in the terminal)
- Fetch job postings
- Display results

### Example

```powershell
python -m scout.cli "Engineer, Texas"
```

**Output (Phase 1)**:
- Parsed request
- Clarifying questions (if ambiguous)
- Job postings fetched (count, titles, locations)

---

## Project Status

### ✅ Phase 1 Complete (Day 1)
- [x] Typed `GraphState` with all fields
- [x] `config.py` for environment variables
- [x] Adzuna tool with retry/backoff/deduplication
- [x] Nodes: `intake`, `clarify` (with `interrupt()`), `plan`, `fetch`
- [x] Graph with conditional routing (clarify vs skip)
- [x] CLI with interrupt handling and resume

### 🚧 Phase 2 (Day 2)
- [ ] Salary normalization and stats (`analysis/salary.py`)
- [ ] Skill counting with aliases (`analysis/skills.py`)
- [ ] Per-posting LLM analysis (`nodes/analyse.py`)
- [ ] Batch analysis with Send API (>200 postings)
- [ ] Conditional edge: enough postings vs broaden search
- [ ] `nodes/broaden.py` with retry logic (max 2 attempts)
- [ ] `nodes/brief.py` with structured Brief output
- [ ] Confidence threshold logic (`analysis/confidence.py`)

### 📋 Phase 3 (Day 3)
- [ ] Edge case handling (zero results, all salaries missing, etc.)
- [ ] Unit tests (`tests/`)
- [ ] Sample runs with transcripts (`samples/`)
- [ ] Optional Streamlit UI (`app/ui.py`)
- [ ] Final documentation (`docs/WRITEUP.md`)

---

## Architecture

```mermaid
graph TD
    START --> intake[Intake: Parse Request]
    intake --> clarify{Needs Clarification?}
    clarify -->|Yes| clarify_node[Clarify: Ask Questions]
    clarify -->|No| plan[Plan: Create Search Plan]
    clarify_node --> plan
    plan --> fetch[Fetch: Call Adzuna API]
    fetch --> enough{Enough Postings?}
    enough -->|Yes| analyse[Analyse: Extract Facts]
    enough -->|No, retry < 2| broaden[Broaden: Expand Search]
    broaden --> fetch
    enough -->|No, retry = 2| analyse
    analyse --> brief[Brief: Generate Report]
    brief --> END
```

*(Phase 1 ends at Fetch; Phase 2 completes the full flow)*

---

## Configuration

### Thresholds (see `config.py`)

- **High confidence**: ≥30 postings
- **Medium confidence**: 10-29 postings
- **Low confidence**: <10 postings
- **Min postings before broadening**: 10
- **Max broadening retries**: 2
- **Batch size for analysis**: 50 postings
- **Batch threshold for Send API**: >200 postings

### Currency Conversion

Approximate rates (hardcoded in `config.py`):
- USD: 1.0
- INR: 0.012
- EUR: 1.10
- GBP: 1.27

*(Production should use a live exchange rate API)*

---

## Known Limitations (Phase 1)

- No salary analysis yet (Phase 2)
- No skill extraction yet (Phase 2)
- No broadening logic yet (Phase 2)
- No final brief output yet (Phase 2)
- Interrupt/resume tested in CLI only (Streamlit UI in Phase 3)

---

## Development

### Run tests (Phase 3):
```powershell
pytest
```

### Format code:
```powershell
black src/ tests/
ruff check src/ tests/
```

---

## License

None (assessment project)
