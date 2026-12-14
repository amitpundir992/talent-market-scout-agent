"""Configuration loading and constants for the Talent Market Scout Agent."""

import os
from typing import Literal
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


# ============================================================================
# API Configuration
# ============================================================================

ADZUNA_APP_ID = os.getenv("ADZUNA_APP_ID", "")
ADZUNA_APP_KEY = os.getenv("ADZUNA_APP_KEY", "")

LLM_PROVIDER: Literal["anthropic", "openai", "google"] = os.getenv(
    "LLM_PROVIDER", "anthropic"
)  # type: ignore
LLM_MODEL = os.getenv("LLM_MODEL", "claude-3-5-sonnet-20241022")

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")

# Optional fallback model
FALLBACK_PROVIDER = os.getenv("FALLBACK_PROVIDER")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL")


# ============================================================================
# Fetch Settings
# ============================================================================

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs"
ADZUNA_RESULTS_PER_PAGE = 50  # Max results per page
ADZUNA_MAX_DAYS_OLD = 30  # Only fetch jobs posted in last 30 days
ADZUNA_TIMEOUT_SECONDS = 30  # HTTP timeout
ADZUNA_MAX_RETRIES = 3  # Max retry attempts on 429/5xx
ADZUNA_BACKOFF_BASE = 2  # Exponential backoff base (seconds)
ADZUNA_FETCH_DELAY = 0.5  # Delay between API calls (seconds)

MAX_POSTINGS = 300  # Cap on total postings to fetch


# ============================================================================
# Analysis Thresholds
# ============================================================================

# Confidence thresholds for market insights
# - High: n >= 30 postings with consistent data (or consistency not applicable)
# - Medium: 10 <= n < 30, or n >= 30 with mixed/inconsistent evidence
# - Low: n < 10 (too thin for reliable conclusions)
# These thresholds balance statistical reliability with practical utility:
# 30 gives us reasonable confidence in percentiles; 10 is the minimum for
# directional insights; below 10 we flag as thin data.
MIN_POSTINGS_HIGH_CONFIDENCE = 30
MIN_POSTINGS_MEDIUM_CONFIDENCE = 10
CONSISTENCY_THRESHOLD = 0.6  # Minimum consistency for high confidence (60%)

MAX_FETCH_RETRIES = 2  # Max times to broaden search if too few results
MIN_POSTINGS = 30  # Minimum raw postings before broadening (ensures enough data for analysis)
MIN_RELEVANT = 15  # Minimum relevant postings after analysis (ensures meaningful insights)

ANALYSE_BATCH_SIZE = 25  # Number of postings per batch for LLM analysis (Gemini free-tier)
ANALYSE_BATCH_DELAY = 1.0  # Delay between batches (seconds) to respect rate limits


# ============================================================================
# Salary Normalization
# ============================================================================

HOURS_PER_YEAR = 2080  # Standard full-time hours (40 hrs/week * 52 weeks)
MONTHS_PER_YEAR = 12

# Currency conversion rates to USD (approximate, could use live API in production)
CURRENCY_TO_USD = {
    "USD": 1.0,
    "INR": 0.012,  # 1 INR ≈ 0.012 USD
    "EUR": 1.10,
    "GBP": 1.27,
    "AUD": 0.65,
    "CAD": 0.74,
}

DEFAULT_CURRENCY = "USD"


# ============================================================================
# Validation
# ============================================================================

def validate_config() -> None:
    """Validate that required configuration is present."""
    errors = []
    
    if not ADZUNA_APP_ID:
        errors.append("ADZUNA_APP_ID is not set")
    if not ADZUNA_APP_KEY:
        errors.append("ADZUNA_APP_KEY is not set")
    
    # Check that at least one LLM API key is configured
    if LLM_PROVIDER == "anthropic" and not ANTHROPIC_API_KEY:
        errors.append("ANTHROPIC_API_KEY is not set but LLM_PROVIDER=anthropic")
    elif LLM_PROVIDER == "openai" and not OPENAI_API_KEY:
        errors.append("OPENAI_API_KEY is not set but LLM_PROVIDER=openai")
    elif LLM_PROVIDER == "google" and not GOOGLE_API_KEY:
        errors.append("GOOGLE_API_KEY is not set but LLM_PROVIDER=google")
    
    if errors:
        raise ValueError(
            f"Configuration errors:\n" + "\n".join(f"  - {e}" for e in errors)
        )
