"""Skill extraction and counting.

Pure functions for canonicalizing and counting skills from job postings.
Counts each skill at most once per posting to avoid double-counting.
"""

import re
from collections import Counter

from scout.schemas import SkillCount

# ============================================================================
# Skill Aliases
# ============================================================================

# Map common variants to canonical form
# Keys and values should both be lowercase for case-insensitive matching
ALIAS_MAP = {
    # Databases
    "postgres": "postgresql",
    "psql": "postgresql",
    # Languages
    "js": "javascript",
    "ts": "typescript",
    # Cloud
    "aws": "amazon web services",
    "gcp": "google cloud platform",
    "azure": "microsoft azure",
    # Data Science / ML
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "dl": "deep learning",
    "nlp": "natural language processing",
    # Tools
    "k8s": "kubernetes",
    "powerbi": "power bi",
    "tableau": "tableau",
    "excel": "microsoft excel",
    # Frameworks
    "reactjs": "react",
    "react.js": "react",
    "vuejs": "vue",
    "vue.js": "vue",
    "nodejs": "node.js",
    "node": "node.js",
    # Version Control
    "git": "git",
    "github": "git",
    "gitlab": "git",
    # Data
    "etl": "etl",
    "sql": "sql",
    "nosql": "nosql",
    "bigquery": "bigquery",
    # Containers
    "docker": "docker",
    "containers": "docker",
    # Other
    "rest api": "rest",
    "restful": "rest",
    "api": "api",
    "ci/cd": "ci/cd",
    "cicd": "ci/cd",
}


def canonicalise(skill: str) -> str:
    """Normalize a skill string to canonical form.
    
    Args:
        skill: Raw skill string (e.g., "PostgreSQL", "K8s", "Machine Learning")
    
    Returns:
        Canonicalized skill: lowercase, punctuation stripped, alias resolved.
        
    Example:
        canonicalise("K8s") -> "kubernetes"
        canonicalise("PostgreSQL") -> "postgresql"
        canonicalise("React.js") -> "react"
    """
    # Lowercase
    normalized = skill.lower().strip()
    
    # Strip surrounding punctuation but preserve internal (e.g., "node.js" keeps the dot)
    normalized = normalized.strip(".,;:!?\"'()[]{}").strip()
    
    # Look up alias
    return ALIAS_MAP.get(normalized, normalized)


def count_skills(
    skill_lists: list[list[str]], top_n: int = 10
) -> list[SkillCount]:
    """Count skill occurrences across postings, counting each skill once per posting.
    
    Args:
        skill_lists: List of skill lists, one per posting.
                     E.g., [["Python", "SQL"], ["python", "Tableau"], ...]
        top_n: Number of top skills to return (default 10)
    
    Returns:
        List of SkillCount objects, sorted by count descending, limited to top_n.
        Each SkillCount includes the skill name, count, and share (0.0 to 1.0).
    
    Counting rule: Each skill is counted AT MOST ONCE per posting, even if
    mentioned multiple times in the same posting's skill list.
    """
    # Count skills, ensuring each is counted once per posting
    skill_counter: Counter[str] = Counter()
    n_postings = len(skill_lists)
    
    for skill_list in skill_lists:
        # Canonicalize and deduplicate within this posting
        canonical_skills = {canonicalise(s) for s in skill_list if s.strip()}
        
        # Count each canonical skill once for this posting
        skill_counter.update(canonical_skills)
    
    # Build results with counts and shares
    results = []
    for skill, count in skill_counter.most_common(top_n):
        share = count / n_postings if n_postings > 0 else 0.0
        results.append(SkillCount(skill=skill, count=count, share=share))
    
    return results
