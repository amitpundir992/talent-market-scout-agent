"""Adzuna API tool with retry, backoff, and deduplication."""

import time
import httpx
from typing import Any
from difflib import SequenceMatcher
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
    max_days_old: int | None = None,
) -> dict[str, Any]:
    """
    Search for job postings using the Adzuna API.
    
    Args:
        what: Job title or keywords (e.g., 'data analyst', 'software engineer')
        where: Location string (e.g., 'bangalore', 'austin', 'new york')
        country: ISO country code ('us', 'in', 'gb', etc.')
        page: Page number (1-indexed)
        max_days_old: Maximum age of postings in days (default from config: 30)
    
    Returns:
        dict with 'results' (list of postings), 'count' (total available),
        or 'error' key if request failed.
    """
    
    # Fixed parameters from config (not controlled by model)
    results_per_page = ADZUNA_RESULTS_PER_PAGE
    # Use provided max_days_old or fall back to config
    if max_days_old is None:
        max_days_old = ADZUNA_MAX_DAYS_OLD
    
    url = f"{ADZUNA_BASE_URL}/{country}/search/{page}"
    
    params = {
        "app_id": ADZUNA_APP_ID,
        "app_key": ADZUNA_APP_KEY,
        "what": what,
        "where": where,
        "results_per_page": results_per_page,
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
    Generate normalized key for layer 3 dedupe: company name.
    
    This is used as a pre-filter before checking title similarity or description match.
    """
    company = posting.get("company", {})
    if isinstance(company, dict):
        company_name = company.get("display_name", "").lower().strip()
    else:
        company_name = str(company).lower().strip()
    
    return company_name


def titles_similar(title1: str, title2: str, threshold: float = 0.9) -> bool:
    """
    Check if two normalized titles are similar using difflib.
    
    Args:
        title1: First title (lowercase, stripped)
        title2: Second title (lowercase, stripped)
        threshold: Similarity threshold (default 0.9)
    
    Returns:
        True if similarity >= threshold
    """
    if not title1 or not title2:
        return False
    
    similarity = SequenceMatcher(None, title1, title2).ratio()
    return similarity >= threshold


def deduplicate_postings_3_layer(postings: list[dict]) -> tuple[list[dict], dict[str, int]]:
    """
    Remove duplicate postings using 3-layer strategy.
    
    Layer 1: By Adzuna 'id'
    Layer 2: By normalized title + company + location
    Layer 3: Same company AND (normalized titles with similarity >= 0.9 OR full description identical)
    
    Returns:
        Tuple of (unique_postings, stats_dict)
        stats_dict contains: {'layer1_removed', 'layer2_removed', 'layer3_removed'}
    """
    seen_ids = set()
    seen_title_company_location = set()
    # Layer 3: group by company for similarity checks
    company_postings = {}  # company_name -> list of (posting, normalized_title, full_description)
    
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
        
        # Layer 3: Check same company + (similar title OR identical description)
        company_name = normalize_company_description_prefix(posting)
        
        if company_name:
            # Get normalized title and full description
            title = posting.get("title", "").lower().strip()
            description = posting.get("description", "").strip()
            
            # Check against existing postings from same company
            is_duplicate = False
            if company_name in company_postings:
                for existing_title, existing_desc in company_postings[company_name]:
                    # Check if titles are very similar (>= 0.9)
                    if titles_similar(title, existing_title, threshold=0.9):
                        is_duplicate = True
                        break
                    # OR if full descriptions are identical
                    if description and existing_desc and description == existing_desc:
                        is_duplicate = True
                        break
            
            if is_duplicate:
                layer3_removed += 1
                continue
            
            # Add to company postings
            if company_name not in company_postings:
                company_postings[company_name] = []
            company_postings[company_name].append((title, description))
        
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
