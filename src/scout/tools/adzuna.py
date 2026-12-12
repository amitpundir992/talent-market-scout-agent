"""Adzuna API tool with retry, backoff, and deduplication."""

import time
import httpx
from typing import Any
from langchain_core.tools import tool

from scout.config import (
    ADZUNA_APP_ID,
    ADZUNA_APP_KEY,
    ADZUNA_BASE_URL,
    ADZUNA_RESULTS_PER_PAGE,
    ADZUNA_MAX_DAYS_OLD,
    ADZUNA_TIMEOUT_SECONDS,
    ADZUNA_MAX_RETRIES,
    ADZUNA_BACKOFF_BASE,
)


@tool
def search_jobs(
    what: str,
    where: str,
    country: str = "us",
    page: int = 1,
    results_per_page: int = ADZUNA_RESULTS_PER_PAGE,
    max_days_old: int = ADZUNA_MAX_DAYS_OLD,
) -> dict[str, Any]:
    """
    Search for job postings using the Adzuna API.
    
    Args:
        what: Job title or keywords (e.g., 'data analyst', 'software engineer')
        where: Location string (e.g., 'bangalore', 'austin', 'new york')
        country: ISO country code ('us', 'in', 'gb', etc.)
        page: Page number (1-indexed)
        results_per_page: Number of results per page (max 50)
        max_days_old: Only return jobs posted within this many days
    
    Returns:
        dict with 'results' (list of postings), 'count' (total available),
        or 'error' key if request failed.
    """
    
    url = f"{ADZUNA_BASE_URL}/{country}/search/{page}"
    
    params = {
        "app_id": ADZUNA_APP_ID,
        "app_key": ADZUNA_APP_KEY,
        "what": what,
        "where": where,
        "results_per_page": min(results_per_page, ADZUNA_RESULTS_PER_PAGE),
        "max_days_old": max_days_old,
        "content-type": "application/json",
    }
    
    # Exponential backoff retry logic
    for attempt in range(ADZUNA_MAX_RETRIES):
        try:
            with httpx.Client(timeout=ADZUNA_TIMEOUT_SECONDS) as client:
                response = client.get(url, params=params)
                
                # Success
                if response.status_code == 200:
                    data = response.json()
                    return {
                        "results": data.get("results", []),
                        "count": data.get("count", 0),
                    }
                
                # Rate limit (429) or server error (5xx) - retry with backoff
                elif response.status_code == 429 or 500 <= response.status_code < 600:
                    if attempt < ADZUNA_MAX_RETRIES - 1:
                        wait_time = ADZUNA_BACKOFF_BASE ** (attempt + 1)
                        time.sleep(wait_time)
                        continue
                    else:
                        return {
                            "error": f"Adzuna API error {response.status_code} after {ADZUNA_MAX_RETRIES} retries"
                        }
                
                # Client error (4xx) - don't retry
                else:
                    return {
                        "error": f"Adzuna API client error {response.status_code}: {response.text}"
                    }
        
        except httpx.TimeoutException:
            if attempt < ADZUNA_MAX_RETRIES - 1:
                wait_time = ADZUNA_BACKOFF_BASE ** (attempt + 1)
                time.sleep(wait_time)
                continue
            else:
                return {"error": f"Adzuna API timeout after {ADZUNA_MAX_RETRIES} attempts"}
        
        except Exception as e:
            return {"error": f"Adzuna API request failed: {str(e)}"}
    
    return {"error": "Adzuna API: max retries exceeded"}


# ============================================================================
# Deduplication Helpers
# ============================================================================

def normalize_posting_key(posting: dict) -> str:
    """
    Generate a normalized key for deduplication.
    
    Uses title + company + location (lowercase, stripped).
    If those are identical, the posting is considered a duplicate.
    """
    title = posting.get("title", "").lower().strip()
    company = posting.get("company", {})
    if isinstance(company, dict):
        company_name = company.get("display_name", "").lower().strip()
    else:
        company_name = str(company).lower().strip()
    
    location = posting.get("location", {})
    if isinstance(location, dict):
        location_str = location.get("display_name", "").lower().strip()
    else:
        location_str = str(location).lower().strip()
    
    return f"{title}|{company_name}|{location_str}"


def deduplicate_postings(postings: list[dict]) -> list[dict]:
    """
    Remove duplicate postings.
    
    Strategy:
    1. Prefer deduplication by Adzuna 'id' if present
    2. Fall back to normalized key (title|company|location)
    
    Returns:
        List of unique postings (first occurrence kept)
    """
    seen_ids = set()
    seen_keys = set()
    unique = []
    
    for posting in postings:
        # Check ID first
        posting_id = posting.get("id")
        if posting_id:
            if posting_id in seen_ids:
                continue
            seen_ids.add(posting_id)
        
        # Check normalized key
        key = normalize_posting_key(posting)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        
        unique.append(posting)
    
    return unique


def merge_and_dedupe(existing: list[dict], new: list[dict]) -> list[dict]:
    """
    Merge two lists of postings and deduplicate.
    
    Args:
        existing: Current list of postings
        new: New postings to merge in
    
    Returns:
        Combined deduplicated list
    """
    return deduplicate_postings(existing + new)
