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

def normalize_title_company_location(posting: dict) -> str:
    """
    Generate normalized key for layer 2 dedupe: title + company + location.
    
    All lowercase, stripped whitespace.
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


def normalize_company_description_prefix(posting: dict) -> str:
    """
    Generate normalized key for layer 3 dedupe: company + first 150 chars of description.
    
    Catches same posting with different titles.
    """
    company = posting.get("company", {})
    if isinstance(company, dict):
        company_name = company.get("display_name", "").lower().strip()
    else:
        company_name = str(company).lower().strip()
    
    description = posting.get("description", "")[:150].lower().strip()
    
    return f"{company_name}|{description}"


def deduplicate_postings_3_layer(postings: list[dict]) -> tuple[list[dict], dict[str, int]]:
    """
    Remove duplicate postings using 3-layer strategy.
    
    Layer 1: By Adzuna 'id'
    Layer 2: By normalized title + company + location
    Layer 3: By company + first 150 chars of description (catches same posting with different titles)
    
    Returns:
        Tuple of (unique_postings, stats_dict)
        stats_dict contains: {'layer1_removed', 'layer2_removed', 'layer3_removed'}
    """
    seen_ids = set()
    seen_title_company_location = set()
    seen_company_desc_prefix = set()
    
    unique = []
    layer1_removed = 0
    layer2_removed = 0
    layer3_removed = 0
    
    for posting in postings:
        # Layer 1: Check Adzuna ID
        posting_id = posting.get("id")
        if posting_id:
            if posting_id in seen_ids:
                layer1_removed += 1
                continue
            seen_ids.add(posting_id)
        
        # Layer 2: Check normalized title + company + location
        key2 = normalize_title_company_location(posting)
        if key2 and key2 in seen_title_company_location:
            layer2_removed += 1
            continue
        if key2:
            seen_title_company_location.add(key2)
        
        # Layer 3: Check company + description prefix
        key3 = normalize_company_description_prefix(posting)
        if key3 and key3 in seen_company_desc_prefix:
            layer3_removed += 1
            continue
        if key3:
            seen_company_desc_prefix.add(key3)
        
        unique.append(posting)
    
    stats = {
        'layer1_removed': layer1_removed,
        'layer2_removed': layer2_removed,
        'layer3_removed': layer3_removed,
    }
    
    return unique, stats


def merge_and_dedupe(existing: list[dict], new: list[dict]) -> tuple[list[dict], dict[str, int]]:
    """
    Merge two lists of postings and deduplicate using 3-layer strategy.
    
    Args:
        existing: Current list of postings
        new: New postings to merge in
    
    Returns:
        Tuple of (combined_deduplicated_list, dedupe_stats)
    """
    return deduplicate_postings_3_layer(existing + new)
