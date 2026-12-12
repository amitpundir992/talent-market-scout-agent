"""Talent Market Scout Agent - LangGraph-based hiring market research tool."""

__version__ = "0.1.0"

from scout.graph import build_graph
from scout.cli import run_agent

__all__ = ["build_graph", "run_agent"]
